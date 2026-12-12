---
title: "E03.2 核对 SPINE 支柱与视觉"
type: feature
ticket: 2
created: 2026-12-10
status: built
baseline_revision: 577fc0311f6e1a34bd2b354b91ea74f29652a2b3
route: full
route_source: pinned
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 3
followup_review_recommended: false
context: ["AGENTS.md", "docs/agents/12-execution-rules.md", "docs/adr/ADR-0011-windows-only-platform-and-ci.md", "docs/adr/ADR-0031-security-profile-host-safe-default.md", "_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Traces:** E03-REQ-05, E03-REQ-06, E03-REQ-07, INV-1, INV-5, OKR-3.

创作者需要判断支柱能否指导草稿取舍，并保留机制与支柱发生张力时的决定。对所选 GDD 提供有原文出处的六类 SPINE 审阅、一项设计测试、创作者处置记录和同修订视觉资料。

## Boundaries & Constraints

**Always:** INV-1 核对工作区、项目、选中的不可变 GDD、原生执行与创作者处置的归属。INV-5 区分当前有效依据与历史记录。沿用执行器隔离和 GDS 目录。冲突可回到原文，审阅判断单独显示。

**Never:** 新增 GDS、执行器或模型权限超出范围。模型无权改写草稿、替创作者做决定、签认 H1、生成导出资料或改变交付状态。E03.3 负责 G1–G4，E04 负责访谈，E05 负责 H1 组合与签认。

## I/O & Edge-Case Matrix

| ID | 场景 | 输入和状态 | 预期 | 错误处理 |
| --- | --- | --- | --- | --- |
| E03-REQ-05 | 支柱与实际选择 | 设计愿景、两条支柱、承诺预知代价及翻牌后揭晓机制 | 分别展示单条校验和改写、整组覆盖、冲突、补充及机制适配。提供两处确切原文、实际取舍及可观察问题 | 无出处的猜测不能算证据。没有发现时如实显示 |
| E03-REQ-06 | 创作者处置 | 采纳、修改、拒绝、保留有意张力 | 保存原理由、修改前后、原发现、原稿修订、张力范围和重放回执 | 拒绝错项目、旧来源、伪造目标或越权写入。同操作只登记一次 |
| E03-REQ-07 | 同修订视觉和交互 | GDD 视觉段，可选原生 UX DESIGN.md 和 EXPERIENCE.md | 显示原文、修订和出处。改稿后仍可查看旧资料 | 标明缺项。旧、错项目、混合来源或不完整配对不能计当前 |
| INV-1, INV-5, OKR-3 | 评审时改稿 | 在 K 阶段接受新版或换项目 | 保留历史，并仅以当前材料为有效依据 | 迟到的模型或人类写入不得影响另一草稿 |

</intent-contract>

## Code Map

- `workbench/execution_intent.py`、`execution.py`、`execution_runtime.py` 核对操作、工作区和项目身份，按选择派给唯一执行器。审阅专用结构由 `workbench/pillars.py` 与 `pillars_state.py` 保存。
- `workbench/gds_sources.py` 解析不可变原件，`design_projection.py` 验证短引文与原文位置。只把所选 GDD 材料送入该审阅，当前的相关规则可辅助取舍。
- `workbench/gds_execution_state.py` 保存原生 UX 产物身份。按项目、任务、操作、修订、原稿和哈希核对 `DESIGN.md` 与 `EXPERIENCE.md`。没有匹配文件时仍可看 GDD 原文。
- 浏览器和 CLI 走原有认证回环服务，所有原文以安全文本显示。网页支柱模块复用同项目轮询和历史读取。

## Tasks & Acceptance

**Execution:**

- [x] 小节 A。CLI、真实 Edge 和 Codex 下实施六项有出处的审阅和设计测试，观察冲突两处原文后单独提交。
- [x] 小节 B。按同源修订保存四种创作者处置和理由，验证同操作重放、新版或切项目时历史仍可读，再单独提交。
- [x] 小节 C。GDD 原文视觉和交互，以及同修订、原生配对 UX 原件可查看。排除过期、跨项目或不完整证据并单独提交。

**Acceptance Criteria:**

- E03-REQ-05。当创作者审阅选中 GDD，工作台应分别显示六类结果，提供对应取舍、原文和可观察问题。
- E03-REQ-06。当创作者采取四种实际处置之一，服务应绑定所见原稿与发现，保存文字与理由，并为同操作返回原回执。
- E03-REQ-07。当创作者打开某修订的视觉资料，服务应提供该版 GDD 引文及适用的原生 UX，区分历史与缺项。
- INV-1、INV-5、OKR-3。若当前材料已变化，服务应保留旧结果和决定，拒绝将它用作新版或其他项目的处置。

## Implementation Notes

不可变意图在运行归档前按原文本保存，SHA-256 为 `09b9a72d7089d61dc50f21717c6afd05b8ebd8735e277525afef3b80e83f7a63`。本页为等义中文归档。

- 原生支柱审阅、创作者处置、同修订资料分别见 678e059、763a999、542e0fb。原生回执在 logs/local01/verification/story-pillars-native-Nf2LVq/。新生成调用被拒绝后未执行，验证使用已授权 E02 原生 UX。

- 修补 5f8d1fe、199f821、2fbe716、72116b1 后重新核对真实方案采纳、重放、正文与 Windows 回执。

- 第二轮修补 b27675d、eae20f0、d56bbd9，核对原生 GDS、特定发现、真实原件与视觉边界。

- 第三轮修补 1a18dc4、46ed2e5、4d598d3，在原生工作台核对机制正文、分类视觉与旧稿回执。

## Plan Change Log

### 2026-12-10 — 结合两路审核修补

保留原计划意图、三笔已验证本地提交、已有 UX 原生证据和真实审阅回执。本轮按以下依赖权衡最小修补，每小节验证后独立提交。

- 加入受控的明确方案采纳、逐条机制适配和关联设计测试。保持过去的绑定、原始出处、理由和模式历史。旧的可证已授权回执继续可读。真正的候选文字作为创作者选择保存在对应发现的回执中。对来自同一支柱的两个片段、把已知机制误标为支柱及对支持项保留张力加具体回归。
- 保留已提交回执的浏览器重放标识直到确认刷新。验证确认响应成功后历史查询失败、相同内容再次提交可读回同一条记录，并保持真正不同的后续创作者处置可记录。
- 视觉组合正确识别带或不带冒号的独立小标题及普通叙述。隔离无关章节。跳过 UX 元数据开头，呈现具有行号和短引文的视觉与交互正文，保持原件入口和哈希/同源守卫。使用已经授权的原隔离 E02 UX 正文检验最终显示。不重新触发被拒绝的 v2 UX 生成。
- 修正干净检出测试夹具父目录，沿用隔离日志位置。不可变意图本轮不改字面，结束后档案中的说明文字采用中文等义版本并保留确切原稿依据。均依原授权、不增加 GDS 能力。


### 2026-12-10 — 适配原生 GDS 与真实审阅条目

在保持已验证提交和来源隔离前提下，完成三个最小修补。第一小节核对原生 GDS 标题、嵌套条目及普通文本证据边界，同时对已有授权的原生 GDD 做真实只读重放。第二小节校验设计测试准确关联具体发现，并让未经新分类复核的历史评审保留原有回执但限制新处置。第三小节若剩独立且可核验的视觉标题与纯文本修补，验证后单独提交。合并切片仅在两项共享同一实际验证边界时。至少保留对应负向回归与已通过成功入口的新证据；原先被拒绝的新 UX 生成保持未执行，允许确认已授权原生产物的读取。


### 2026-12-10 — 证据和刷新边界

保留之前真正通过的三类入口和既有回执。按样例最小范围完成单独提交：先做支柱围栏与正文证据，覆盖长短围栏、同级不同条目、带正文的同行标签和纯标题。再处理视觉混合标题、纯文本技术边界、缺少目标类别时的显式结果及原件入口。最后处理已观察到新版但旧卡片请求失败时的准确显示、后续刷新和正常同操作重放。每小节在对应真实或确定性验证后提交。继续使用已授权旧原生 UX，只读核对，不重试被拒绝的新生成。后续中文归档由协调会话完成。

## Review Triage Log

### 2026-12-10 — 首轮复核
- verdicts: 7 findings — high 3, medium 3, low 1, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` 两个不重叠短语仍可能来自同一条支柱。对可识别的支柱、机制和愿景原文保存本地出处身份，并用不同的原文条目或段落验证必要的不同引用。未知原文保留可读但不得伪称已证实分类。
  - `[medium]` `[bad_plan]` 页面上的设计测试未显示对应发现。跟随确定的 finding ID 放到关联发现中，展示具体方案和引用。
  - `[high]` `[bad_plan]` 混合总体结论无法核对单条适配方向。机制发现分别保存支持或张力，旧结果的未知方向保持可读，不允许假定张力。
  - `[high]` `[bad_plan]` 保存处置后刷新失败可导致同一表单双写。只在页面真正取得已保存记录后完成此次提交状态，否则保留相同的原请求及操作 ID 用于重试。
  - `[medium]` `[bad_plan]` 视觉解析会漏掉无冒号的普通中文描述，也会越过其它纯文本标题。使用明确的边界、同行内容与独立标签规则，保留正确案例。
  - `[medium]` `[patch]` 干净检出可能没有日志目录。测试夹具应自行创建已允许的隔离父目录，验证原有终端测试仍可执行。
  - `[low]` `[patch]` 计划正文语言应按仓库约定使用中文。保留 BMAD 本轮不可变意图的原件，运行完成后按等义翻译归档，后续新计划直接使用中文。

外审 A 的 P1 指出机制取舍的「采纳」没有选项和措辞。绑定具体候选、所见原文和操作，以准确回放。P2 指出混合适配按整体状态误开放张力，与 Quick 第三项同源。另一 P2 发现实际 E02 UX 文件开头只有元数据，组合入口没有指向其视觉/交互正文；中文冒号单独占行也漏掉正文。复用已鉴权的现有原件入口，摘录须有真实正文可核对。候选 `542e0fb5d2e4b379ac577f00faedbad674c880c2` 上已有 137 个通过用例、真实六项审阅和保留张力回执。


### 2026-12-10 — 修复后复核
- verdicts: 5 findings — high 2, medium 2, low 1, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` 嵌套的同一条支柱说明可误算为两条冲突支柱。用 Markdown 列表缩进及条目层次区分真正对等的条目，并保留真实 GDS 标题和普通文本。
  - `[high]` `[bad_plan]` 只换发现索引，原针对另一机制的设计测试仍可绑定并被采纳。将测试锚定到它所属发现的实际机制原文。校验清楚、可测的原文术语或同一引文与可观察问题，并拒绝明确错绑。
  - `[medium]` `[bad_plan]` 老结果没有复核过的出处分类。保持原审阅和既有回执可读、同 ID 可重放。要求当前有已核定出处的结果才接受新增决定，网页同样区分可以提交的事实状态。
  - `[medium]` `[bad_plan]` 中文叙述及带同行文字的新章节边界仍会漏收或混入。修复「画面风格为」和「世界设定：…」样例，并核对已锁定 GDS 的合并视觉标题。
  - `[low]` `[patch]` 中文等义归档在 BMAD 程序的不可变意图阶段结束后完成，保留原合同校验依据。

外审 A 复核发现已授权且真实的 GDS 0.7.2 原稿使用 Core Concept、Core Gameplay Loop 和 Art and Audio Direction。当前源码漏识别前两类结构及视觉合并标题。以锁定原件和已生成 Lantern Tide 原生夹具为可核对依据，对 Core Concept、设计目标、Core Gameplay Loop、Win/Loss、Art and Audio Direction 增加原文证据适配。避免把不相关正文算进材料。先前的选项采纳、真实决策重放、正文与原件入口均已有真实证据，142 项在更新候选实际通过。


### 2026-12-10 — 拟归档候选复核
- verdicts: 5 findings — high 3, medium 1, low 1, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` 配对围栏只比较字符，较短围栏会提前结束较长代码示例。按围栏长度及合法关闭语法隔离示例。带缩进的代码与同项目列表延续应区别。真实原文引句不以代码中的示例混充支柱。
  - `[high]` `[bad_plan]` 纯标题可以支撑本应有原文机制行为的设计测试。机制引文应至少覆盖正文或者带正文的同行标签中的实际行为。只有标题时按不足处理。
  - `[medium]` `[bad_plan]` 组合标题下的纯音频正文被标为视觉，缺少特定 UX 章节时可能用普通正文冒充。保留有效原件入口，呈现能独立核对的实际摘录，不可定位时显示缺少摘录。外审的「技术规格：…」纯文本边界同小节修正。
  - `[high]` `[bad_plan]` 新版已观察到、旧评审刷新失败时，页面仍显示旧稿为可处置。禁用待核对视图中的决定，在正常轮询或明确重试后恢复已核对的当前/历史状态。同 ID 的已保存回执在原操作下仍可读回。
  - `[low]` `[patch]` 完成本轮后按中文等义归档，原始意图保存校验依据。

外审 A 确认更早两轮的锁定 GDS 原文、明确采纳、旧处置重放、真实 GDD 原文及已授权 UX 原件通过指定场景。余下确认 P2 是纯文本「技术规格：最低 8GB。」及后续技术正文混入视觉。当前候选的终端复跑是 148 项通过，不替代这些新增反例。


### 2026-12-10 — 第三轮复核
- verdicts: 6 findings — high 2, medium 3, low 1, false 0, maybe-false 0
- findings:
  - `[high]` `[patch]` 加粗列表标签如「翻牌时机：」仍可冒充机制正文。排除通用的无正文标签，保持真正的同行机制行为可引用。
  - `[high]` `[patch]` Markdown HTML 注释中的废弃条目仍可形成两个所谓冲突支柱。忽略注释，不改变原文本的行号与偏移。
  - `[medium]` `[patch]` Markdown 同行标题中的视觉与交互正文被跳过。只摘录具有语义正文的部分，保持正确行号。
  - `[medium]` `[patch]` 多行 YAML 键及列表仍可能进入 UX 摘录。用合法包头边界和 YAML 键识别排除全文。
  - `[medium]` `[patch]` 测试文件 408 行。将最近新增的决策或投影回归移至同功能的小模块。
  - `[low]` `[patch]` 完成不可变意图阶段后进行等义中文归档，绝不覆盖原意图证据。

外审 A 确认技术规格边界及视觉 classification 已达实测要求，并发现引用块内围栏代码仍可冒充正文。共用同一 Markdown 边界修补中处理引用块围栏和注释，验证代码原句不会作为声明的机制或支柱。保留实际反例和已授权的原生证据。

## Design Notes

资料库 v8 原稿 SHA-256 为 `e8f550cb487cbceb5186c1031d76752f662f6614fcab5464db4a5e85eac637e4`。已核对 §2.3、§4 和 §6.3.1。将 SPINE 的结构校验、改写、整组覆盖、冲突、补充和适配六类提示适配为中文示例、类型化输出及原文引用，将决定留给创作者。论文作者为 Julian Geheeb、Marvin Julian Schwarz、Daniel Dyrda 和 Georg Groh，适用 CC BY 4.0。参考 Donchitos 固定提交的实际取舍与正反例核对。支柱数量建议只作编辑提示。 [SPINE 附录 B](https://arxiv.org/pdf/2605.09767v2#page=16) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [支柱模板](https://github.com/Donchitos/Claude-Code-Game-Studios/blob/abc0de79d6ceb0b5d7aa693945849b3937afbe6a/.claude/docs/templates/game-pillars.md) · [支柱压力测试](https://github.com/Donchitos/Claude-Code-Game-Studios/blob/abc0de79d6ceb0b5d7aa693945849b3937afbe6a/.claude/docs/director-gates/cd-pillars.md)

原件保持准确，模型审阅仅供创作者判断。实际操作使用独立测试项目并留下回执，其他验收与平台关口各自记录。

## Verification

- Windows 执行 `python -B -m unittest discover -s workbench/tests -v`，对改动的 JavaScript 执行 `node --check`，执行 `git diff --check`。
- 真实 Codex、Edge 和项目 CLI 验证预知代价与翻牌揭晓原文、六类评审、具体取舍与可观察问题。
- 在隔离项目验证四种处置、实际保留张力与方案采纳，分别验证保存、幂等重放、查询故障、换项目后和新版后的历史读取。
- 核对当前 GDD 与同稿已验证原生 UX 正文及原件读取。记录回执并停止各测试服务。

## Auto Run Result

Status: built

候选 `de68db8c5ec75a582b5607002e452ae61be23e38` 完成 E03.2。三个可独立验证小节及后续修补均留有单独本地提交。BMAD Quick 记录在本计划，外部 A 对最后修补的两组定向证据复核均通过。全量 Windows 160 项通过，JavaScript 语法及 Git 差异检查通过。

- 六类审阅已通过实际 Codex 和 Edge 核对，可打开对应原文并在同一问题下采纳具体方案。 [审阅及采纳](../../../../../logs/local01/verification/story-pillars-body-native-ujRIGy/result.json)
- 创作者测试处置跨入口可查。同操作重放维持一个回执，换稿或查询故障时旧卡片正确转入待核对或历史。 [处置回执](../../../../../logs/local01/verification/story-pillars-native-Nf2LVq/disposition-result.json) · [修订刷新](../../../../../logs/local01/verification/story-pillars-body-native-ujRIGy/revision-refresh-result.json)
- 同源视觉和交互可读。验证了已授权的 E02 原生两件套的正文、完整文件及哈希。对新测试 GDD 的 GDS UX 生成被自动审批拒绝，原因是额外生成与数据传输授权不足，该调用未执行。 [资料回执](../../../../../logs/local01/verification/story-pillars-visual-classification-uVxuAb/visual-classification-result.json)
- 仍待既有 OpenCode 正向、Explorer 实体双击及 Retry，以及创作者 H1。 [Windows 回归](../../../../../logs/local01/verification/e03-pillars-de68db8-tests.txt)
