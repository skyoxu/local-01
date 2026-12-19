# 增量审核与对账

## 范围
本机 Local 01 main 从 a78e4be 开始，Local 04 只读 main 2842fbe3。输入为 execution-plans/2026-12-19-local04-gdd-integration.md、提供端 docs/workflows/local-01-kb-contract.md、kb/gdd/README.md、gdd-integration.md、整源发布回执及双方 12 月 19 日补充要求。提供端 T01–T07 的既有报告只作输入。用户范围为本地实施及隔离验收，保持原有 H1、默认算法和首提边界。

## 需求差异与执行顺序
|需求|基线与差异|增量与验收依据|
|---|---|---|
|E12.1，UAC-04/19|基线 workbench、工作台前端和 scripts 未发现 local-kb.request 消费入口。已有成果目录只管理项目件|只读查询与固定版本重开，真实视觉及旧件缺失|
|E12.2，T01–07|无 local-gdd.request 适配。演练包只排除一稿|固定包及回执，双模式分离、批次校验、异常与隔离反例|
|E13.1，T08|mechanics.project 已核对明细和引文，没有外部对照|原稿与候选分区。拒收与销毁、跨回合例外、零命中|
|E13.2，T09|mechanic_grill.offer 已校验修订和明细|复用身份核验，CLI 和工作台同一服务，过期和越权拒绝|
|E14.1，UAC-04|InspectionEdit 能修订和访谈，缺少来源与差异|真实入口查阅、采纳为草稿、拒绝、暂缓及恢复|
|E14.2，UAC-05/19|已有预审、签认和重导|合成项目与冻结快照回归，不新设引用条件，不代签|
|E15.1，T08|历史首提有原始回执，历史评分投影不能替代首提|同字节、分进程和过滤闭包，十稿预检及恢复|
|E15.2，T08|全部样本曾参与历史回归，旧模型有超限|百稿清单、分层成本与证据，未知和不可归因分列|

## 七阶段审核记录
按 review-delivery-workflow 对照原文和真实入口，只记录 P0/P1 及显著 P2。采用 BMAD 7.2.1 的 PM、架构模板、PO 票据与 Build Auto。没有引入额外的 VDD 文件格式。

1. 需求。区分“只读”与“接受”。读取绝不改稿，接受只将候选带入已有草稿。用户确认保存才改变项目件。固定在 INV-7。
2. PRD 2831c81。查验创作者与维护者路径、采用与拒绝、收益分母、无资料时的继续操作。工具的英文措辞提醒不改变中文约束。
3. SPEC 129135f。确认 CAP-12 至 15 保留来源隔离、历史导出、角色及非目标。后到的整源排除包替代单稿演练包。
4. 架构 93d4091。AD-16 至 18、ADR-0053 与 SPEC 同步，限制本地可信配置，评测与创作不得降级互换。核对首提、迟到结果和旧 H1 读取边界。
5. 计划 5d226c1 与 plan-kb-review.md。初稿在 Epic 文件使用数值依赖，BMAD 无法解析。改用 epic 文件名后，tickets status 校验 4 个 Epic、8 条 Story，唯一首项 12.1。Build 矩阵补齐八条独立断言。计划通过只表明可以实施。
6. 实现。BMAD 的独立 Quick 审核和七阶段第六阶段检查分别进行。直接检查调用方、身份与工作稿复核、引文、候选范围、只读子进程、独立评分及恢复。Quick 的七项均为会影响用户判断、协议状态或可复验性的 P2。按 plan-kb-review.md 的七行记录修复。复核发现预先摘要不匹配仍会使整批评分停止，在合成样本复现后单独修复。未发现本增量遗留的 P0/P1。无逐项红灯记录的部分不主张严格 TDD。
7. 验收。按 e2369a5 的算法锁核对 v4 成对冻结、独立评分与恢复，按下表核对实际消费者。认定本次增量的八条 Story 有工程证据。验收范围不覆盖正式切换、真实创作者签认、模型重新生成或全仓无故障。

## 最终对账

以下路径相对 Local 01。机器记录在 `logs/local01/verification/kb-review-5d226c1/`。完整性校验命令为 `runtime/venv/Scripts/python.exe -B -X utf8 -m unittest discover -s workbench/tests -p "test_*kb*.py" -v`。原计划多传 -t . 导致发现失败，已按项目的命名空间布局修正。

|Story|实现与复核|结果及直接证据|
|---|---|---|
|12.1|a64ad62，kb_reader.py、kb_reader_io.py|完成。v1 的真实旧视觉、合成退役、18 例冻结、错快照及只读边界。见 kb-fixed.txt 与 docs/workflows/kb-reader.md|
|12.2|012af44、0d3260b，kb_reader_gdd.py|完成。两个发布件、批次顺序、截断、逐项故障、假零命中与原生错误。无上游变更|
|13.1|80fd834、8a9c1a7、52c7e5a，kb_review.py|完成。中英文条件、否定与部分引文、同行无关效果、创新零命中。局部提示不能代表整稿语义判定|
|13.2|15ad028、9a2cedb，kb_service.py|完成。四条 CLI 动作对齐，拒绝过期、外来和观察者请求，取消不重发。见 docs/workflows/kb-review.md|
|14.1|6bd0583、0ce68b8，KnowledgeReview.tsx 及 InspectionEdit.tsx|完成。studio.txt、build.txt，前端 59/59，切换、受控草稿、迟到拒绝与无配置|
|14.2|4a7070c，test_kb_edge.py 和 kbEdge.cjs|完成。真实 Edge 158.0.4370.45，10 次查阅请求，含两类取消、重载、零命中与访谈衔接。合成首提和受控访谈，0 次真实模型，0 次保存|
|15.1|65bc525，prepare.py、run.py、worker.py|完成。单稿受控 Python 进程、六项拒绝探针、批次比对和十稿恢复。不能用作任意代码的 OS 沙箱|
|15.2|103cd70、6fb712a、8153dcc、e2369a5、dd5f8dd|完成。v4 全量 100/100 冻结及恢复，严格配对 3/100。2、3、4 三轮核对除计时与运行锁外判定和评分一致。详见 docs/workflows/kb-evaluation-results.md|

### 证据与边界
- T09 UAC-04 已在隔离项目验证真实 Edge、CLI 和本地读取器。首提和访谈响应均来自测试适配器。UAC-05 验证零引用、并列、零命中、无库和缺证，真实 H1 不参与。UAC-19 用合成冻结快照完成离线重导。最近一次记录为 `logs/local01/workflow-build/checks/11.4-export-edge-837cd59f312b4ba0b72ba92142308dcd.json`。不改交付格式。
- T08 当前工作台只对已有核实明细主动查阅。百稿实际使用历史同答，逐项验证发出记录及请求摘要。未动真实创作者项目，卡牌边界用合成样例，无法证明对真实卡牌或未知游戏的收益。真实 GLB 只另做按任务结构检查。维护者无需变更 Local 04。保留用户原意，未审核的自然语言条件仍由作者判断。
- 新增 48 项 Python 测试均已执行通过，末次评分改动另复跑相关 11 项。实际浏览器、离线 ZIP 和 CLI 可查 docs/workflows/kb-studio.md、kb-fixed.txt。前端测试应在 workbench-ui 下运行 npm.cmd test，混用根目录启动的首轮 node.txt 不用于判定。正确工作目录下 59 项全部通过。原工作台 JS 逐文件串行 310/313 同时核对 baseline-cjs-all.txt 和 current-cjs-all.txt。稳定失败涉及导入轮询、简报恢复用语、访谈标签旧夹具。基线临时包另缺服务文件，该额外错误不计入对比。并发混合首轮的一项会话进度失败串行未复现。
- 整仓工作台回归不是全绿。既有 Python 初跑记录 existing-python.txt，1022 项中有 12 个失败、20 个错误记录，含子例及导入错误。按测试目录补齐模块查找后 imports.txt 的 71 项通过。其余三项导入和一次浏览器票据清理已在 retry-five.txt 中通过。17 个测试方法在原版 a78e4be 的隔离夹具上也未通过，见 baseline-py-good2.txt 与 baseline-py-good3.txt。覆盖旧成果命名、工作稿分支、认证与操作轮次、交付、支柱和项目扫描。登录恢复的错误码随本机配置变化，无法断言根因完全相同。未改旧断言或替换用户配置。
- 额外一项 test_cli_preserves_chat_txt_bytes_offsets_and_recovered_gdd 的断言执行结束后，Windows 清理临时 opencode.db 返回 WinError 32。单独复验仍出现，隔离原版未复现。尚不能认定原因，保留为未关闭的环境或生命周期风险。未检测到该临时路径遗留的 Python 或 OpenCode 测试进程。
- 首轮全量启动时为 4a7070c。后续改动限于新增读取、对照、离线评测、相关测试和文档，已按变更范围重验。未把历史测试记录改写成最终 SHA 的全量通过。没有改动历史恢复草稿。
