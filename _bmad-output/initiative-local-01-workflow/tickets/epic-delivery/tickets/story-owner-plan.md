---
title: '登录者亲签所见版本'
type: feature
ticket: '3'
created: '2026-12-14'
status: done
baseline_revision: '2c1a98373bdb4792ac6b26f53664a611cd2931f0'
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

**Traces:** E11-REQ-14, E11-REQ-15, E11-REQ-16, E11-REQ-17, E11-REQ-18, INV-1, INV-2, INV-5, INV-8, INV-9, INV-13, INV-14, INV-15, INV-17, OKR-5, OKR-6

**Problem:** 当前确认只支持旧记录回放，尚不能把新预审、所见版本、本人身份和唯一快照串在一起。

**Approach:** 按 OQ-5 核验登录和本人明确同意，交付无需主操作权。三个入口走同一服务端原子确认与快照。重核 11.2 证据，展示差异、明确确认、唯一登记，只读快照可引用。

## Boundaries & Constraints

**Always:** INV-1, INV-2, INV-5, INV-8, INV-9, INV-13, INV-14, INV-15, INV-17。遵守[上层边界](../epic-delivery.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 只用隔离样本，不代签、不操作真实账号、项目或外部发布配置。拒绝客户端自报身份。拒绝测试旁路、绕开配对、丢失证明回退本机、CLI 非交互确认、自动签认和自动出包。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E11-REQ-14、E11-REQ-17 | 正向回读 | 任一登录者明确确认本会话所见组合，重复提交 | 仅一条真实回执，身份、成员摘要、决定和时间可核对。本机与受邀端及 CLI 执行同一条件。 | 核对前后状态和错误反馈 |
| E11-REQ-15、E11-REQ-16 | 反例与状态前后对照 | 登录失效、跨会话提交、旧页面或换选后确认 | 服务拒绝，无新增签认。不得以 Windows 用户名替代本人，材料变动显示差异并要求复审。 | 核对前后状态和错误反馈 |
| E11-REQ-16 | 入口与记录对照 | 用受控样本依次换来源、决定、证据或 UX 组后从旧页面确认。另测无关草稿、切回旧组合和普通继续。 | 影响资格的变动显示差异并要求显式复审。切回可复用有效核对，不复用旧凭据。未选草稿不改变所见。普通继续无签认能力。 | 核对前后状态和错误反馈 |
| E11-REQ-15、E11-REQ-17 | 边界结果核对 | 受邀者先登、观察者确认，另测受邀证明丢失、过期轮次和双提交。 | 任一不合格请求无新增 H1。通过者绑定登录标识、时间、所见修订、成员和摘要、依据、决定及快照 ID。重复只回原回执，核心阻断不能延期。 | 核对前后状态和错误反馈 |
| E11-REQ-18 | 各入口受控回执和冻结清单 | 用同一受控组合对照本机、受邀和 CLI 的提交结果，再打开只读快照并输入 @。 | 合格请求指向同一签认身份与成员摘要。重复提交只有一条决定，不合格者新增零条。快照外引用被拒，成员保持不变。 | 核对前后状态和错误反馈 |
| E11-REQ-14、E11-REQ-16、E11-REQ-18 | AC-14 服务资格与记录前后比对 | 在已登录且材料齐全的受控样本中，分别保持从未预审、预审中、预审失败和预审结果不明确。逐一从服务入口直接提交确认。 | 每种情形均按预审未通过拒绝，说明对应原因，H1、冻结快照和导出记录新增均为零。只校验按钮灰度不算通过。 | 核对前后状态和错误反馈 |
| E11-REQ-14、E11-REQ-15、E11-REQ-18 | AC-14、AC-21、ROUTE-01 受控验证。真实确认须由登录者手动执行 | 同一组合仅剩未采纳的支柱建议。主操作人通过预审。有效登录的观察者查看并手动签认，主操作人再查看。 | 建议本身不阻断签认。只登记一份有效决定，不转移操作权。主操作人可导出同一快照，保留原签认标识。 | 核对前后状态和错误反馈 |
| INV-1, INV-2, INV-5, INV-8, INV-9, INV-13, INV-14, INV-15, INV-17, OKR-5, OKR-6 | 范围与计量 | 错误项目、过期、重复和重连 | 身份、来源和操作一致，回读无额外派工 | 越界拒绝，原件不变 |

</frozen-after-approval>

## Code Map

- operation_access.py verified_owner/status、operation_rounds.py、gateway_binding.py Sharing 与受邀有效性、invitations.Registry.owner、shared.DesktopGateway。真实授权有独立服务端主体，LOCAL 只是工作区参与者。AD-7、7.1 Notes 和 OQ-5 限制。独立服务端本人验证接口，缺可信绑定默认拒绝，不读写任何真实绑定或凭据。仅隔离测试实例注入可信受控证明，含不依赖公网的本机路径。
- delivery_selection.current/require_current、delivery_receipts.summary/require_passed、delivery_match.evaluate 的绑定与原件。handoff_confirm 旧接口只回放。新格式单独冻结全部成员原始字节、决定、来源、引用、适用核验、预审依据、版本及校验，供 11.4 离线导出，不能依赖当前目录重读。
- execution.py、execution_runtime.py、service.py、execution_cli.py 和 handoff_cli 的交互确认、回执读取。Studio.tsx、Delivery.tsx、Preflight.tsx、workspace-request.js、web/project-list.js 和引导。artifact_mentions.query/eligible、mention_bindings.bind/_read 与 web/conversation-dispatch.js、conversation_state.py 应支持只读快照的原件和限定版本。
- 复用 test_delivery_preflight.py、test_operator_access.py、test_delivery_match.py、delivery_preflight_edge.py，交叉验证 HTTP、受邀与 CLI，真实角色仅合成。

## Tasks & Acceptance

**Execution:**
- [x] 实现服务端固定所有者、独立本人证明、入口来源、操作轮次与当前权的统一检查，明确失败状态和可核验身份标识。遵守 AD-7 和 OQ-5，受控验证包括纯本机无需开公网。保留 E07 观察与失效约束。列出尚缺的真实映射及安全接入边界。
- [x] workbench/delivery_owner.py 等实现所见组合及差异、服务端重验有效预审、提交前核权、冻结完整版本和幂等决定。直接提交覆盖各预审状态、切回复核、变更、无关草稿、并发与提交后中断。实际写入仅隔离合成测试。旧快照和只读历史保留。
- [x] 正式摘要与 CLI 接通明确确认、状态、差异、回执、历史和主会话下一步。观察者与未核实者不可用。签认后指向导出，不自动执行。只读快照 @ 独立于当前项目修订，服务端重验只准快照内，聊天绝不改成员。
- [x] workbench/tests/test_delivery_owner.py、delivery-owner.test.cjs、delivery_owner_edge.py 等按全部矩阵验证。隔离配对 Edge、HTTP、SQLite、CLI 真实执行路径及受控邀请、证明、提供方。核对错误入口零决定、原任务/回读与唯一决定、相同成员和来源摘要、跨轮次、实际原件和无额外派工。明确记录未验真实身份及 H1。

**Acceptance Criteria:**

- **E11-REQ-14 — 亲签.** WHEN any signed-in participant explicitly confirms the eligible combination viewed in that session, the service shall freeze that exact combination.
- **E11-REQ-15 — 身份.** IF the session or its binding to the reviewed combination is invalid, THEN the service shall reject confirmation without recording H1.
- **E11-REQ-16 — 失效.** IF eligibility or selected evidence changes, THEN the service shall require a new review before confirmation.
- **E11-REQ-17 — 幂等.** WHEN an authorized confirmation repeats, the service shall return the existing receipt for that decision.
- **E11-REQ-18 (OKR-6) — 签认计量.** WHEN confirming through each entrance, the verifier shall compare signer, member digests and decision counts.

另逐行核查[原票反例与计量](story-owner.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- 59f8478 独立身份与操作权，05b8e7c 同事务决定与冻结，3997a34 快照引用，22751ee CLI 及跨入口，03562a2 Studio 与配对 Edge，12808c6 资格刷新。矩阵按 OwnerTests、IdentityTests、EntranceTests、恢复与引用、交付选材和界面逐项核对。55 项服务、9 项网页及配对 Edge 通过。CLI 正向使用受控终端输入，真实子进程核实查询和非交互拒绝。本机配对、受控邀请和 CLI 比对同一合成回执，非合格入口不产生决定。独立验证器未配置时 H1 禁用。真实身份映射、邀请身份和真人签认均未执行。[11.3-accept-service-12808c6.json](../../../../../logs/local01/workflow-build/checks/11.3-accept-service-12808c6.json)、[11.3-accept-web-12808c6.json](../../../../../logs/local01/workflow-build/checks/11.3-accept-web-12808c6.json)、[11.3-owner-edge-4696bbff05744e878d63a13800a5d7ef.json](../../../../../logs/local01/workflow-build/checks/11.3-owner-edge-4696bbff05744e878d63a13800a5d7ef.json)

- d26fe3d 独立终端凭据查找隔离，520a4aa 核实目录标记及坏快照隔离，3d8f1ca 真实延期服务明确拒绝核心项，复审后冻结责任与核验步骤。62eeb9e 显示具体变化和不可比较的内容。四项修订关闭。11.4 接续原会话手动导出联验。
- 同一版本复核 59 项服务、9 项网页、隔离配对 Edge 均通过。独立真实所有者绑定仍关闭。受控单条决定，不代表实际签认。无新增模型调用或导出。[11.3-reviewed-service-62eeb9e.json](../../../../../logs/local01/workflow-build/checks/11.3-reviewed-service-62eeb9e.json)、[11.3-reviewed-web-62eeb9e.json](../../../../../logs/local01/workflow-build/checks/11.3-reviewed-web-62eeb9e.json)、[11.3-owner-edge-49321e3d166e4309b6c346d346c1db89.json](../../../../../logs/local01/workflow-build/checks/11.3-owner-edge-49321e3d166e4309b6c346d346c1db89.json)

## Plan Change Log

## Review Triage Log

12808c6，Quick 共 5 项。核实身份入参、目录投影、对照基线、现有延期服务及进度处理。高 2、中 3。四项 patch，导出实测按原依赖在 11.4 回验。

1. high / patch。同轮终端不能共享一个 CLI 会话标识。验证器关闭时未授予任何权限。
2. medium / patch。项目成果目录仅读历史旧格式，未投影新冻结版本。
3. high / patch。阻断时丢失的比较数据不能当成变动，具体延期事项与所见差异须可辨认。
4. medium / 下游合同。当前仅指向可用快照，手动实际下载归 11.4，须在原主会话闭环后方能验收 E11。
5. medium / patch。补真正的延期动作、核心拒绝与冻结后回读。

## Design Notes

按 story-owner.md 全部要求、反例和中断说明。身份与预审均须服务端验证，客户端不得构造或覆盖本人证据。首次真实身份映射与 H1 人工关口不得记作通过。各小节通过对应验证后单独本地提交。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_delivery_owner workbench.tests.test_operator_access workbench.tests.test_delivery_preflight workbench.tests.test_artifact_mentions` 权限、预审和引用边界。
- `node --test --test-concurrency=1 workbench/tests/delivery-owner.test.cjs workbench/tests/delivery-preflight.test.cjs workbench/tests/conversation-progress.test.cjs` 正式界面。
- `python -m workbench.tests.delivery_owner_edge` 受控证明与配对 Edge。
