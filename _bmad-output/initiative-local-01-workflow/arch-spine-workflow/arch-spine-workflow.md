---
title: "Local 01 · 可恢复的创作与交付架构"
template: arch-spine
version: 1.0.0
status: final
created: "2026-12-13"
updated: "2026-12-13"
sources: ["_bmad-output/initiative-local-01-workflow/initiative-local-01-workflow.md", "_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md", "local01-workflow-requirements.md"]
---

# Local 01 · 可恢复的创作与交付架构

## Table of Contents

[范围](#context-and-inherited-invariants) · [责任边界](#design-paradigm-and-boundaries) · [跨阶段决定](#invariants-and-decisions) · [恢复与兼容](#structural-seed-and-operations) · [能力与责任](#capability-map) · [待确认](#open-questions)

## Context and inherited invariants

本稿供 [SPEC](../initiative-local-01-workflow.md)、[PRD](../prd-workflow/prd-workflow.md) 和[验收合同](../acceptance-contract.md)拆票使用。以仓库 63b2c62 为现状基线。下文新增行为均待实施。没有新增部署或产品授权。

沿用[原架构](../../initiative-local-01/arch-spine-local-01/arch-spine-local-01.md#invariants-and-decisions)的 AD-1 项目单写、AD-2 本机启动与配对、AD-3 回执身份、AD-4 权限与核验、AD-5 签认与冻结。受邀访问按 [ADR-0035](../../../docs/adr/ADR-0035-local01-invited-access.md) 经既有网关，服务仍只监听本机。登录复用按 [ADR-0034](../../../docs/adr/ADR-0034-local01-shared-chatgpt.md)。E07 实施前须补记共享权限变更，E11 更新旧签认守卫的验收依据。保留原决策历史。

[INV-1 至 INV-18](../initiative-local-01-workflow.md#invariants) 共用。OKR-4 从同项目刷新扩至跨项目、关闭和服务重连，新增调用为零。OKR-5 从区分同名到并行修订、复用与缺件，跨树误入为零。OKR-6 从所有登录者正向交付到拒绝失效登录、跨会话确认和过期组合，误签为零。三项均要有成功样本。分档见 [OKR 表](../initiative-local-01-workflow.md#okrs)。

## Coupling radar

- E06 产出不可变版本，供 E07 续答、E08 选材、E09 核验、E10 引用和 E11 冻结。目录可以重建。不得靠推测补全来源关系。
- E07 管轮次和操作身份。E08 与 E09 使用同一套派工和回执。E10 只投影状态。E11 验证当前登录、会话、所见版本和明确决定。
- E09 和 E11 共用适用性判断。旧代码的支柱处置、叙事前提和 H1 身份都要改到实际服务守卫。界面隐藏不足以解决差异。

## Design paradigm and boundaries

保留一个本机服务。业务层只接受已解析的工作区、身份和目标，所有入口执行同一组命令或查询。界面无数据库写权，执行器只交候选。

```mermaid
flowchart LR
  Edge[本机 Edge] --> Auth[本机配对或 CLI 认证]
  CLI --> Auth
  Guest[受邀 Edge] --> Gateway[现有身份网关]
  Auth --> Service[工作区服务与轮次]
  Gateway --> Service
  Service --> Project[项目命令和查询]
  Project --> Store[(项目库和版本原件)]
  Project --> Jobs[带身份的任务及回执]
  Jobs --> Tool[现有执行器或受限资料服务]
  Tool -->|候选与来源| Project
  Project -->|明确导出已签版本| Package[冻结交付包]
  Package --> Reader[独立读取方]
```

工作区服务拥有轮次、身份映射和项目选择。项目库拥有成果、主会话视图、按输入框隔开的草稿、子任务检查点、决定与签认。任务运行目录保存作用域内的原生会话。登录存储不进入项目、快照或聊天。接收方只读包。

## AI and probabilistic boundaries

主助手只提出委派。服务先按项目、用途、阶段、版本过滤候选，再把必要片段交给限定任务。资料正文和模型建议均无能力改变权限、写入决定或发起下一轮。拒绝直接或间接加载七项以外的 GDS。结构检查、计算、轮次、签认和导出均由确定性代码执行。

已有模型配置保持 GPT‑6.2 Sol，校验执行器、实际模型和原生会话作用域。已有授权仅复用登录。未就绪、拒绝、超时、返回格式异常或依据不足时保留检查点并提示，不静默改用 Codex。访谈每次最多三轮，每轮至多六问。预审暂按一次合并请求估算，不自动重试。预算未确定前不以规划授权真实调用。

## Invariants and decisions

### AD-6 版本和来源

- **Binds** E06、E08 至 E11，OKR-5，INV-1、8、11、15。
- **Prevents** 同名覆盖、旧材料被猜认、复用简报后混入另一份设计。
- **Rule** 扩展 [候选历史](../../../workbench/gds_execution_state.py)和[来源选择](../../../workbench/gds_sources.py)。用项目、逻辑成果、不可变版本定位原件。登记保存时刻、当时文件名、类型、摘要、工作流、任务及每个来源的版本和当时文件名。派生件还记根和配组。先完整保存内容并校验，再在项目事务中一次公布版本、来源、保存事件和操作结果。中断遗留的未登记原件不可见，按原操作核对后方可补登。
- **Why** 文件名、时间和相同内容都不能证明血缘。更新先选目标，追加新版本。共用祖先不展开其他后代。复用经核实另建关联。

### AD-7 操作权与所有者

- **Binds** E07、E10、E11，OKR-6，INV-2、6、13、14。
- **Prevents** 远程请求丢失真实身份、两个首登同时写入、过期页面代签。
- **Rule** [网关](../../../workbench/shared.py)验证[成员](../../../workbench/invitations.py)，向[本机服务](../../../workbench/service.py)绑定可验证的会话身份和来源。网关与本机入口都不能从普通客户端字段接受角色。工作区服务必须区分受邀来源与真实本机入口。无法验证转交身份的旧网关请求须拒绝，不能回落到宿主身份。工作区单实例在持久状态里串行裁定本轮首次有效登录。每个写请求及派工前重验会话与轮次。除签认和导出外，还须核实操作权。结束轮次与提交写操作共用串行边界。处理中的旧请求不能越轮提交新决定。
- **Rule** 依照 [OQ-5](../acceptance-contract.md)，服务使用已配对本机、受邀网关或 CLI 交互会话的有效登录标识。H1 与导出无需固定所有者身份或主操作权。确认绑定登录标识、会话、项目、组合和有效预审。观察者只获得已公布的进度、通过预审的交付依据和已签历史，不修改工作台选材或偏好。无交互会话的进度查询不发放签认信息。邀请管理限本机。
- **Why** 同机不同人都可能落到同一个 Windows 账户。操作人掉线不交权，显式结束才可开启下一轮，原人重新认证可恢复。过期访问本身不延长。

### AD-8 恢复与派工

- **Binds** E07 至 E10，OKR-4，INV-1、3、4、8、12、13。
- **Prevents** 重新打开页面触发派工、另一标签覆盖新选择或误把停止当未发。
- **Rule** 以项目与主会话保存 Skill、讨论态、摘要或子标签、关闭选择。草稿再分输入框与步骤，独立保存正文和版本引用。实例保存步骤、待答、已答、固定输入、原生会话、任务和检查点。按修订条件写入，冲突保留本地输入并提示刷新。恢复先读视图和检查点，再以原游标订阅已有任务。主动关闭优先于默认值。分支只复制到选中回复的主对话。
- **Rule** 操作指纹包括项目、实例、基础版本、执行器与输入。先登记意图再派工。确认未发可按原操作重试，可能已发先核对，完成只回读。相同标识不同输入拒绝。取消指向任务，延迟结果仅归原任务。旧会话不可用时明确请求另开，不自动替换。
- **Why** [输入框暂存](../../../workbench/web/project-chat-composer.js)无法单独承担跨服务恢复。续答以服务记录为准，观察者导航只存在当前页面。

### AD-9 总路由

- **Binds** E08、E10，OKR-4、5，INV-4、7、10、18。
- **Prevents** 关键词代替明确操作、子会话互传原文、每阶段重复装载同一规则。
- **Rule** [设计委派](../../../workbench/design_flow.py)按需采用 local01-design-flow。保留七项原生技能，默认不加阶段薄壳。服务判断前置并固定输入，主会话给必要上下文，只因用户提问回读相关已验证结果。讨论、研究与待答分开。GDD 初稿保存后判断[叙事适用性](../../../workbench/narrative_options.py)，不等待支柱建议。拒绝后仅由用户重开。[访谈](../../../workbench/interviews.py)增加可直接指向简报的来源。以实例、阶段、输入和邀请时点去重，显式采纳才产生修订。

### AD-10 保存后的核验

- **Binds** E06、E09、E11，OKR-4 至 6，INV-3、5、8、16。
- **Prevents** 检查漏发、重复消耗和支柱意见自动触发改稿。
- **Rule** 服务只消费成功保存事件。按项目、版本、任务种类、实际输入及规则指纹登记唯一任务。GDD 保存触发[分层](../../../workbench/rule_checks.py)及[机制](../../../workbench/mechanics.py)，机制保存触发[支柱](../../../workbench/pillars.py)。通知可重复，登记不可重复。服务独立核对持久任务和回执，页面恢复无权补发。未派工任务须核对原授权及轮次，已派工任务只补原结果。失败由用户定向重试。
- **Rule** 规约和关联项变化只复查受影响证据，未变部分须记录复用依据。旧结果不算新版本通过。建议处理记录不触发检查。移除[交付证据](../../../workbench/handoff_evidence.py)中要求逐条处置建议的逻辑，保留机制和材料硬条件。任务失败仍为未完成。

### AD-11 选材和预审

- **Binds** E06、E09 至 E11，OKR-5、6，INV-5、11、15 至 18。
- **Prevents** 同名补错版本、未选残缺文件误阻断、旧预审授权新组合。
- **Rule** 项目服务从选定根沿已记录关系取候选，统一约束搜索、展示与提交。保留有效明确选择，唯一有效项自动匹配，多候选由人决定。已选失效必须提示，不能自动换件。核对 GDD 视觉与交互正文，只有不足或已选独立 UX 时才要求同版同组双件，合并后证据仍须充分。匹配和浏览无模型调用。
- **Rule** [预审](../../../workbench/handoff_review.py)仅在手动触发且材料、适用核验和必需流程通过后进行。比对规范化成员版本、内容摘要、来源、规则、影响资格的决定及证据。按完整组合缓存已验证结论。相同组合并发请求共用一次核对。冲突列双侧文件、位置及理由。服务失败、无法判定和有据排除分开记录。未选草稿无影响。选择或资格改变使旧审阅凭据失效，即使切回相同组合也需显式复审，可复用仍有效的检查结果。签认时重新算组合并核对审阅身份，改变所见即需重新预审。
- **Why** 缓存仅节约必要的语义核对，不能授予签认权。风格偏好和未采纳支柱建议不构成矛盾。

### AD-12 签认和独立读取

- **Binds** E07、E11，OKR-5、6，INV-2、8、9、13 至 15、17。
- **Prevents** 以本机进程名冒认用户、重复确认和历史包随新稿变化。
- **Rule** [确认入口](../../../workbench/delivery_owner.py)消除对 [本机用户名](../../../workbench/handoff_actions.py)作为签认凭据的依赖。服务串行核实 AD-7、本人明确确认和实际所见 AD-11。先校验完整原件，再在事务内按项目及不可变组合核对唯一决定，绑定身份、时间、修订、成员及摘要、证据、决定和冻结标识。同一有效决定重放只回读。拒绝旧页面、普通继续指令、自动任务和身份不明的请求。
- **Rule** 明确[导出](../../../workbench/delivery_export.py)仅从已签[冻结记录](../../../workbench/delivery_frozen.py)读取。登录者可重导其他人的版本，原签认标识不变。[历史入口](../../../workbench/handoff_export.py)使用同样的登录条件。清单最后发布，含相对引用、来源、延期和决定。保留旧清单读取分支。[独立读取方](../../../workbench/handoff_reader.py)校验所用格式、成员和引用。缺失、错配或未知格式报告具体错误，不联网补件。

## Consistency conventions

| Concern | Convention |
| --- | --- |
| 标识和时间 | 项目 ID、版本 ID、工作流实例、操作、事件、审阅、签认各有独立含义。时间存 UTC，文件时间戳供人识别。同刻同名另分版本。内容沿用 SHA-256 |
| 权限 | 服务端校验所有读取和更改。现有[请求策略](../../../workbench/request_policy.py)和[获取限制](../../../workbench/material_fetch.py)继续生效。仅授权任务确需资料时委派。[资料服务](../../../workbench/materials.py)只接受绑定当前项目和查证目的的受控任务。网页粘贴链接或输入下载命令不触发访问。仅读取不落盘，保存限当前项目。旧的手动获取请求不能继续起效 |
| 界面 | 复用 [Studio](../../../workbench-ui/src/live/Studio.tsx)与现有控制器。流程由同一服务投影，替换[旧清单](../../../workbench/web/project-list.js)。界面不推算资格，失败带原任务、原因和可用下一步 |
| 校验依据 | 仅记录验证需要的操作身份、项目和版本、游标、计数及原因。证据不含凭据、私有提示或原始工具明细。对每个失败断言实际原因与无副作用 |

## Stack

| Name | Version / source |
| --- | --- |
| 宿主 | Windows，现有 Python 标准库 HTTP 与 SQLite。沿用原启动器和配对 |
| 工作台 | [项目清单](../../../workbench-ui/package.json)既有 React 19.3.1、assistant-ui 0.15.40、Radix、cmdk、Lucide 和可调宽面板。无换栈或升级 |
| 执行器 | 维持仓库选定的 OpenCode 授权适配，Codex 独立可选。按运行时核对可用性。现有 GDS 注册以[白名单](../../../workbench/gds_registry.py)为准 |

## Structural seed and operations

```mermaid
erDiagram
  Workspace ||--o{ Round : records
  Workspace ||--o{ Project : contains
  Project ||--o{ Conversation : owns
  Conversation ||--o{ Workflow : resumes
  Workflow ||--o{ Operation : requests
  Project ||--o{ ArtifactVersion : owns
  ArtifactVersion }o--o{ ArtifactVersion : cites
  ArtifactVersion ||--o{ Evidence : scopes
  Project ||--o{ Review : records
  Review }o--|{ ArtifactVersion : selects
  Review ||--o| Snapshot : freezes
```

- 迁移在隔离副本先验。服务单写，短事务登记迁移版本。旧原件和签认只读，来源待核实单列。缺少可靠关联不得猜测。中断后先检查原记录和完成标记，重复迁移不新增版本。
- 运行中只对短状态变更串行，不跨网络持锁。服务启动核对未决记录和已完成回执。未确认结果、授权失效或证据不全保留待核对。重连本身不恢复模型执行。
- 回退 UI 或代码不能撤销操作权、签认或新格式记录。旧版不理解轮次、来源或新格式时停写，禁止把旧网关接回新状态。仅重建可派生的目录与缓存，按当前规则重新判断证据。保持原邀请策略及期限。
- 放行前以两身份并发、切项目和重开、重复事件和迟到结果、换根与 UX 缺件、旧包离线读取验证三个零误差。记录合成样本和真实 Edge、CLI、OpenCode 的不同证据。真实签认及正式导出由创作者完成。

## Contract index

| Contract | Status | Owning epic | Canonical path |
| --- | --- | --- | --- |
| 成果与输入 | 增量约定 | E06、E10 | [来源与引用](../EXPERIENCE.md#references)及 AD-6 |
| 身份、进度和回执 | 含 OQ-5 | E07、E08 | [恢复](../EXPERIENCE.md#resume)及 AD-7 至 9 |
| 证据与资格 | 含 OQ-7、8 | E09、E11 | [状态与资格](../acceptance-contract.md#状态与资格)及 AD-10 至 12 |
| 前端与服务 | 增量约定 | E10、E11 | [布局](../DESIGN.md#布局)与[交付](../EXPERIENCE.md#delivery) |

## Capability map

| 能力 | 负责位置 | 约束 |
| --- | --- | --- |
| CAP-6 / E06 | 项目成果库和来源解析 | AD-6、10 |
| CAP-7 / E07 | 服务、网关与任务恢复 | AD-7、8 |
| CAP-8 / E08 | 设计路由、叙事与访谈 | AD-6、8、9 |
| CAP-9 / E09 | 保存事件、检查与支柱 | AD-6、10、11 |
| CAP-10 / E10 | Studio、输入框、来源及授权资料 | AD-6 至 9、11 |
| CAP-11 / E11 | 组合校验、确认和交付读取 | AD-6、7、10 至 12 |

## Explicitly deferred decisions

E06 在首次迁移前确定历史索引和恢复格式。E07 在加入身份校验前确定本机本人绑定与跨入口证明传递。E09 在接入真实事件前确定现有回执的领取及恢复办法。E10 在对接服务前确定控件和响应的具体字段。E11 在对接独立读取方前确定清单兼容版本。均不得放宽上述资格。

## Open questions

[OQ-5 至 OQ-9](../acceptance-contract.md#可复查的默认选择)由相应 Epic 与创作者在表中约定的时点核实。OQ-5 已按 2026-12-14 的用户决定更新。首次真实语义预审仍须核实预算。规划文件不替代运行批准。
