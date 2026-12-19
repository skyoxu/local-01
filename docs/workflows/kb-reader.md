# 原稿核对的本机读取器

适用 ADR-0053。只在受信任的工作台进程启动前设置 `LOCAL01_KB_ROOT` 为 Local 04 部署目录的本机绝对路径，例如 `C:\kaifa\local04`。不配置时返回 `not_configured`，项目仍可照常创作。移除此变量后下次启动即停用。不要向项目、网页或命令行用户开放路径设置。

## E12.1 固定版本

`workbench.kb_reader.v1` 仅接受 `capability` 或 `visual-ref`，二选一传入 `text` 或 `ref`。默认锁定 `kbs-07b076cddbbd05bd`，目录版本 `2026.12.0`。可传明确的历史 `snapshot`。读取器在临时目录按 Local 04 `2842fbe3` 的固定摘要验证 CLI、只读依赖和模式，使用独立解释器，指定原归档根目录，从标准输入读取 UTF-8 JSON。没有继承模型环境变量。单次请求最多 256 KiB，输出最多 4 MiB，诊断另限 64 KiB，进程限时 12 秒，最多 3 个并发调用。调用方可传取消事件。故障仅返回状态，不输出子进程诊断。

在 Local 01 根目录复验，先确认相邻 Local 04 已安装。缺少提供端时带跳过标志的测试不算通过。

```powershell
runtime/venv/Scripts/python.exe -B -X utf8 -m unittest workbench.tests.test_kb_reader -v
```

- T01 消费端用实际 Python CLI 回放合成清单 18 例，按锁定文件、输出字节、退出码及外置日志核对。另测合成旧版、退役、缺档、损坏快照和损坏读取器。未重复上游 CMD 路径与百次回放。
- T02 真实快照查询“背包满时不入包”为并列，可重开拒收项。视觉 `visual.inventory_full@0.1.0` 在默认和 `kbs-09f57e04faaea6d1` 可重开，保留待验证标记与原始来源。v1 的 `bin_bit` 是命中，隔离评测须另用整源排除包。
- T05 原件或依赖不可用保留 `missing`，快照损坏保留 `snapshot_missing` 与 `reason=snapshot_corrupt`。错版本、未知 ID、无配置、权限错误、取消、超时及无效输出均区别于零命中。超时和错误输出使用受控子进程，权限错误通过模拟触发。

## E12.2 五源与整源排除

`workbench.kb_reader.gdd(item)` 面向创作端。输入只含单条 `id,command,text`（可选 `kind,limit`）、`id,command,key` 或批次 `id,command,items`。命令为 `query`、`open`、`batch`。批内最多 32 项，有效 ID 不可重复。读取结果先检查整体状态，再按原顺序检查每个子项的状态。仅以相同 ID 和视图重试失败项。真零命中只表示此次已查视图未匹配。返回 `multiple` 即使只显示一项也须保留并列。

两个视图分别使用固定回执、ZIP、视图、索引、来源、过滤和 CLI 摘要，完整固定值见 [读取器](../../workbench/kb_reader_gdd.py)。只从已验 ZIP 写出原 CLI、视图和本次重开需要的按摘要命名的原件。每次从独立解释器调用 `read_view.py`，不执行原件内容。返回的候选和重开项比对视图登记信息，重开另验正文字节。错包、错视图或错过滤均不得切换。若升级包，须先复核来源范围、依赖闭包和全部固定值。

| 用途 | 相对 Local 04 的回执和 ZIP | 已核实可见行 |
| --- | --- | ---: |
| 创作 | `kb/gdd/frozen/author.receipt.json` 与 `logs/kb/gdd-v1/bundles/author.zip` | 2,284 |
| 可信回归协调器 | `logs/kb/gdd-v1/a2z100/release/` 下的 `evaluation.receipt.json` 与 `evaluation.zip` | 2,183 |

评测协调器在 `with evaluation_view(root) as read` 中串行调用 `read(item)`。只有可信协调器接触目录。被测侧不传入路径，不能选择模式或更换视图。评测用视图排除 700 个 A2Z 来源项目和 1 个派生条目，创作视图有其中 100 份 GDD 和 1 个条目，其余 600 个原本就不在创作视图中。故障必须终止本次评测。仅验离线包不能证明评测进程权限已隔离，运行时验证另见 E15。

```powershell
runtime/venv/Scripts/python.exe -B -X utf8 -m unittest workbench.tests.test_kb_reader_gdd -v
```

- T03、T04 实包先查创作，再查整源隔离，再重开创作。隔离包中 `bin_bit` 为零命中，`input.sort_side@0.1.0` 及两份大小样本原件为 `id_missing`，背包并列和拒收重开仍有效。错模式和错过滤在真实 CLI 均为退出码 6、`isolation_failed`，无子项。跨源混合和多级派生的构建测试复用 Local 04 `2842fbe3` 的 `_bmad-output/initiative-local-04/gdd-integration.md`，本机消费端只核验已发布视图。
- T05、T06 分别核对缺包、错误回执、包损坏、临时视图及 CLI 损坏。创作包按来源各选一份普通资料重开，逐项核对出处和摘要。来源许可和全量原始数据清点沿用提供端记录。
- T07 实际 CLI 回放创作示例和整源隔离混合批次。除耗时外，单条与批量结果相符。实测 32 项上限、空文本及无 ID 子项失败、截断并列、缺版本、错误 ID。错序、篡改来源及正文、错误退出码使用受控响应测试，整批拒绝。
