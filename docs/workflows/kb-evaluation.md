# T08 原稿复核的隔离运行与十稿预跑

E15.1，ADR-0047、ADR-0053。所有命令在 Local 01 根目录运行，使用现有本地数据，无网络、无模型派工。结果写入已忽略的 `logs/local01/mechanics-evaluation/kb-a2z/<run-id>/`。复验旧记录使用同一运行 ID，新的配置、代码或输入须用新 ID。预跑后才允许扩大到全量，冻结前不评分。

迁移发布目录后代码指纹已变化。历史 `a2z-e15-v4` 保持封存，复测示例使用独立运行 ID。

```powershell
$py = 'runtime/venv/Scripts/python.exe'
& $py -B -X utf8 -m unittest workbench.tests.test_kb_evaluation -v
& $py -B -X utf8 -m scripts.kb_replay.run a2z-e15-releases-v1 pilot
& $py -B -X utf8 -m scripts.kb_replay.score a2z-e15-releases-v1 pilot
& $py -B -X utf8 -m scripts.kb_replay.run a2z-e15-releases-v1 pilot
& $py -B -X utf8 -m scripts.kb_replay.run a2z-e15-releases-v1 full
& $py -B -X utf8 -m scripts.kb_replay.score a2z-e15-releases-v1 full
```

## 按原版本复核 Capability 实验输入

在 Local 01 根目录运行下列命令。读取同级 Local 04 的 `kb/releases/<版本>/evaluation/`，仅使用固定的 `receipt.json` 和 `bundle.zip`。无需历史日志、模型、API 或构建步骤。Windows 建议正常克隆 Local 04。若做精简检出，先保留根目录 `.gitattributes`，再检出 `kb/releases/`。该文件固定 JSON 为 LF，避免自动转换行尾导致回执字节摘要不匹配。

```powershell
$py = 'runtime/venv/Scripts/python.exe'
& $py -B -X utf8 -m scripts.kb_replay.capability
& $py -B -X utf8 -m unittest workbench.tests.test_kb_releases -v
```

| 原实验 | 版本 | 标准机制定义 | 反例 |
| --- | --- | ---: | ---: |
| A | v2.4 | 545 | 0 |
| B | v2.5 | 564 | 0 |
| C | v2.6 | 564 | 37 |

复测入口 `catalog(version, root)` 返回定义、反例和视图摘要。B 和 C 的定义视图相同，仍分别检查回执、压缩包与反例归属。此项只验证原始实验输入及来源隔离。原模型答复、被其他脚本按摘要引用的旧实验脚本和打分结果保持封存，不能用旧脚本代替新入口。复算既有结果还需对应的历史答复与校验清单。

早期 `scripts/kb_cd22` 的 v2.1 至 v2.3 对照仍按原版本读取同一发布目录格式。Local 04 `7a27d1bc` 已分发这三个版本。缺少原包时停止。复跑 v2.3 与 v2.4 的成对实验需要两份隔离包，不自动改用新版。已封存的原始对照表可按指定清单摘要只读复核。

## 输入、权限和复核顺序

1. 受信准备器检查 `a2z100-sol-high` 的 manifest、收集脚本、每稿 GDD、原始回执和发送标记摘要。以 `74343b5` 的输入和 `d6a0255` 历史提示常量重建请求，核对原模型、high、128 KiB、完整行号及正文、body_sha、发出前后元数据。只读取旧收集代码的摘要。超限要求无发送标记。没有可证实的原始响应则计缺失或无效，不补发。每份本机历史回执和标记的锁在 `scripts/kb_replay/receipts.json`。评分时另查历史 CSV 的答复哈希。
2. 仅使用 Local 04 `kb/releases/gdd-v1/evaluation/bundle.zip` 和同目录 `receipt.json`。从 `6357670a` 起分发原 `2842fbe3` 的 A2Z100 整源隔离包，不能用早期同名评测包。固定摘要在 `scripts/kb_replay/run.py`。复核模式、ZIP、视图、索引、过滤器及逐源分母。四源可见 2,183 项，其中 gdi 1,750、ogm 225、genres 135、glb 73。提供端既有整源闭包证据为排除 100 原稿、600 合同和 1 个派生项。消费端仅抽查两个原稿和一项派生，不宣称重测 701 次。真实批次和单查一致，bin_bit 为 zero_hit，input.sort_side@0.1.0 以及 small/bin_bit、big/afterglow 原稿均为 id_missing，背包限一项仍 multiple，inventory.reject_full@0.1.0 为 ok。向真实受信适配器传入全零过滤摘要时返回 isolation_failed。没有创作库回退。
3. 每个可用答复进入一个新进程。预载可信算法后清空模块搜索路径与环境，启用 CPython 审计事件白名单、禁用常用元数据接口。每次实测文件、跨样本文件、目录、stat、套接字及子进程拒绝，六项全部拒绝后才发送该稿数据。仅在管道内提供当前 GDD、答复及历史发出的片段索引。父进程只代查该稿已核实引文所在行的分句，核对查询次数、身份和准入来源。该边界只适用于受控 Python 逻辑和纯数据，不提供任意代码或恶意原生扩展的操作系统级隔离。
4. A 与 B 各自以当前 fragments.restrict 和 MechanicSource.project 核验同一份首提。拒绝整稿时不查询。通过后 B 用同一行全部明确引文回查原文，复用工作台 review_many，每批不超过 32 个行为。候选仅供对照。两臂投影摘要必须相同，B 的复核提示单列。每稿一份完整冻结件，恢复时核对输入、代码、解释器、配置和内容摘要，错误、隔离不成立或部分失败立即停止。评分器在单独命令中验证全部冻结件后才读取规则原件并核对摘要和出处。规则行号重合仅衡量可回查程度，不能证明提取语义。
5. 试跑前另用合成卡牌、背包、原创词及否定动作做真实包规则核对。格挡时效未给出只追问，跨回合保留无时效追问，拒收与销毁分开，原创词零命中不判错，截去否定词时提示复核。它们只验证确定性行为。

## 2026-12-19 的证据

首轮 `a2z-e15-v1` 的 8 项定向测试通过。试跑覆盖大小各 5 稿。small 为 beat_bistro、bin_bit、chalk_escape、greedy_die、mini_nonogram，big 为 afterglow、anomaly_factory、backwalker_camp、cold_case_archive、siege_deck_2d。依据旧回放记录纳入多个题材、不同大小和已知失败类型，用作流程回归。历史完成 8 份，超限 2 份。两个有效配对为 greedy_die 与 anomaly_factory，6 份在两臂均未通过严格核验。有效稿覆盖 668 行、1,326 次分句查询、1,347 个可见候选、49/49 条规则出处行，未产生可证实的检索修正。第二次运行逐稿显示 resume，哈希不变。

| 文件 | SHA-256 |
|---|---|
| run.json | ef07a0994453d0a7430454af4ee979404d44beb737df88c67ecb4de98600cff3 |
| pilot.json | 307b748adc68a2c887e1c17f4f43150fc916f2dab1da9264d1dd7fa176ff0419 |
| score-pilot.json | a7945c5a6652b247a44a2ae2ebf5c77895edcb66c7cb18ddb33a4c3b4ac360ba |

## 评分范围修正

首轮百稿已冻结，`full.json` 的 SHA-256 为 `5a5559532485276d2567e923c76d58b7bdb7ace422635f89a28b540a9bdddc01`。首轮评分在 hell_casino 的跨行规则处报 bad_rule 后停止，保留原冻结件，未生成首轮全量评分。此稿的 11 个跨行区间在同一份 GDD 内逐字可核，其他 2,718 条规则为单行。原先单行限制仅适用于旧抽样数据。

修正后按原件同路径、同起止行、整个区间逐字相等、两处引文相等校验。只有区间内每一行都在同一份有效投影内才计出处覆盖。独立复读全部 2,729 条规则，确认 small 869 条单行，big 1,849 条单行和 11 条跨行。另在受限进程核对实际发出的片段索引和重新生成的行、键、片段边界，诊断原始引用失配，不修改拒绝结果。10 项定向测试通过，包含跨行校验、同一范围字符变动被拒和未下发短引文的脱敏归因。

因评分器也受算法锁约束，改用上述 v2 运行编号重新进行离线核验。第二轮运行的十稿产物如下，二次恢复仍为相同冻结值。

| 文件 | SHA-256 |
|---|---|
| run.json | 34ffec9f9bc575d79a70fc9993eade2b082dda8b85f93cd1128f3c324c8bef64 |
| pilot.json | 20fa7ebf7c262b72d59bd47a4854710c57ca336f60d537b6442c3aeb172bfa17 |
| score-pilot.json | 7e4e12db1f6af1f2eb293009505c80397087936f5567402479e90f2b0996707a |

## 审核后的复验
第三轮 8153dcc 已跑通十稿、全量、独立评分及恢复。补齐已在派工前判明原稿摘要不符的分支后，第四轮 e2369a5 才是当前代码的复验入口。两次都没有补发模型请求。旧记录只能用各自的代码锁复跑。对缺档、摘要不符且两臂都未运行的稿件，分母标记不可用。实际配对的原件或评分键改变仍立即停止。

第四轮机器输出存于 `logs/local01/verification/kb-review-5d226c1/a2z-e15-v4-*.txt`。预跑恢复 10/10，正式恢复 100/100。比较第 2、3、4 轮各 100 个冻结件，忽略时间与 run_hash 后，输入、核验投影、拒绝原因、候选和评分明细完全相同。

| 文件 | 第四轮 SHA-256 |
|---|---|
| run.json | ce6b0889b1dbadafe29baa65d931f1326b469d5a4ec6268e39d69ec51da63ded |
| preflight.json | 003e07ef781e213f703356d8506dfba7a0428f3269d71d8a457f97968e9f62a8 |
| pilot.json | a55d245ac9bc0fb54f0f2a65c7e423a279d2a70f8bc0c589697ed930ec00ceaa |
| score-pilot.json | 7d100b78a32b365e2c9b55d6c2fe487a7c96c8fafa6c2c6e228ccdffbe14e256 |
| full.json | 4aae7f731d128f806e9218516a26df3f40da3a24b3e6c997ad8b7d361f5252a0 |
| score-full.json | 9a5e53b724ca742a6dd711c41088a695e7b1bd1e8ab930f519726726d8c708ab |
