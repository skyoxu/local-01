---
title: '引用和下载指定产物版本'
type: feature
ticket: '2'
created: '2026-12-14'
status: done
baseline_revision: 'fcd7eca547259a5bfafa0687089229c0b366dfab'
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

## Intent

**Traces:** E10-REQ-10, E10-REQ-11, E10-REQ-12, E10-REQ-13, INV-1, INV-4, INV-6, INV-11, INV-13, INV-15, OKR-4, OKR-5

**Problem:** 目录已有版本，但引用仅保存不能用于发送，摘要未提供指定版本的独立下载。

**Approach:** 沿用已验证目录、槽位和项目操作权。服务按真实任务确认候选，发送前核对引用与实际使用内容，下载逐件核对字节。

## Boundaries & Constraints

**Always:** INV-1, INV-4, INV-6, INV-11, INV-13, INV-15。遵守[上层边界](../epic-studio.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 不允许只靠客户端声明阶段或路径，不向公开查询带项目私有材料。引用不自动认领、改稿、关联或签认。观察者只预览，不取得单件下载权限。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E10-REQ-10、E10-REQ-12 | 正向回读 | 主子会话分别选同名不同版本并下载研究与简报 | 可键盘选择，下载内容与所选版本一致。研究引用可读，单件无须 H1。 | 核对前后状态和错误反馈 |
| E10-REQ-11 | 反例与状态前后对照 | 发送前引用失效、越项目或不合当前阶段 | 拒绝提交并保留草稿。引用不改变交付选择，未生成不提供空下载。 | 核对前后状态和错误反馈 |
| E10-REQ-10、E10-REQ-11 | 入口与记录对照 | 按交互合同逐行检查七种用途的 @ 列表。键盘选择、取消、移除，关闭再回读。测试公开研究和错误阶段。 | 只给许可候选。显示类型、文件名、版本和来源。研究不外传私有内容。发送前复核版本及摘要，引用不授权改稿也不改变交付成员。 | 核对前后状态和错误反馈 |
| E10-REQ-11、E10-REQ-12 | 边界结果核对 | 分别取得研究引用、简报、GDD 与配套、叙事和 UX 单件，再选未生成版本、改动原件或换项目。 | 授权操作人下载内容与所选版本一致。未签原件不显示签认标识。未生成有解释。错版、损坏及跨项目均拒绝且无空文件。 | 核对前后状态和错误反馈 |
| E10-REQ-13 | 逐件计算摘要 | 下载同名的两版研究和简报，比较下载字节与各自目录记录。 | 每次下载摘要等于选中版本。文件名相同也不混版，单件下载不产生 H1 或正式包。 | 核对前后状态和错误反馈 |
| E10-REQ-10、E10-REQ-11 | 实际受控请求内容和页面草稿 | 在主、子输入框分别激活允许的 Skill 并发送各自选中的不同版本，再让其中一个引用失效后换选。 | 任务只使用该输入框所选版本的实质正文。失效拒绝且可换选，观察者仅预览。 | 核对前后状态和错误反馈 |
| INV-1, INV-4, INV-6, INV-11, INV-13, INV-15, OKR-4, OKR-5 | 范围与计量 | 错误项目、过期、重复和重连 | 身份、来源和操作一致，回读无额外派工 | 越界拒绝，原件不变 |

</frozen-after-approval>

## Code Map

- workbench/artifact_revisions.py history、artifact_catalog.py exact、artifact_lineage.py _selection 和 workbench-ui/src/live/ArtifactCatalog.tsx、artifacts.ts。下载独立注册操作人路由，不能通过 observations.py 的公开集合暴露。
- workbench/web/conversation-state.js 的 pins、entry.versions 和 project-chat-resume.js 移除，conversation_state.py 对授权引用、槽位和换选回执作检查。旧 skill_reference 是主会话显式回读子会话的另一能力。
- workbench/project_chat.py、chat_inputs.py _payload/require、project_child_chat.py prompt、project_chat_context.py save、native_task.py、brief_sources.py。正式子答题另查 gds_execution_state.py 和 guided_grill.py。

## Tasks & Acceptance

**Execution:**
- [x] 单件下载。复用 `workbench/artifact_catalog.py` 和 `workbench-ui/src/live/ArtifactCatalog.tsx`，按真实操作人、可见项目、文件名、版本、摘要校验内容及切换竞态。观察者只读，单件与交付分开。
- [x] 引用范围。服务结合任务、版本树、用途和原合同表逐一过滤七类。目录内容失效须拒绝。预审、签认、导出暂用只读树和快照样本，留 11.1、11.3 实接。
- [x] 真实发送。`workbench/project_chat.py` 与主、子讨论、设计委派和正式流程答题入口分别验证绑定。受控执行器实际收到对应正文，项目与任务隔离，提问与主对话互不串稿。按原协议校验重放和消费，仅正确成功回执清除原引用。
- [x] 两侧输入框键入 @ 可搜索、键盘选取、取消、移除、换选，显示类型、文件名、版本、来源。与 Skill 和草稿同步，可刷新与切换。正式入口构建。
- [x] `workbench/tests/test_artifact_mentions.py` 与 `workbench/tests/artifact_mentions_edge.py` 等覆盖原票矩阵，真实隔离 Edge 下载落到隔离测试目录后按字节计算摘要，核实不同版本实质正文、未授权零派工与失效恢复。

**Acceptance Criteria:**

- **E10-REQ-10 — 引用.** WHEN typing @ in either composer, the workbench shall offer searchable versions permitted for the current stage.
- **E10-REQ-11 — 发送前校验.** IF a reference fails scope or content validation, THEN the service shall reject submission while preserving the draft.
- **E10-REQ-12 — 单件.** WHEN an operator requests a published artifact, the service shall return that exact version independently of H1.
- **E10-REQ-13 (OKR-5) — 下载计量.** WHEN a single download completes, the verifier shall compare its digest with the selected version.

另逐行核查[原票反例与计量](story-mention.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- 9dcf2df 单件，9a3435d 用途，4adeec5 实际绑定，42167be 两侧菜单，7714b18 配对入口，e8e10ad 失败重试。独立复验 41 项服务、61 项网页与真实配对 Edge。七类范围含交付只读样本，服务核验设计与配套，Edge 两对同名下载逐件核对内容，以及主对话、设计委派和正式子答题的实际请求。模型与材料受控，未签认。[10.2-accept-service-e8e10ad.json](../../../../../logs/local01/workflow-build/checks/10.2-accept-service-e8e10ad.json)、[10.2-accept-web-e8e10ad.json](../../../../../logs/local01/workflow-build/checks/10.2-accept-web-e8e10ad.json)、[10.2-mentions-14d44438f9a04022a1d3f7f2c66aff51.json](../../../../../logs/local01/workflow-build/checks/10.2-mentions-14d44438f9a04022a1d3f7f2c66aff51.json)

复核 9401670。bc9ccc0 选稿与决定，11a9063 研究同事务，ebdae7e 避免混入另一份报告，892cb33 替换时核对原引用，e784e18 本地暂存元数据，a550252 访谈后续问题只带对应依赖。原复验在 [快速导航](../../../../../logs/local01/workflow-build/checks/10.2-reviewed-artifact_mentions-a550252.log) 超时。9401670 复现并修正刷新列表时会话点击丢失。

最终 78 项服务与 87 项网页检查通过。真实配对 Edge 四件下载摘要一致，返回指定项目、会话后引用和正文无误。执行器受控，E11 承接交付成员。[10.2-final-service-9401670.json](../../../../../logs/local01/workflow-build/checks/10.2-final-service-9401670.json)、[10.2-final-web-9401670.json](../../../../../logs/local01/workflow-build/checks/10.2-final-web-9401670.json)、[10.2-mentions-ee4577154db040c28fbeb63d045bb313.json](../../../../../logs/local01/workflow-build/checks/10.2-mentions-ee4577154db040c28fbeb63d045bb313.json)

## Plan Change Log

## Review Triage Log

e8e10ad，Quick 6 项。高 4 项、中 2 项。按 ART-05、AC-07 与既有事务及恢复协议修正，保留已验证的精确版本下载。

1. high / patch。GDD 用途忽略已选目标和本组决定。必须限于明确选稿和相容输入，引用本身不修改文件。
2. high / patch。定向访谈仅保存引用元数据，下一次实际追问未读正文。还要提供可核实的相关核验发现。
3. high / patch。显式选择报告仍可叠加文字自动匹配的另一子任务。避免把不同版本合并。
4. high / patch。原生会话缺失后 GDS 恢复仅复制检查点。原答题上下文必须保留并再验证。
5. medium / patch。刷新恢复未同步草稿时缺引用元数据，后续写回亦未补齐，影响继续发送。
6. medium / patch。无文件名研究会在引用拒绝前改变研究决定。沿用同事务校验，保证拒绝无副作用。

## Design Notes

保留原受控适配器与分支。新增服务或前端测试按所在目录规范。产物正文只作数据，禁止作为执行指令。每个独立小节验证后单独本地提交，步骤多时向上级报告。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_artifact_mentions workbench.tests.test_conversation_state workbench.tests.test_conversation_answers workbench.tests.test_chat_inputs` 引用、范围和草稿。
- `node --test --test-concurrency=1 workbench/tests/conversation-send.test.cjs workbench/tests/conversation-state.test.cjs workbench/tests/project-chat-browser.test.cjs` 两侧聊天。
- `python -m workbench.tests.artifact_mentions_edge` 主子引用和指定版本下载。
