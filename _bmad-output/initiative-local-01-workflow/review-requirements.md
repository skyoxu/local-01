# 第二轮 · 直接核对工作流原始需求

2026-12-14 · [原文 v0.2](../../local01-workflow-requirements.md) · 源文件提交 63b2c62 · SHA-256 ed6a48cd92b5a92c9cbbdc2ed4955c64083a95f9c202597c872566c2951e036a。

## 2026-12-14 预审原文定向回读 · 39d9859

[DEL-04](../../local01-workflow-requirements.md#L199)、AC-15。针对下文 2803a97 的摘录偏差，已逐行核对 Markdown 行内格式、指向本作的混合报告及标题下的具体要求。受控冲突可回指简报原文与 GDD，签认入口保持关闭。含糊但涉及本作的材料交给已获预算的手动预审判断，匹配本身不派工。见[定向核验](review-stories.md)。本结论限于七个原样本及相关回归，不承诺任意自然语言的识别率。

## 2026-12-14 第三次双审后的原文回读 · 交付代码 2803a97

原文及[验收合同](acceptance-contract.md)未变。本次直接回读下列条款，其他场景沿用原始证据的适用范围。34 项要求与 23 个场景仍有票据引用。观察结果见[对应工程回读](review-stories.md)。

- [DEL-04](../../local01-workflow-requirements.md#L199)、AC-15。固定 1 人写在普通正文和列表时，关键行进入请求。四组受控冲突均为 conflict，can_confirm 为假。规则变化清空旧覆盖资格。预算不足、覆盖不全或不确定时不放行。自然语言判断仍依赖所提取的原文和实际提供方，本轮不评价真实模型准确率。
- [ART-04](../../local01-workflow-requirements.md#L91)、[DEL-03](../../local01-workflow-requirements.md#L191)、DEL-04、AC-15。公开研究没有单独完成义务，所采用的报告仍须有效。添加纯调查报告后，固定树保留所选版本，三组设计关系完成比较。再接入写有“Design constraint: campaign must also work offline.”的报告，比较覆盖增至六组，原背景不再阻断。匹配阶段没有模型派工，损坏引用仍会阻断。
- [STATE-04](../../local01-workflow-requirements.md#L135)、[CHECK-02](../../local01-workflow-requirements.md#L141)、AC-09、AC-10 的停止和定向重试部分。两组均在发送前停止。未新增笔记和仅新增无关笔记时分别重试，均取得原任务完成回执，各模拟派工一次。输入变更、发送不确定、授权或代次不一致时不得沿用该重试。未调整普通聊天、签认人或正式导出权限。

**仍有偏差。** [DEL-04 的混合研究对照](../../logs/local01/verification/3954cc0-fixes/mixed.log)显示，未加“设计要求”标签的单人离线约束仍可能被归入调查背景。引用有效性与语义覆盖应分别检查。[简报数字加粗](../../logs/local01/verification/3954cc0-fixes/markup.log)会漏掉人数行，[报告标题与约束分行](../../logs/local01/verification/3954cc0-fixes/split.log)会只送标题。三组原反例的修复不覆盖该新增 P1。 详见[独立复核汇总](../../logs/local01/verification/3954cc0-fixes/index.md)。

## 2026-12-14 第二次双审后的原文回读 · 交付代码 19bb349

[工程核对](review-stories.md)提交 54eccab 后直接核对下列原文条款。原文哈希及其他条目的历史结论保留。此处记录受影响路径的验证，未重跑全部 23 个场景。

- [ROUTE-01](../../local01-workflow-requirements.md#L64)、STATE-02、AC-04/17。设计模式可仅讨论，显式否定生成时不创建简报。后续主动生成时继续排除讨论内容。网页及服务均有针对性检查。
- [ROUTE-04](../../local01-workflow-requirements.md#L81)、ART-03/04/05、DEL-01/02、AC-05/13。访谈决定先存为可追溯草稿。从项目目录进入设计流程，选择原 GDD，使用“准备重新生成叙事”载入精确版本，检查后另行发送。新发布组核验后需显式选入，旧稿和历史签认不自动替换。未把未选的候选写入既有交付树。
- [DEL-04](../../local01-workflow-requirements.md#L199)、AC-15。三种简报措辞均有完整关键片段进入受控比较器，发现单人与双人冲突。原规则缓存不沿用。未测真实模型或任意自然语言的识别率。
- [DEL-05](../../local01-workflow-requirements.md#L205)、AC-16/21 及 [OQ-5 后续决定](acceptance-contract.md)。所有有效登录者可核对所选原件、预审发现和人工排除说明并亲自确认。观察者不因此获得编辑、替换或重新预审权。使用合成身份测试，未代签真实 H1。

逐项实测见[第一轮记录](review-stories.md)。真实项目预算、本人确认及正式出包仍需按原约定单独执行。

## 2026-12-14 修复后回读 · 交付代码 268562b

在[第一轮工程核对](review-stories.md)提交 9ea6db7 后，逐行核对原文的 34 个要求和 23 个场景。原稿哈希未变。[用户后续决定](acceptance-contract.md)只覆盖与签认及出包权限冲突的条件。各场景仍按原文编号，不能把新决定下的通过记作旧限制通过。

- **按原文修复**　[DEL-04](../../local01-workflow-requirements.md#L199) 和 AC-15 要求语义矛盾可定位。原先可能漏读分行的单人和局域网声明。现将字段名和值一并送入受控核对，保留双方文件与行号。未确定或缺少依据不能放行。[检查与引用](../../workbench/tests/test_delivery_fields.py)覆盖结构化材料，任意自然语言和实际提供方尚未实证。
- **按原文修复**　FLOW-01、FLOW-03、UI-01、UI-02、[CHECK-02](../../local01-workflow-requirements.md#L141) 对应 AC-03、AC-10、AC-18。选定 GDD 后仍能看到本稿进度、核验结果和失败重试。已验证[当前稿的运行图标和输入焦点](../../logs/local01/workflow-build/checks/10.1-evidence-1b4b6e7e5b414d8186f9520278caa8ad.json)及[定向重试、重开无重派](../../logs/local01/workflow-build/checks/9.1-edge-999be2a436704f38a614da459a46fe25.json)。
- **按新决定调整**　[ACCESS-02 及 H1 资格](../../local01-workflow-requirements.md#L155)、[交付条件](../../local01-workflow-requirements.md#L196)和 [DEL-05](../../local01-workflow-requirements.md#L205) 的固定所有者与主操作人要求已取消。AC-11、AC-16、AC-21 原来的身份反例相应改变。其余操作仍为单人，观察者不接管。H1 保留有效登录、手动同意、本会话已见、预审和版本重验。终端须使用有效命令会话。登录标识只记录入口主体，本机共用标识无法区分坐在电脑前的不同人。
- **保持原文的冻结语义**　[DEL-06](../../local01-workflow-requirements.md#L209) 和 AC-16 不变的部分包括签认不随新稿漂移、重导准确版本和独立重读。新旧格式允许其他有效登录者重导，原签认记录不变。临时访客在 [Edge](../../logs/local01/workflow-build/checks/11-shared-edge-c93e2cfb85bf42708afc58ca6ee74648.json) 只提交一次，重开后主动下载当前与历史两版，两个文件分别匹配生成回执。

其余场景保留各自既有证据，未把合成材料、测试凭证或受控模型记为真实验收。早期启动器记录和提供方实测仍按各自版本标注。当前正式启动器全程、真实第二受邀登录、当前 OpenCode 跨项目与 CLI 续接、实际研究取材和首次真实语义预审仍缺本版实证。公网服务未切换。个别回环测试有 Windows 10053 警告，详见第一轮。

## 先看三项目标

- **中断后继续**。按项目、主会话、子实例和输入框分开保存。服务重启和端口变化实测通过。确认未发和可能已发按回执区别处理，原轮次暂存结果可显式核对，不继承签认或预审授权。
- **项目成果可用且不串版**。项目视图共享，交付视图限定 GDD。跨稿同名文件不参与替补。派生稿按实际关系保留只读来源，预审及签认前先检查可移交性。
- **能判断何时可以交付**。三道操作常驻摘要。缺件、过期、未预审、无身份、未签认时按顺序阻止。能验证隔离交付包。OQ-5 已按新决定验证登录条件，真实材料交付由用户操作。

## 原文逐项核对

每行的需求号直接取自原文验收场景末栏。证据链接指向该组实测结果及复验前后的差异。真实的 Edge、服务、数据库与离线读取可搭配隔离项目及受控提供方，不能证明模型质量或真实用户身份。

| 原文 | 原要求 | 已核对的结果与边界 | 证据 |
| --- | --- | --- | --- |
| [AC-01](../../local01-workflow-requirements.md#L232) | FLOW-02、ROUTE-03 | 核对无简报时讨论与正式生成的差异。只在存在可用来源时开始 GDD，多份必须选定，已指定优先。 | [E08](tickets/epic-guidance/epic-guidance-retrospective.md) |
| [AC-02](../../local01-workflow-requirements.md#L233) | ROUTE-03、ART-06 | 需要研究且无报告时建议，已跳过保持静默。六步在原研究会话完成。另验单件下载，真实模型旧证据见 AC-19。 | [E08](tickets/epic-guidance/epic-guidance-retrospective.md)、[E10](tickets/epic-studio/epic-studio-retrospective.md) |
| [AC-03](../../local01-workflow-requirements.md#L234) | FLOW-01、FLOW-03 | 已存初稿前限制正式叙事和 UX。满足条件后并行，拒绝决定优先于迟到结果。 | [E08](tickets/epic-guidance/epic-guidance-retrospective.md)、[E09](tickets/epic-evidence/epic-evidence-retrospective.md) |
| [AC-04](../../local01-workflow-requirements.md#L235) | ROUTE-01、STATE-02 | 临时讨论不提交待答问题。切回原实例按问题继续，显式退出后手动恢复。 | [E07](tickets/epic-continuity/epic-continuity-retrospective.md)、[E08](tickets/epic-guidance/epic-guidance-retrospective.md) |
| [AC-05](../../local01-workflow-requirements.md#L236) | ROUTE-04 | 四阶段独立邀请，简报无需先有 GDD。预审前可跳过，矛盾可追问。暂停、去重、采纳及过期轮次分别核实。 | [E08](tickets/epic-guidance/epic-guidance-retrospective.md)、[E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-06](../../local01-workflow-requirements.md#L237) | ART-01、ART-02、ART-03 | 十个视图看到同一目录。并发修订保留父件、原生名、时间戳和版本。无目标不覆盖。 | [E06](tickets/epic-artifacts/epic-artifacts-retrospective.md) |
| [AC-07](../../local01-workflow-requirements.md#L238) | ART-04、ART-05 | 主子框检索、键盘操作、移除与激活状态并存。发送时重核，过期保稿，引用不修改树。 | [E10](tickets/epic-studio/epic-studio-retrospective.md)、[E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-08](../../local01-workflow-requirements.md#L239) | UI-02、STATE-01、STATE-03 | Edge 五次恢复包括刷新、切换、重开和服务重启换端口。检查草稿与原问题，派工、适配、原生发送、发布、写入增量均零。 | [E07](tickets/epic-continuity/epic-continuity-retrospective.md)、[E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-09](../../local01-workflow-requirements.md#L240) | UI-03、UI-04、STATE-04 | 关闭仅改变展示。确认未发再试一次，结果未知先查。分支只继承至指定主回复，分支原生响应受控。 | [E07](tickets/epic-continuity/epic-continuity-retrospective.md)、[E10](tickets/epic-studio/epic-studio-retrospective.md) |
| [AC-10](../../local01-workflow-requirements.md#L241) | CHECK-01、CHECK-02、CHECK-03 | 按保存事件、版本和规则去重。改机制重评，报告本身和建议决定不触发。分层、出处、失效和重试分别检查。 | [E09](tickets/epic-evidence/epic-evidence-retrospective.md) |
| [AC-11](../../local01-workflow-requirements.md#L242) | ACCESS-01、ACCESS-02 | 受控双身份先后及同时进场。一人负责编辑和预审，掉线不接管。签认和导出按新决定开放，其余未授权写入为零。仍需真实第二身份。 | [E07](tickets/epic-continuity/epic-continuity-retrospective.md)、[E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-12](../../local01-workflow-requirements.md#L243) | ACCESS-04、ART-06 | 主子仅允许 TXT。加号无手动取材入口。直接下载指令、无任务链接不触发。项目文件单件下载独立。 | [E10](tickets/epic-studio/epic-studio-retrospective.md) |
| [AC-13](../../local01-workflow-requirements.md#L244) | FLOW-01、DEL-01、DEL-02、DEL-03 | 同名异稿不借件。已选 UX 必须同组齐备，缺 EXPERIENCE.md 给定位。多个适用组不自动猜选。 | [E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-14](../../local01-workflow-requirements.md#L245) | CHECK-03、DEL-03 | 已完成的评审可保留意见。缺机制或已启用叙事未完成均阻断。直接请求也查资格。 | [E09](tickets/epic-evidence/epic-evidence-retrospective.md)、[E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-15](../../local01-workflow-requirements.md#L246) | DEL-04 | 本地错误零调用，缓存只复用有效关联，冲突指向两端，人工排除后须手动复查。受控模型，真实预算未核。 | [E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-16](../../local01-workflow-requirements.md#L247) | ACCESS-02、DEL-03、DEL-05、DEL-06 | 换选后旧页拒签，受控确认幂等。未签新稿不影响重导，同根两次决定仍能指定第一份原包。待创作者实际操作。 | [E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-17](../../local01-workflow-requirements.md#L248) | ROUTE-01、ROUTE-02、ROUTE-03 | 单一总路由选源、追问、转讨论。七项原生清单不扩展，游戏 PRD 没有进入主流程。 | [E08](tickets/epic-guidance/epic-guidance-retrospective.md) |
| [AC-18](../../local01-workflow-requirements.md#L249) | FLOW-01、UI-01、UI-02 | 核对空项目、已有项目和叙事条件，三栏、12px、编号、星号、完成线和绿色活动图标。真实启动空工作区另见下文。 | [E10](tickets/epic-studio/epic-studio-retrospective.md)、[E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-19](../../local01-workflow-requirements.md#L250) | ACCESS-03、STATE-04 | 历史真实 Edge 一次登录，两项目三会话，研究七次操作含保存。当前代码核对共享认证、模型及隔离，未重复真实提供方调用。 | [E07](tickets/epic-continuity/epic-continuity-retrospective.md) |
| [AC-20](../../local01-workflow-requirements.md#L251) | FLOW-02、ART-03、DEL-03 | 完整 TXT 原字节可核，来源不明不自动归属。新交付仍受简报、来源、完整检查和身份门槛约束。 | [E06](tickets/epic-artifacts/epic-artifacts-retrospective.md)、[E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-21](../../local01-workflow-requirements.md#L252) | ACCESS-01、ACCESS-02、DEL-03、DEL-05 | 旧身份条件已取代。受邀者及观察者可以签认并导出。失效登录、过期轮次和跨会话提交仍被拒绝。受控双身份通过。 | [E07](tickets/epic-continuity/epic-continuity-retrospective.md)、[E11](tickets/epic-delivery/epic-delivery-retrospective.md) |
| [AC-22](../../local01-workflow-requirements.md#L253) | ACCESS-04、UI-04 | 受限服务仅按任务委派，实测仅读、指定保存、失败和拒绝。受控传输核对引用、内容与项目内文件，未实际外网下载。 | [E10](tickets/epic-studio/epic-studio-retrospective.md) |
| [AC-23](../../local01-workflow-requirements.md#L254) | FLOW-01、DEL-02、DEL-03、DEL-05 | 正文已充分且未选 UX 时残缺候选不阻断。已选后缺件、错组则阻断，明确清除并重验后恢复。 | [E11](tickets/epic-delivery/epic-delivery-retrospective.md) |

## 场景之外的原文限制

- 第 2、3、9 节的十四项变化在流程、入口和后端分别核对。默认七项，从简报开始。讨论、研究和访谈不单独计入强制进度。叙事按稿插入。分层核验与支柱评审由成功保存触发。保留 [GDS 七项](../../workbench/gds_registry.py) 和[既有访谈上限](../../workbench/interview_rounds.py)，每次至多三轮、每轮六问。没有新增阶段常驻薄壳。
- 第 4 至 7 节继续使用原件、版本和来源文件名。下载前复核选定版本。观察者对单件仅预览，已签交付包可下载。材料服务不向聊天开放磁盘、删除、GitHub 操作或可执行文件下载。项目移除须确认，只隐藏项目。证据仅覆盖应用内受限入口，未做攻击测试。
- 第 8 节以明确 GDD 为根。一键匹配不会自动预审或出包。公开报告和简报可复用，勾选并不替换其他稿件。未证明从任意文件自动反查根，此项在原文为建议。摘要中的预审需要人工发起，语义部分每次至多一次合并调用，超出覆盖上限不放行。标题和短值按已识别格式摘录，罕见表述依然需要人工核对。
- 第 9 节限定增量。沿用[原有 Library r8 对账](../../logs/local01/verification/final-v8-library-r8-reconciliation-411d7d3.md)及其原始哈希记录，不改写当时的通过范围。r9 与 Local 04 r3 提出的唯一已发布主机制和版本锁定仍属独立差异。没有把样例视作正式目录，没有实现 Local 02、Local 04、H2 或扩大共享。
- 第 11 节对应[五项选择](acceptance-contract.md)。只有原操作人显式结束才重新裁定。旧材料先核来源。语义未决不放行。支柱任务失败单独重试，意见可不采纳。旧 PRD 入口保留兼容。

## 实测范围及尚缺的证据

1. **Windows 启动器**。使用本机 pythonw.exe 执行 GDD 工作台.pyw 并明确指定独立空工作区，连接预先启动的隔离 WorkspaceServer。默认 Edge 打开 127.0.0.1 端口 49645，启动器退出码 0，身份与项目列表 GET 均为 200，项目数 0，派工 0。电脑界面回读到“已连接 · 主操作人”“暂无项目”和 Studio 导航。登录状态和模型适配器受控。本次未重跑 Explorer 双击、冷启动、重试或整机重启。临时服务已退出，Edge 占用缓存造成测试外层清理报 WinError 32，未生成自动汇总 JSON。上述为本次控制台和界面实测记录，未把整段测试命令记为成功。
2. **真实身份与模型**。[已有登录实测](../../logs/local01/workflow-build/checks/7.1-login-prior-evidence-fd2c30a.json)的原生模型检查仅对应当时版本。[当前模型约束](../../workbench/opencode_research.py)保留 OpenAI GPT‑6.2 Sol。OQ-5 已决定。配对、受控受邀端与 CLI 已核对登录和版本边界，未使用实际第二个用户的账户。未改登录、计费、隧道或对外发布。
3. **正式操作顺序**。使用本版工作台，由主操作人打开实际项目，在摘要选择交付 GDD，一键匹配并解决缺项和歧义。确认 OQ-7 可用预算后手动预审，可跳过访谈。通过后任一登录者均可核对原件、摘要、决定和预审依据，亲自确认 H1。另行导出该快照，在独立位置用 inspect-handoff 核对成员、引用和决定。任何一步不满足即停在该项，不能用测试样本代签。
