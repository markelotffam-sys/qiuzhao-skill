# Changelog

## 1.1.6 — 2026-12-05

代码审查修复版：以真实飞书表回归验证后发布。

- `find_lark_cli`：PATH 命中 `.cmd` 时仍继续查找 npm 包内的真 `lark-cli.exe`，避免 `cmd /c` 截断含 `& | < > %` 的参数（补 v1.1.4 未覆盖的路径）
- `init_check`：评分规则改按 (模块, 维度) 完整集合校验，13 行里重复一行+缺一行不再漏报；复用字段列表并校验「关联投递」为 link 类型
- `check_schema_sync`：任一字段缺 `name` 即报错（原逻辑要全部缺失才报）
- `overview`：支持 ISO 8601 时区、数字字符串评分、`;`/换行分隔的改进清单；DDL 窗口包含 23:59:59
- `conversion_report`：空状态不计入已投递分母，并单独提示未填状态条数
- `bootstrap`：`--fix-fields` 合并选项时保留 live 的 hue/lightness；dashboard-create 缺 id 时明确报错
- `export_backup`：`_meta.json` 增加 `dashboard_id`（Unix 下 chmod 600）
- 文档：table-schema 示例优先级改为与评分规则一致的 P0；CI 增加 Python 3.9/3.12 矩阵

## 1.1.5 — 2026-10-19

发布卫生版：把 v1.1.4 之后 main 上的 4 个提交正式发出去（功能脚本无变化）。

- Windows 测试改写 args.txt 取证（修 echo 嵌套引号毁测试自身 JSON）
- 文档去重：总览口径单一来源（脚本 docstring）+ 数据结构一行式 + references 更新段指向 SKILL
- SKILL 版本号修复（此前卡在 1.1.0：替换静默未命中）
- README 新增「总览怎么看」人话版口径

## 1.1.4 — 2026-10-19

把"Windows 一等公民"从声明做成事实：

- `find_lark_cli` 真正优先 `.exe`：显式探测 npm 包内部 `node_modules\@larksuite\cli\bin\lark-cli.exe`（不在 PATH，which 找不到）；`.cmd` shim 同目录有 `.exe` 也优先
- Windows 测试改走 `qz_lib.lark()` **完整调用链**（不再只测 `cmd /c`）；新增 exe 优先、`--force-new` 备份、不可达中止三组测试（共 19 项）
- `--fix-fields` merge 保留 live 字段的 description 等属性（更接近无损）
- 导出文案如实：Unix 700/600，Windows 需手动 ACL（chmod 对 Windows 不适用）

## 1.1.3 — 2026-10-19

Windows 边界修复与防误建：

- README：cmd 用 `%USERPROFILE%` / PowerShell 用 `$env:USERPROFILE` 分行写；验证命令补 `py -3`
- references：PowerShell 长 JSON 示例修正（`--json (Get-Content ... -Raw)`，管道给 stdin 不行）
- `parse_order` 不再把 `/` 当分隔符（"产品/运营" 是完整方向名）
- `--fix-fields` 补选项时 **merge 保留用户自定义选项**（PUT 完整覆盖不丢数据）；开关即视为授权 high-risk
- base 不可达时**不再自动新建**（防网络抖动误建第二库）：中止排查，或显式 `--force-new`（原 config 自动备份 .bak）
- lark-cli 查找优先 `.exe`（绕开 cmd /c 引号解析）；新增 Windows 参数传递集成测试（CI 真跑）
- 清理桌面旧 v1.0 分发包

共 16 项测试（1 项 Windows 专用在 windows CI 执行）。

## 1.1.2 — 2026-10-19

Windows 适配（macOS/Linux 之外把 Windows 提为一等公民）：

- subprocess 显式 UTF-8 读取（修中文乱码/UnicodeDecodeError）；输出流统一 UTF-8（修 ✓⚠✗ 在 GBK 控制台崩溃）
- `find_lark_cli` 回退 `%APPDATA%\npm\lark-cli.cmd`，`.cmd` 经 `cmd /c` 执行
- 偏好分隔符支持 `,` `|` `>`（推荐逗号，避开 cmd 重定向）；文档示例改逗号
- README 新增 Windows 段落（`py -3`、`%USERPROFILE%`、PowerShell 用法）；heredoc 示例补 PowerShell 变体
- CI 新增 windows-latest job（compileall + 测试 + schema 校验）；新增 2 组 Windows 用例（共 13 项）

## 1.1.1 — 2026-10-19

可靠性修复（初始化从"能跑"到"稳"）：

- `setup.py` 更名 `bootstrap.py`；**幂等成立**：已有 config 自动续跑、新建 base 后立即写 config（中途失败可找回）
- 接入已有表补齐字段/选项（`--fix-fields`）；评分规则按 (模块,维度) 只补缺失，不重复写入、不覆盖已改权重
- 转化率口径修正：进过面 = 有面试记录或状态到达一面+（"面完被拒"不再误算未进面）；分母排除待投递/放弃
- 导出收紧权限（目录 700/文件 600）并明确"导出≠恢复"；overview 同时刻排序修复 + 未填/其他状态行
- 新增单元测试（11 项，含上述 bug 回归）；CI 跑 compileall + unittest + schema 校验
- README 补 Python 3.9+ 依赖；默认表行为说明对齐

## 1.1.0 — 2026-10-19

架构升级：**脚本做确定性，LLM 做判断**。

- 新增 `scripts/` 七个脚本：一键初始化（setup）、自检（init_check）、总览（overview）、旧数据迁移（migrate_backfill，默认预览）、备份导出（export_backup）、转化率复盘（conversion_report）、schema 校验（check_schema_sync，CI）
- 初始化从 7 步命令流收敛为「问 2 个偏好 + 跑 1 条脚本」，幂等可续跑（`--base-url` 接入已有表）
- 字段 schema 真正单一来源：脚本运行时解析 references，CI 校验可解析性
- 写入前预览原则：批量写入/删除/迁移先列变化再执行
- 反馈闭环（轻量版）：各优先级进面率/Offer率复盘，只呈现事实、不自动调参

## 1.0.7 — 2026-10-19

- 「未来 7 天」明确为**含今天共 7 天**（今天起至今天+6 的 23:59）
- 加 schema 一致性 CI（`scripts/check_schema_sync.py`）：自动比对 SKILL Step 1 与 references 表 1 的字段 JSON
- CHANGELOG 1.0.6 措辞修正（"可执行命令唯一来源"）

## 1.0.6 — 2026-10-19

- 「未来 7 天」明确为自然日口径（到今天+7 的 23:59）
- 旧数据迁移补翻页说明（`--offset` / ndjson）
- 可执行命令唯一来源（完整命令只在 SKILL Step 1）；字段 JSON 两处保留但加 CI 自动比对防漂移
- README FAQ 合并、.gitignore 精简

## 1.0.5 — 2026-10-19

- 初始化 Step 1 内嵌完整可执行命令（14 字段 JSON）
- 旧数据迁移：批量回填「最近更新」（map 形状、200 条/批）
- 已有表升级：缺失字段与 select 选项（如「三面」）的补齐路径
- DDL 规则完善：只知日期时写当天 23:59；DDL边界互斥

## 1.0.1 – 1.0.4 — 2026-10-19

早期迭代修复（字段结构、初始化流程、总览输出、记录定位、文档一致性若干），细节已并入 1.0.5+。

## 1.0.0 — 2026-10-19

首个公开版（实测于 lark-cli 1.0.96）：

- 六表数据结构（投递记录/简历库/个人信息/评分规则/Offer评估/面试记录）+ 可执行字段 schema
- 自举初始化：自动建 base → 建表 → 收集偏好 → 生成评分档位（13 行规则）→ 7 组件看板 → 校验
- 评分双轨（匹配分/策略分）、P0/P1/P2 优先级排序、Offer 注水检测、面试复盘闭环
- 总览固定输出模板；配置外置 `~/.config/qiuzhao/config.json`；MIT License
