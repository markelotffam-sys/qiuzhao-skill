#!/usr/bin/env python3
"""总览：固定结构输出（状态计数 / P0 待办 / DDL 两段 / 停滞提醒 / 最近面试 / 看板提示）。

用法：python3 scripts/overview.py

口径（本 docstring 即规范，改口径必须同步改实现）：
- P0 待办：优先级=P0 且状态非终态（排除 Offer/已挂/放弃），按评分降序
- DDL 两段互斥：未来 = now < DDL日期 ≤ 今天+6 的 23:59（含今天共 7 天）；已过期 = DDL日期 ≤ now
- 「DDL事项」非空但「DDL日期」为空：不进两段，单独提示 N 条待回填
- 停滞：非终态且「最近更新」距今 >14 天；「最近更新」为空跳过不判（勿用投递日期兜底，会全量误报）
- 最近面试：取「面试日期」最新一条，输出评分 + 改进清单前 3 项
"""
import datetime
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qz_lib as qz

TERMINAL = {"Offer", "已挂", "放弃"}
ORDER = ["待投递", "已投递", "筛选中", "笔试", "一面", "二面", "三面", "HR面", "Offer", "已挂", "放弃"]


def parse_dt(v):
    if v is None or v == "" or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        ts = v / 1000 if abs(v) > 1e11 else v
        return datetime.datetime.fromtimestamp(ts)
    raw = str(v).strip()
    if not raw:
        return None
    # 优先解析带时区信息的 ISO 8601（如 2026-03-24T02:00:00Z / +08:00），转换为本地时间避免偏移
    iso = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        dt = datetime.datetime.fromisoformat(iso)
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt
    except ValueError:
        pass
    s = raw.replace("T", " ")[:19]
    for fmt in (
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d",
    ):
        try:
            return datetime.datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _score_num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def main() -> int:
    cfg = qz.load_config()
    now = datetime.datetime.now()
    apps = qz.records("投递记录", cfg)

    def f(rec, key):
        v = rec["fields"].get(key)
        return v[0] if isinstance(v, list) and v and isinstance(v[0], str) else v

    # 1. 状态计数
    counts = {}
    for r in apps:
        st = f(r, "状态") or "（未填）"
        counts[st] = counts.get(st, 0) + 1
    line = " · ".join(f"{st} {counts[st]}" for st in ORDER if st in counts)
    other = sum(v for k, v in counts.items() if k not in ORDER and k != "（未填）")
    if counts.get("（未填）"):
        line += f" · 未填 {counts['（未填）']}"
    if other:
        line += f" · 其他 {other}"
    print(f"【各状态计数】{line or '暂无记录'}（共 {len(apps)}）")

    # 2. P0 待办（非终态，按评分降序）
    p0 = [r for r in apps if f(r, "优先级") == "P0" and (f(r, "状态") or "") not in TERMINAL]
    p0.sort(key=lambda r: -_score_num(f(r, "评分")))
    print("\n【P0 待办】")
    print("\n".join(f"- {f(r,'公司')} / {f(r,'岗位')} · {f(r,'状态')} · 评分 {f(r,'评分')}" for r in p0) or "（无）")

    # 3. DDL 两段（互斥）
    win_end = (now + datetime.timedelta(days=6)).replace(hour=23, minute=59, second=59, microsecond=999999)
    upcoming, expired, no_date = [], [], 0
    for r in apps:
        ddl, item = parse_dt(f(r, "DDL日期")), f(r, "DDL事项")
        if item and not ddl:
            no_date += 1
            continue
        if not ddl:
            continue
        (expired if ddl <= now else upcoming if ddl <= win_end else []).append((ddl, r))
    print(f"\n【DDL · 未来 7 天（含今天）】")
    for ddl, r in sorted(upcoming, key=lambda x: x[0]):
        print(f"- {ddl:%m-%d %H:%M} {f(r,'DDL事项') or ''}（{f(r,'公司')}）")
    if not upcoming:
        print("（无）")
    print(f"【DDL · 已过期】")
    for ddl, r in sorted(expired, key=lambda x: x[0]):
        print(f"- {ddl:%m-%d %H:%M} {f(r,'DDL事项') or ''}（{f(r,'公司')}）— 建议清理")
    if not expired:
        print("（无）")
    if no_date:
        print(f"⚠ 另有 {no_date} 条有「DDL事项」但缺「DDL日期」（旧数据，建议回填，否则会漏显）")

    # 4. 停滞提醒（最近更新 >14 天；空值跳过并提示）
    stale, no_upd = [], 0
    for r in apps:
        if (f(r, "状态") or "") in TERMINAL:
            continue
        upd = parse_dt(f(r, "最近更新"))
        if not upd:
            no_upd += 1
            continue
        if (now - upd).days > 14:
            stale.append(r)
    print("\n【停滞提醒（>14 天未更新）】")
    print("\n".join(f"- {f(r,'公司')} / {f(r,'岗位')} · {f(r,'状态')}" for r in stale) or "（无）")
    if no_upd:
        print(f"⚠ 另有 {no_upd} 条缺「最近更新」未参与停滞判断（建议回填）")

    # 5. 最近面试复盘
    try:
        ivs = qz.records("面试记录", cfg)
        if ivs:
            ivs.sort(key=lambda r: parse_dt(f(r, "面试日期")) or datetime.datetime.min, reverse=True)
            top = ivs[0]
            improves = [x.strip() for x in re.split(r"[；;\n]+", str(f(top, "改进清单") or "")) if x.strip()][:3]
            print(f"\n【最近面试】{f(top,'公司')} / {f(top,'岗位')} · 评分 {f(top,'面试评分')}")
            for imp in improves:
                print(f"  改进：{imp}")
    except SystemExit:
        pass

    print(f"\n【看板】可在飞书打开「投递进度看板」查看图表")
    return 0


if __name__ == "__main__":
    sys.exit(main())
