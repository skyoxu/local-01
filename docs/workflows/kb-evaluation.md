# T08 原稿复核的隔离运行与十稿预跑

E15.1，ADR-0047、ADR-0053。所有命令在 Local 01 根目录运行，使用现有本地数据，无网络、无模型派工。结果写入已忽略的 `logs/local01/mechanics-evaluation/kb-a2z/<run-id>/`。复验旧记录使用同一运行 ID，新的配置、代码或输入须用新 ID。预跑后才允许扩大到全量，冻结前不评分。

```powershell
$py = 'runtime/venv/Scripts/python.exe'
& $py -B -X utf8 -m unittest workbench.tests.test_kb_evaluation -v
& $py -B -X utf8 -m scripts.kb_replay.run a2z-e15-v1 pilot
& $py -B -X utf8 -m scripts.kb_replay.score a2z-e15-v1 pilot
& $py -B -X utf8 -m scripts.kb_replay.run a2z-e15-v1 pilot
& $py -B -X utf8 -m scripts.kb_replay.run a2z-e15-v1 full
& $py -B -X utf8 -m scripts.kb_replay.score a2z-e15-v1 full
```

## 输入、权限和复核顺序

1. 受信准备器检查 `a2z100-sol-high` 的 manifest、收集脚本、每稿 GDD、原始回执和发送标记摘要。以 `74343b5` 的输入和 `d6a0255` 历史提示常量重建请求，核对原模型、high、128 KiB、完整行号及正文、body_sha、发出前后元数据。只读取旧收集代码的摘要。超限要求无发送标记。没有可证实的原始响应则计缺失或无效，不补发。每份本机历史回执和标记的锁在 `scripts/kb_replay/receipts.json`。评分时另查历史 CSV 的答复哈希。
2. 仅使用 Local 04 `2842fbe3` 的 `logs/kb/gdd-v1/a2z100/release/evaluation.zip` 和同目录回执。固定摘要在 `scripts/kb_replay/run.py`。复核模式、ZIP、视图、索引、过滤器及逐源分母。四源可见 2,183 项，其中 gdi 1,750、ogm 225、genres 135、glb 73。提供端既有整源闭包证据为排除 100 原稿、600 合同和 1 个派生项。消费端仅抽查两个原稿和一项派生，不宣称重测 701 次。真实批次和单查一致，bin_bit 为 zero_hit，input.sort_side@0.1.0 以及 small/bin_bit、big/afterglow 原稿均为 id_missing，背包限一项仍 multiple，inventory.reject_full@0.1.0 为 ok。向真实受信适配器传入全零过滤摘要时返回 isolation_failed。没有创作库回退。
3. 每个可用答复进入一个新进程。预载可信算法后清空模块搜索路径与环境，启用 CPython 审计事件白名单、禁用常用元数据接口。每次实测文件、跨样本文件、目录、stat、套接字及子进程拒绝，六项全部拒绝后才发送该稿数据。仅在管道内提供当前 GDD、答复及历史发出的片段索引。父进程只代查该稿已核实引文所在行的分句，核对查询次数、身份和准入来源。该边界只适用于受控 Python 逻辑和纯数据，不提供任意代码或恶意原生扩展的操作系统级隔离。
4. A 与 B 各自以当前 fragments.restrict 和 MechanicSource.project 核验同一份首提。拒绝整稿时不查询。通过后 B 用同一行全部明确引文回查原文，复用工作台 review_many，每批不超过 32 个行为。候选仅供对照。两臂投影摘要必须相同，B 的复核提示单列。每稿一份完整冻结件，恢复时核对输入、代码、解释器、配置和内容摘要，错误、隔离不成立或部分失败立即停止。评分器在单独命令中验证全部冻结件后才读取规则原件并核对摘要和出处。规则行号重合仅衡量可回查程度，不能证明提取语义。
5. 试跑前另用合成卡牌、背包、原创词及否定动作做真实包规则核对。格挡时效未给出只追问，跨回合保留无时效追问，拒收与销毁分开，原创词零命中不判错，截去否定词时提示复核。它们只验证确定性行为。

## 2026-12-19 的证据

8 项定向测试通过。试跑覆盖大小各 5 稿。small 为 beat_bistro、bin_bit、chalk_escape、greedy_die、mini_nonogram，big 为 afterglow、anomaly_factory、backwalker_camp、cold_case_archive、siege_deck_2d。依据旧回放记录纳入多个题材、不同大小和已知失败类型，用作流程回归。历史完成 8 份，超限 2 份。两个有效配对为 greedy_die 与 anomaly_factory，6 份在两臂均未通过严格核验。有效稿覆盖 668 行、1,326 次分句查询、1,347 个可见候选、49/49 条规则出处行，未产生可证实的检索修正。第二次运行逐稿显示 resume，哈希不变。

| 文件 | SHA-256 |
|---|---|
| run.json | ef07a0994453d0a7430454af4ee979404d44beb737df88c67ecb4de98600cff3 |
| pilot.json | 307b748adc68a2c887e1c17f4f43150fc916f2dab1da9264d1dd7fa176ff0419 |
| score-pilot.json | a7945c5a6652b247a44a2ae2ebf5c77895edcb66c7cb18ddb33a4c3b4ac360ba |
