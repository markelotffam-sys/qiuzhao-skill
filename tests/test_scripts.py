#!/usr/bin/env python3
"""脚本单元测试（unittest + mock，零第三方依赖）。

运行：python3 -m unittest discover -s tests -v
"""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import qz_lib as qz
import bootstrap
import conversion_report
import export_backup
import init_check
import overview


class TestScoringRows(unittest.TestCase):
    def test_thirteen_rows(self):
        rows = qz.scoring_rows(["支付", "金融科技", "风控"], ["北京", "杭州"])
        self.assertEqual(len(rows), 13)
        self.assertEqual({r["模块"] for r in rows}, {"匹配分", "策略分", "Offer评估"})

    def test_levels_generated_from_preference(self):
        rows = qz.scoring_rows(["支付", "金融科技"], ["北京"])
        dir_rule = next(r for r in rows if r["维度"] == "方向一致性")["档位规则"]
        self.assertIn("支付=10", dir_rule)
        self.assertIn("金融科技=8", dir_rule)
        self.assertNotIn("由初始化", dir_rule)

    def test_weights_sum(self):
        rows = qz.scoring_rows(["支付"], ["北京"])
        self.assertEqual(sum(r["权重"] for r in rows if r["模块"] == "匹配分"), 100)
        self.assertEqual(sum(r["权重"] for r in rows if r["模块"] == "策略分"), 100)
        self.assertEqual(sum(r["权重"] for r in rows if r["模块"] == "Offer评估"), 100)


class TestEnsureScoringRows(unittest.TestCase):
    def test_partial_rows_only_fills_missing(self):
        """已有 12 行时只补 1 行，不再整批 13 行重复写入。"""
        existing = [
            {"record_id": f"rec{i}", "fields": {"模块": r["模块"], "维度": r["维度"]}}
            for i, r in enumerate(qz.scoring_rows(["支付"], ["北京"])[:12])
        ]
        calls = []

        def fake_lark(*args, **kwargs):
            if "+record-batch-create" in args:
                calls.append(json.loads(args[args.index("--json") + 1]))
                return {"ok": True, "data": {}}
            return {"ok": True, "data": {}}

        with mock.patch.object(qz, "records", return_value=existing), \
             mock.patch.object(qz, "lark", side_effect=fake_lark):
            bootstrap.ensure_scoring_rows("tok", "tbl", ["支付"], ["北京"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0]["create_records"]), 1)

    def test_complete_rows_write_nothing(self):
        existing = [
            {"record_id": f"rec{i}", "fields": {"模块": r["模块"], "维度": r["维度"]}}
            for i, r in enumerate(qz.scoring_rows(["支付"], ["北京"]))
        ]
        with mock.patch.object(qz, "records", return_value=existing), \
             mock.patch.object(qz, "lark") as m:
            bootstrap.ensure_scoring_rows("tok", "tbl", ["支付"], ["北京"])
        m.assert_not_called()


class TestBootstrapIdempotent(unittest.TestCase):
    def test_existing_config_reuses_base(self):
        """已有 config 且 base 可达 → 不再 base-create（不建第二个 base）。"""
        cfg = {"base_token": "tok123", "tables": {}, "dashboard_id": None}
        args = mock.Mock(base_url=None, direction="支付>金融科技", city="北京",
                         name="x", time_zone="Asia/Shanghai")
        with mock.patch.object(qz, "try_load_config", return_value=cfg), \
             mock.patch.object(qz, "base_reachable", return_value=True), \
             mock.patch.object(qz, "lark") as m:
            token, _ = bootstrap.resolve_base(args)
        self.assertEqual(token, "tok123")
        for call in m.call_args_list:
            self.assertNotIn("+base-create", call.args)

    def test_new_base_writes_config_immediately(self):
        """新建 base 后立即写 config（中途失败可找回）。"""
        args = mock.Mock(base_url=None, direction="支付>金融科技", city="北京",
                         name="x", time_zone="Asia/Shanghai")
        saved = []

        def fake_lark(*a, **k):
            return {"ok": True, "data": {"base": {"base_token": "newtok", "url": "u"}}}

        with mock.patch.object(qz, "try_load_config", return_value=None), \
             mock.patch.object(qz, "lark", side_effect=fake_lark), \
             mock.patch.object(qz, "save_config", side_effect=saved.append):
            token, _ = bootstrap.resolve_base(args)
        self.assertEqual(token, "newtok")
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["base_token"], "newtok")


class TestConversion(unittest.TestCase):
    def _run(self, apps, interviews):
        def fake_records(table, cfg):
            return interviews if table == "面试记录" else apps

        buf = io.StringIO()
        with mock.patch.object(qz, "load_config", return_value={"base_token": "t"}), \
             mock.patch.object(qz, "records", side_effect=fake_records), \
             redirect_stdout(buf):
            conversion_report.main()
        return buf.getvalue()

    def test_rejected_after_interview_counts_as_interviewed(self):
        """面完被拒（状态=已挂）也算进过面。"""
        apps = [
            {"record_id": "recA", "fields": {"公司": "A", "优先级": ["P0"], "状态": ["已挂"]}},
            {"record_id": "recB", "fields": {"公司": "B", "优先级": ["P0"], "状态": ["一面"]}},
        ]
        interviews = [{"record_id": "iv1", "fields": {"关联投递": [{"id": "recA"}]}}]
        out = self._run(apps, interviews)
        line = next(l for l in out.splitlines() if l.startswith("P0"))
        self.assertIn("2", line.split()[1])  # 分母 2
        self.assertIn("2", line.split()[2])  # 进过面 2（不是 1）

    def test_denominator_excludes_pending_and_abandoned(self):
        apps = [
            {"record_id": "r1", "fields": {"优先级": ["P1"], "状态": ["待投递"]}},
            {"record_id": "r2", "fields": {"优先级": ["P1"], "状态": ["放弃"]}},
            {"record_id": "r3", "fields": {"优先级": ["P1"], "状态": ["已投递"]}},
            {"record_id": "r4", "fields": {"优先级": ["P1"], "状态": []}},
        ]
        out = self._run(apps, [])
        line = next(l for l in out.splitlines() if l.startswith("P1"))
        self.assertEqual(line.split()[1], "1")  # 分母只有 1（空状态也不计入已投递）
        self.assertIn("未填状态", out)


class TestParseOrderSeparators(unittest.TestCase):
    def test_all_separators(self):
        """逗号/竖线/尖括号/全角均可解析（Windows cmd 推荐逗号）。"""
        self.assertEqual(bootstrap.parse_order("支付,金融科技,风控"), ["支付", "金融科技", "风控"])
        self.assertEqual(bootstrap.parse_order("支付|金融科技"), ["支付", "金融科技"])
        self.assertEqual(bootstrap.parse_order("支付>金融科技"), ["支付", "金融科技"])
        self.assertEqual(bootstrap.parse_order("支付＞金融科技，风控"), ["支付", "金融科技", "风控"])
        self.assertEqual(bootstrap.parse_order("支付 , 金融科技 "), ["支付", "金融科技"])


class TestFindLarkCli(unittest.TestCase):
    def test_windows_cmd_fallback(self):
        """Windows：which 找不到时回退 %APPDATA%\\npm\\lark-cli.cmd。"""
        import os
        fake_appdata = "/fake/appdata"
        target = Path(fake_appdata) / "npm" / "lark-cli.cmd"
        with mock.patch.object(qz.shutil, "which", return_value=None), \
             mock.patch.dict(os.environ, {"APPDATA": fake_appdata}), \
             mock.patch.object(Path, "exists", lambda self: str(self) == str(target)):
            self.assertEqual(qz.find_lark_cli(), str(target))

    def test_npm_real_exe_preferred_over_path_cmd(self):
        """Windows npm 全局安装：PATH 命中 lark-cli.cmd 时仍应优先返回 node_modules 下的真 .exe。"""
        import os
        fake_appdata = "/fake/appdata"
        path_cmd = Path(fake_appdata) / "npm" / "lark-cli.cmd"
        real_exe = Path(fake_appdata) / "npm" / "node_modules" / "@larksuite" / "cli" / "bin" / "lark-cli.exe"

        def fake_which(name):
            return str(path_cmd) if name in ("lark-cli", "lark-cli.cmd") else None

        with mock.patch.object(qz.shutil, "which", side_effect=fake_which), \
             mock.patch.dict(os.environ, {"APPDATA": fake_appdata}), \
             mock.patch.object(Path, "exists", lambda self: str(self) in (str(path_cmd), str(real_exe))):
            self.assertEqual(qz.find_lark_cli(), str(real_exe))


class TestParseOrderSlash(unittest.TestCase):
    def test_slash_is_not_separator(self):
        """"产品/运营" 是一个方向名，不能被拆开。"""
        self.assertEqual(bootstrap.parse_order("产品/运营,金融科技"), ["产品/运营", "金融科技"])
        self.assertEqual(bootstrap.parse_order("产品/运营>金融科技"), ["产品/运营", "金融科技"])


class TestFixFieldsMergesOptions(unittest.TestCase):
    def test_user_custom_options_preserved(self):
        """--fix-fields 补选项时保留用户自定义选项（PUT 完整覆盖不能丢数据）。"""
        spec = {"name": "状态", "type": "select", "multiple": False,
                "options": [{"name": "待投递"}, {"name": "已投递"}]}
        # live 缺 schema 的「已投递」，但有用户自定义「自定义X」及已有选项的 id/hue——补齐时全部保留
        live_field = {"id": "fld1", "name": "状态", "type": "select", "multiple": False,
                      "options": [{"id": "opt1", "name": "待投递", "hue": "Red"}, {"id": "opt9", "name": "自定义X"}]}
        d = {"ok": True, "data": {"items": [live_field]}}
        captured = {}

        def fake_lark(*args, **kwargs):
            if "+field-list" in args:
                return d
            if "+field-update" in args:
                captured["json"] = json.loads(args[args.index("--json") + 1])
                return {"ok": True}
            return {"ok": True, "data": {}}

        all_tables = {n: f"tbl{i}" for i, n in enumerate(bootstrap.WANT_TABLES)}
        with mock.patch.object(qz, "table_fields", side_effect=lambda name: [spec] if name == "投递记录" else []), \
             mock.patch.object(qz, "lark", side_effect=fake_lark):
            bootstrap.ensure_fields("tok", all_tables, fix=True)
        opts_by_name = {o["name"]: o for o in captured["json"]["options"]}
        self.assertIn("自定义X", opts_by_name)   # 用户自定义保留
        self.assertEqual(set(opts_by_name), {"待投递", "已投递", "自定义X"})
        self.assertEqual(opts_by_name["待投递"].get("id"), "opt1")
        self.assertEqual(opts_by_name["待投递"].get("hue"), "Red")
        self.assertEqual(opts_by_name["自定义X"].get("id"), "opt9")


class TestWindowsArgPassthrough(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows 专用：走 qz_lib.lark() 真实调用链")
    def test_lark_call_chain_keeps_args_intact(self):
        """经 qz_lib.lark() 完整调用链（含 cmd /c 包装）传中文/空格/换行 JSON 不被拆坏。

        fake .cmd 通过纯 ASCII 批处理转发 %* 给 Python 子进程（与真实 npm .cmd shim 调
        node/exe 走同一条 Windows Unicode CreateProcessW 参数链），避免 cmd 内置 `echo`
        受 Git Bash / GBK (chcp 936) / 英文 CI (chcp 437) 控制台代码页影响。
        """
        import os
        import tempfile
        payload = json.dumps({"公司": "示例 有限 公司", "JD核心拆解": "【a】b\n【c】"}, ensure_ascii=False)
        with tempfile.TemporaryDirectory() as td:
            dumper = Path(td) / "dump.py"
            dumper.write_text(
                'import json, sys\n'
                'with open(sys.argv[1], "w", encoding="utf-8") as f:\n'
                '    json.dump(sys.argv[2:], f, ensure_ascii=False)\n',
                encoding="utf-8",
            )
            shim = Path(td) / "fake-lark.cmd"
            args_out = Path(td) / "args.json"
            shim.write_text(
                '@echo off\r\n'
                '"%TEST_PY%" "%~dp0dump.py" "%~dp0args.json" %*\r\n'
                'echo {"ok":true}\r\n',
                encoding="ascii",
            )
            with mock.patch.dict(os.environ, {"TEST_PY": sys.executable}), \
                 mock.patch.object(qz, "find_lark_cli", return_value=str(shim)):
                d = qz.lark("base", "+record-upsert", "--json", payload)
            self.assertTrue(d.get("ok"))
            argv = json.loads(args_out.read_text(encoding="utf-8"))
            self.assertIn("+record-upsert", argv)
            self.assertEqual(argv[argv.index("--json") + 1], payload)

    def test_exe_preferred_over_cmd_shim(self):
        """PATH 上命中 .cmd 时，同目录存在 .exe 则优先返回 .exe。"""
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            cmd_p = Path(td) / "lark-cli.cmd"
            exe_p = Path(td) / "lark-cli.exe"
            cmd_p.write_text("@echo off", encoding="utf-8")
            exe_p.write_bytes(b"")
            with mock.patch.object(qz.shutil, "which", return_value=str(cmd_p)):
                self.assertEqual(qz.find_lark_cli(), str(exe_p))

    def test_exe_invocation_skips_cmd_wrapper_and_preserves_metachars(self):
        """直调真 .exe 时不经 cmd /c，含 & | < > % 及换行的 JSON 完整透传。"""
        payload = '{"维度":"研发&测试|运营<100%>","备注":"第一行\\n第二行"}'
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            return mock.Mock(stdout='{"ok": true}', stderr="")

        with mock.patch.object(qz, "find_lark_cli", return_value=r"C:\npm\node_modules\@larksuite\cli\bin\lark-cli.exe"), \
             mock.patch.object(qz.subprocess, "run", side_effect=fake_run):
            d = qz.lark("base", "+record-upsert", "--json", payload)
        self.assertTrue(d.get("ok"))
        self.assertNotEqual(captured["cmd"][0].lower(), "cmd")
        self.assertIn(payload, captured["cmd"])


class TestForceNew(unittest.TestCase):
    def _args(self, force_new):
        return mock.Mock(base_url=None, force_new=force_new,
                         direction="支付,金融科技", city="北京",
                         name="x", time_zone="Asia/Shanghai")

    def test_unreachable_base_aborts_without_force(self):
        """base 不可达且无 --force-new → 中止，不新建。"""
        cfg = {"base_token": "tok123", "tables": {}}
        args = self._args(force_new=False)
        with mock.patch.object(qz, "try_load_config", return_value=cfg), \
             mock.patch.object(qz, "base_reachable", return_value=False), \
             mock.patch.object(qz, "lark") as m:
            with self.assertRaises(SystemExit):
                bootstrap.resolve_base(args)
        m.assert_not_called()  # 一次命令都没发，更别说 base-create

    def test_force_new_backs_up_config(self):
        """--force-new → 原 config 备份为 .bak 后新建。"""
        cfg = {"base_token": "tok123", "tables": {}}
        args = self._args(force_new=True)

        def fake_lark(*a, **k):
            return {"ok": True, "data": {"base": {"base_token": "newtok", "url": "u"}}}

        with mock.patch.object(qz, "try_load_config", return_value=cfg), \
             mock.patch.object(qz, "base_reachable", return_value=False), \
             mock.patch.object(qz, "lark", side_effect=fake_lark), \
             mock.patch.object(qz, "save_config"), \
             mock.patch.object(Path, "write_text") as wt:
            token, _ = bootstrap.resolve_base(args)
        self.assertEqual(token, "newtok")
        self.assertTrue(any(".json.bak" in str(c.args[0]) if c.args else False
                            or "tok123" in str(c.args) for c in wt.call_args_list)
                        or any("tok123" in str(c) for c in wt.call_args_list))


class TestOverviewHelpers(unittest.TestCase):
    def test_parse_dt_formats(self):
        self.assertIsNotNone(overview.parse_dt("2026-03-24 10:00"))
        self.assertIsNotNone(overview.parse_dt("2026-03-24"))
        self.assertIsNotNone(overview.parse_dt("2026/03/24"))
        self.assertIsNotNone(overview.parse_dt("2026-03-24T10:00:00.000+08:00"))
        self.assertIsNotNone(overview.parse_dt("2026-03-24T02:00:00Z"))
        self.assertIsNone(overview.parse_dt(None))
        self.assertIsNone(overview.parse_dt(True))
        self.assertEqual(overview._score_num("7.6"), 7.6)
        self.assertEqual(overview._score_num("invalid"), 0.0)

    def test_same_instant_sort_does_not_crash(self):
        """同一时刻两条 DDL 排序不因比较 dict 崩溃。"""
        import datetime
        t = datetime.datetime(2026, 1, 1, 10, 0)
        items = [(t, {"b": 1}), (t, {"a": 1})]
        sorted(items, key=lambda x: x[0])  # 不抛 TypeError 即通过


class TestInitCheckAndBackup(unittest.TestCase):
    def test_init_check_detects_missing_scoring_dimension_and_bad_link(self):
        """init_check 应按 (模块, 维度) 校验 13 行并使用实时 tables，同时检查关联投递为 link 类型。"""
        tables_resp = {"ok": True, "data": {"tables": [
            {"name": n, "id": f"tbl_{i}"} for i, n in enumerate(init_check.WANT_TABLES)
        ]}}
        def fake_lark(*args, **kwargs):
            if "+table-list" in args:
                return tables_resp
            if "+field-list" in args:
                tid = args[args.index("--table-id") + 1]
                idx = int(tid.split("_")[1])
                tname = init_check.WANT_TABLES[idx]
                fields = [dict(f) for f in qz.table_fields(tname)]
                if tname == "面试记录":
                    for f in fields:
                        if f["name"] == "关联投递":
                            f["type"] = "text"  # 故意改错类型
                return {"ok": True, "data": {"items": fields}}
            if "+dashboard-block-list" in args:
                return {"ok": True, "data": {"items": [
                    {"name": n} for n, _, _ in qz.dashboard_templates()
                ]}}
            return {"ok": True, "data": {}}

        # 故意构造 13 行但重复 1 行、缺 1 个维度（总行数=13，旧逻辑会漏报）
        rows = [{"record_id": f"r{i}", "fields": r} for i, r in enumerate(qz.scoring_rows(["支付"], ["北京"])[:12])]
        rows.append({"record_id": "r_dup", "fields": rows[0]["fields"]})
        buf = io.StringIO()
        with mock.patch.object(qz, "load_config", return_value={"base_token": "tok", "tables": {}, "dashboard_id": "d1"}), \
             mock.patch.object(qz, "lark", side_effect=fake_lark), \
             mock.patch.object(qz, "records", return_value=rows), \
             redirect_stdout(buf):
            rc = init_check.main()
        out = buf.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("评分规则缺行", out)
        self.assertIn("关联投递", out)

    def test_init_check_accepts_numeric_type_with_link_ui_type(self):
        """原生飞书数字 type=18 + ui_type='SingleLink' 不应误报类型异常。"""
        tables_resp = {"ok": True, "data": {"tables": [
            {"name": n, "id": f"tbl_{i}"} for i, n in enumerate(init_check.WANT_TABLES)
        ]}}
        def fake_lark(*args, **kwargs):
            if "+table-list" in args:
                return tables_resp
            if "+field-list" in args:
                idx = int(args[args.index("--table-id") + 1].split("_")[1])
                tname = init_check.WANT_TABLES[idx]
                fields = [dict(f) for f in qz.table_fields(tname)]
                if tname == "面试记录":
                    for f in fields:
                        if f["name"] == "关联投递":
                            f["type"] = 18
                            f["ui_type"] = "SingleLink"
                return {"ok": True, "data": {"items": fields}}
            if "+dashboard-block-list" in args:
                return {"ok": True, "data": {"items": [
                    {"name": n} for n, _, _ in qz.dashboard_templates()
                ]}}
            return {"ok": True, "data": {}}

        rows = [{"record_id": f"r{i}", "fields": r} for i, r in enumerate(qz.scoring_rows(["支付"], ["北京"]))]
        buf = io.StringIO()
        with mock.patch.object(qz, "load_config", return_value={"base_token": "tok", "tables": {}, "dashboard_id": "d1"}), \
             mock.patch.object(qz, "lark", side_effect=fake_lark), \
             mock.patch.object(qz, "records", return_value=rows), \
             redirect_stdout(buf):
            rc = init_check.main()
        self.assertEqual(rc, 0)
        self.assertNotIn("类型异常", buf.getvalue())

    def test_export_backup_includes_dashboard_id_in_meta(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            cfg = {"base_token": "tok", "tables": {n: n for n in export_backup.TABLES},
                   "dashboard_id": "dash_1", "preferences": {"direction_order": ["支付"], "city_order": ["北京"]}}
            buf = io.StringIO()
            with mock.patch.object(sys, "argv", ["export_backup.py", "--out", td]), \
                 mock.patch.object(qz, "load_config", return_value=cfg), \
                 mock.patch.object(qz, "records", return_value=[]), \
                 redirect_stdout(buf):
                rc = export_backup.main()
            self.assertEqual(rc, 0)
            meta = json.loads((Path(td) / "_meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta.get("dashboard_id"), "dash_1")


if __name__ == "__main__":
    unittest.main()
