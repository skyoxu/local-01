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
