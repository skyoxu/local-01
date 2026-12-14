---
title: '独立重读历史签认交付'
type: feature
ticket: '4'
created: '2026-12-14'
status: done
baseline_revision: '71ad52ca8a3f887a45a5c05805b52536c7c85edd'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

> 2026-12-14 · [OQ-5 决定](../../../acceptance-contract.md)适用于所有登录者。早期任务和复核记录中的独立所有者验证只反映当时版本，最新证据见[工程回读](../../../review-stories.md)。

## Intent

**Traces:** E11-REQ-19, E11-REQ-20, E11-REQ-21, E11-REQ-22, E11-REQ-23, INV-1, INV-2, INV-8, INV-9, INV-13, INV-15, INV-17, OKR-5, OKR-6

**Problem:** 11.3 已有新格式只读快照，缺新版准确导出、离线验包、导出记录及主会话与摘要的真实下载闭环。

**Approach:** 明确选择已签快照，有效登录、轮次、项目和快照由服务核实，允许跨签认者导出。从原冻结记录生成稳定可携带的清单和成员。旧格式保留，独立读者按格式分别验证。

## Boundaries & Constraints

**Always:** INV-1, INV-2, INV-8, INV-9, INV-13, INV-15, INV-17。遵守[上层边界](../epic-delivery.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 禁止代创作者实际出包或签认、改变真实身份、正式资料、服务与发布配置。仅隔离合成样本。不得从当前修订或其他目录补位，不联网、不向其他仓库写入、不泄露凭据、会话私有细节或本机绝对路径。观察者、身份不明、未签、不完整、跨项目、错误引用不得出包。不因重连、浏览、聊天、普通继续或签认自动导出。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E11-REQ-19 | 正向回读 | 在已签 v3 上起草 v4，指定 v3 多次导出 | 内容、来源、规则、决定和快照身份与 v3 一致。旧版格式可读。 | 核对前后状态和错误反馈 |
| E11-REQ-20、E11-REQ-21 | 反例与状态前后对照 | 请求未签 v4 或在副本中构造缺件、错版和摘要不符 | 拒绝未签导出。读取方定位错误，不回退到最新草稿或联网补件。 | 核对前后状态和错误反馈 |
| E11-REQ-19、E11-REQ-22 | 入口与记录对照 | 在独立环境读取旧格式包及已签 v3。另起 v4 后显式重导原版，比较成员、引用、摘要和签认决定。 | 原设计、实际引用的资料、机制与规则、适用证据、延期和决定齐全。相对引用可定位，清单不含凭据。无需工作台库、执行器或在线模型。 | 核对前后状态和错误反馈 |
| E11-REQ-20、E11-REQ-21 | 边界结果核对 | 只在隔离样本模拟缺件、错版、摘要错误、未知格式或发布未完成。另试未签 v4。 | 说明具体成员与原因。未完成不当完整包，未签无正式导出，不用新稿或在线内容替补。 | 核对前后状态和错误反馈 |
| E11-REQ-23 | 原签认清单和两次输出对照 | 重导指定的已签 v3，同时准备未签 v4。 | 比较成员内容、来源与决定均对应签认的 v3。不能从新草稿补旧包，独立读者不查询工作台。 | 核对前后状态和错误反馈 |
| E11-REQ-19、E11-REQ-21 | ROUTE-01 连续路径、快照 ID 和导出次数 | 沿 8.1 原主会话从摘要打开已签回执，先问如何交付，再由有权者明确选择导出。 | 同一主会话解释可导出版本及入口。询问、浏览与普通继续均不出包。明确操作才导出所选快照并回显结果，全程不改材料。 | 核对前后状态和错误反馈 |
| INV-1, INV-2, INV-8, INV-9, INV-13, INV-15, INV-17, OKR-5, OKR-6 | 范围与计量 | 错误项目、过期、重复和重连 | 身份、来源和操作一致，回读无额外派工 | 越界拒绝，原件不变 |

</frozen-after-approval>

## Code Map

- workbench/delivery_frozen.py read(db,scope,snapshot_id) → local01.delivery/1、raw_by_version，delivery_owner、owner_identity、operation_access.owner_commit、delivery_selection。只验真实冻结原件、历史来源和回执。不要通过当前稿重建或复用旧格式准备接口。检查 report.combination.direction.ux 中原生会话等内部字段，正式包只带可移植证据，不改历史回执。
- handoff_export.request、handoff_package、service.Download、handoff_export_cli._publish、handoff_reader._manifest/_relative_links。旧 snapshot_id 和新 ID 格式不同。保留 inspect-handoff 对旧包的独立读取，明确分流新版，支持搬到另一离线目录。CLI 交互沿用命令身份和现有发布安全边界。
- Studio DeliveryOwner、Delivery、web/project-list.js、conversation-dispatch.js、project-chat-guide.js、workspace-request.js 与 handoff-export.js 校验下载。快照面板及主会话均需更新。OwnerFixture、delivery_owner_edge、test_handoff_reader、test_handoff_export 可复用。

## Tasks & Acceptance

**Execution:**
- [x] 实现新版冻结包构建与独立读取。成员身份、原始字节、来源、摘要、相对引用（含中文附件）、完整决定/延期、机制与规则及核验依据必须可交叉核对。稳定内容清单最后发布。测试缺失、错版、未知格式、未完成及原始文件不被修改，旧格式继续读取。
- [x] workbench/delivery_export.py 等接通授权服务、CLI 明确选择历史版本和导出回执。服务端复核持有操作权的本人、签认、项目和所选快照，逐项诊断。项目和 GDD 持久记录导出，操作幂等，失败无成功记录，ZIP 稳定内容独立于每次操作。保留原入口兼容，不扩大权限。
- [x] 正式 Studio 摘要明确选择和下载、进度、历史及原会话如何交付的只读引导。补 11.3 Quick 第 4 项，H1 回读后可以明确手动导出，点开历史快照不误禁。核对所选版本、代次与下载内容，反馈区分包生成与实际保存。
- [x] workbench/tests/test_delivery_export.py、delivery-export.test.cjs、delivery_export_edge.py 等完整覆盖矩阵。真实配对 Edge 下载、独立 CLI 读包与受控账号。另起新草稿前后明确重导，逐一比较原件、引用、摘要、决定和来源。记录原会话、自动调用数、导出记录数和离线读取，真实签认及正式导出始终标未验。

**Acceptance Criteria:**

- **E11-REQ-19 — 历史导出.** WHEN the creator requests a signed version, the exporter shall package its original frozen materials and decision.
- **E11-REQ-20 — 验证错误.** IF a member digest or reference differs, THEN the reader shall identify the invalid member without external retrieval.
- **E11-REQ-21 — 拒绝替换.** IF the requested snapshot is unsigned or incomplete, THEN the service shall reject export without substituting current files.
- **E11-REQ-22 — 独立验证.** WHEN opening a package offline, the reader shall validate member identities, digests and relative references without workspace state.
- **E11-REQ-23 (OKR-5) — 历史计量.** WHEN a later draft exists, the verifier shall compare repeated historical exports against their original signed manifest.

另逐行核查[原票反例与计量](story-export.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- 25dc28a 独立包和离线验证，15c0ccd 服务与 CLI 回执，0a7a126 摘要入口与进度，5203225 配对 Edge。自动审批拒绝对 delivery_package.py 放宽项目和来源校验的补丁及串联测试，未执行。改为按固定来源摘要、项目及任务号、GDS 引用和修订关系严格验证后通过，不再有该阻塞。
- 25 项服务、10 项网页通过。隔离 Edge 首轮独立复验有[刷新后引导为空](../../../../../logs/local01/workflow-build/checks/11.4-accept-delivery_export-5203225.log)，1ddfd72 仅修改前端和测试，新增反例先复现，再按实际项目、会话与选择刷新。11 项网页、配对 Edge 连续两次及独立复验均通过。矩阵对应 PackageTests、ExportTests、独立 CLI 和实际工作台。11.3 跨票回验询问不自动导出，显式两次下载前后核对，合成决定及适配器，无真实签认或正式出包。[11.4-accept-service-5203225.json](../../../../../logs/local01/workflow-build/checks/11.4-accept-service-5203225.json)、[11.4-guided-web-1ddfd72.json](../../../../../logs/local01/workflow-build/checks/11.4-guided-web-1ddfd72.json)、[11.4-export-edge-5e506330155d42e0b0581f89fbce9515.json](../../../../../logs/local01/workflow-build/checks/11.4-export-edge-5e506330155d42e0b0581f89fbce9515.json)

- 0dd07b6 路径冲突使用稳定位置，b1e8105 对照所选 UX 两份原件与证据，29dba85 复核 UX 和叙事的根与关系，99d1485 核对核心角色和描述，e4c64fb 明确拒绝与未知分开显示。操作提示只保留在当前页同项目上下文。完整性摘要不提供第三方数字签名。五项关闭。
- 同版 29 项服务、13 项网页、隔离配对 Edge 和两次离线 CLI 回读通过。未签新修订建立前后按原决定明确导出，压缩包散列相同。真实本人签认、正式导出及正式配置均未操作。[11.4-reviewed-service-e4c64fb.json](../../../../../logs/local01/workflow-build/checks/11.4-reviewed-service-e4c64fb.json)、[11.4-reviewed-web-e4c64fb.json](../../../../../logs/local01/workflow-build/checks/11.4-reviewed-web-e4c64fb.json)、[11.4-export-edge-3742b4b0ddbb4f6898090bb4e714f760.json](../../../../../logs/local01/workflow-build/checks/11.4-export-edge-3742b4b0ddbb4f6898090bb4e714f760.json)

## Plan Change Log

## Review Triage Log

1ddfd72，Quick 共 5 项，逐项查阅 reader、原件、来源与客户端错误处理。高 2、中 3，按原契约修复。

1. medium / patch。文件与同名目录冲突时使用稳定独立位置，并验证引用仍可解。
2. high / patch。UX 证据须与成员及原件逐个对照。可移植摘要须受原决定约束，不得省略绑定或引入私有字段。
3. high / patch。UX 和叙事的来源关系及根版本必须验证。
4. medium / patch。核心记录描述的角色、编码和字段集按格式核对，缺失指出路径。
5. medium / patch。区分已拒绝、未知和实际下载，保留当前项目操作号与修复说明。

## Design Notes

见 story-export.md 和 AD-12。所有样本仅用临时工作区及受控证明，禁止读取任何真实签认档案。保留既有独立读者，不依赖工作台数据库、在线或执行器。每个独立小节验后立即本地提交。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_delivery_export workbench.tests.test_delivery_owner workbench.tests.test_handoff_export workbench.tests.test_handoff_reader` 新旧包和所有者回归。
- `node --test --test-concurrency=1 workbench/tests/delivery-export.test.cjs workbench/tests/delivery-owner.test.cjs workbench/tests/conversation-progress.test.cjs` 导出与引导。
- `python -m workbench.tests.delivery_export_edge` 实际配对 Edge、合成决定及独立读者。
