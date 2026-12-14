---
title: '低消耗预审并定位冲突'
type: feature
ticket: '2'
created: '2026-12-14'
status: done
baseline_revision: 'cd524abdf4bbbd1fdf2fda271121b57a3b54314e'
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

**Traces:** E11-REQ-08, E11-REQ-09, E11-REQ-10, E11-REQ-11, E11-REQ-12, E11-REQ-13, INV-1, INV-3, INV-5, INV-8, INV-15, INV-16, INV-17, INV-18, OKR-5, OKR-6

**Problem:** 选材资格不能替代正式手动预审。缺少覆盖可核对的矛盾、预算和复用、访谈返回及有效凭据。

**Approach:** 沿用 11.1 组合与当前代次。先可跳过访谈，用户明确预审后本地先检，无误才允许获准范围内一次合并语义核对。增量复用有效片段，原会话、摘要与服务共同消费有双侧出处的结果。

## Boundaries & Constraints

**Always:** INV-1, INV-3, INV-5, INV-8, INV-15, INV-16, INV-17, INV-18。遵守[上层边界](../epic-delivery.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 未核实预算不得真实调用，工程验收仅隔离合成材料、受控预算、登录与适配器，不实际发模型请求、不代创作者确认。禁止新增 GDS 权限、外部路由、自动重试、自动签认或导出。风格与支柱偏好不能阻断。历史记录不赋新资格。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E11-REQ-10、E11-REQ-11、E11-REQ-12 | 正向回读 | 两份材料分别声明单人离线和强制双人在线，修订后重复预审 | 先本地检查，再核对必要片段并列出双侧出处。相同组合不重复计费。 | 核对前后状态和错误反馈 |
| E11-REQ-09、E11-REQ-13 | 反例与状态前后对照 | 本地缺项、模型不可用、预算不足或仅风格偏好 | 本地失败无模型请求。服务异常不计通过，风格仅提醒。预审通过不自动签认。 | 核对前后状态和错误反馈 |
| E11-REQ-08、E11-REQ-09、E11-REQ-10 | 入口与记录对照 | 在手动启动前跳过或接受一次访谈。先制造类型、摘要、引用 ID、配组、规则与结构参数错误，再用本地通过的合成组合。 | 本地失败时调用为零。只在获准预算内核对简报与 GDD、叙事与机制、交互与规则及跨文件矛盾。报告列两端文件、版本、位置、理由和处理方式。 | 核对前后状态和错误反馈 |
| E11-REQ-11、E11-REQ-13 | 边界结果核对 | 重复并发审查同一组合、部分修订、偏好分歧、缺额、超时、模型服务失败和不确定结论。 | 同一有效输入不重复消耗，仅复核受影响关联。矛盾须解决或有据排除，风格不阻断。失败未完成，可按缺口访谈，无自动重试或签认。 | 核对前后状态和错误反馈 |
| E11-REQ-11、E11-REQ-12 | 受控调用计数和证据回读 | 重放同一组合，再变动其中一个关联项。 | 未变时新增语义调用为零。变化后明确重审受影响项，报告给出冲突两端原文位置和处置依据。 | 核对前后状态和错误反馈 |
| E11-REQ-08、E11-REQ-10、E11-REQ-13 | ROUTE-01 原会话及签认记录 | 沿原主会话先遇到矛盾，再完成有据排除并手动复审。 | 先定位原文并可选访谈。通过后指出摘要 H1 所需身份与条件。对话、继续指令及预审结果均不能代为签认。 | 核对前后状态和错误反馈 |
| INV-1, INV-3, INV-5, INV-8, INV-15, INV-16, INV-17, INV-18, OKR-5, OKR-6 | 范围与计量 | 错误项目、过期、重复和重连 | 身份、来源和操作一致，回读无额外派工 | 越界拒绝，原件不变 |

</frozen-after-approval>

## Code Map

- workbench/delivery_selection.py current/require_current、delivery_match.py evaluate 的 gaps、binding、combination_id、代次和材料钉住。artifact_revisions.history 取选中原文，绝不把 view.files 所有候选当成员。复用 handoff_evidence、rule_checks 等本地校验，不依赖旧 review 放行。
- workbench/execution_runtime.py、NativeTask.before_send、execution_runs.dispatch_boundary 和 OpenCode 既有受控模式，复用授权、回执和中断核对。save_evidence.digest 与已有证据、interview_rounds 结构化输入结果校验。语义核对独立于支柱评审，同组合去重与同一次操作仅一次合并调用须在服务保证。
- guided_grill.py _offers、_change、interview_rounds、web/project-chat-grill.js 的真实访谈。execution.py、service.py、操作权、workbench-ui/src/live/Delivery.tsx、Observer.tsx、workspace-request.js、web/project-list.js 及 project-chat-guide.js 为正式入口。复用 DeliveryFixture.ready、delivery_match_edge、guided_grill_edge。

## Tasks & Acceptance

**Execution:**
- [x] workbench/delivery_preflight.py 等实现当前组合本地检查与完整差异，失败逐处列文件、版本、位置和补齐办法。选材、恢复、旧状态、草稿保存不自动审核。
- [x] 在项目服务接入受限真实执行路径。显式手动审核和已确认可用预算才允许一次合并核对必要片段。核对简报/GDD、叙事/机制、交互/规则与跨文件自然语言。校验每对覆盖、双侧原文定位和决定依据。不能覆盖或不确定时待核实，允许有证据排除具体矛盾，失败不能当通过。
- [x] 真实持久证据与输入、规则和关联绑定，缓存有效片段及整组结果。并发、恢复、超时、迟到回执无额外请求，修订后仅复核受影响项。发送和写结果前核权重验，凭据与代次分离于可复用证据，供 11.3 服务端复核。
- [x] 正式摘要手动入口、原会话下一步和只读进度接通，提供可跳过的真正 local01-grill 预审前邀请及失败按缺口追问，访谈返回原位，答案不自动改稿。显示通过、未完成与失败、出处及处理办法，通过后指向 H1 条件，不开放代理确认。保留 11.1 旧检查的有效断言，更新后续阶段实际启用的断言。
- [x] workbench/tests/test_delivery_preflight.py、delivery-preflight.test.cjs 和 delivery_preflight_edge.py 等覆盖矩阵全部行。隔离配对真实 Edge 联合 HTTP 和 SQLite，受控提供方与身份。记录组合/片段/调用和签认计数，区分真实 UI 与受控响应。

**Acceptance Criteria:**

- **E11-REQ-08 — 访谈.** WHEN the operator requests preflight, the router shall offer a skippable interview before review.
- **E11-REQ-09 — 本地优先.** IF local validation fails, THEN the service shall report each affected location without invoking a model.
- **E11-REQ-10 — 语义.** WHEN local checks pass during explicit preflight, the reviewer shall compare necessary excerpts within the confirmed budget.
- **E11-REQ-11 — 缓存.** WHEN identical valid evidence exists, the service shall reuse it without another model request.
- **E11-REQ-12 — 矛盾定位.** IF a contradiction is supported, THEN the reviewer shall identify both passages and the disputed decision.
- **E11-REQ-13 — 未完成.** IF budget, service availability or evidence is insufficient, THEN the reviewer shall withhold clearance and show the reason.

另逐行核查[原票反例与计量](story-preflight.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- ec05a04 本地检查，fc50547 合并语义预审与持久证据，ee5eafb 定向访谈，799d616 摘要和引导，d5462e4 配对 Edge，8d9119e 修订与缺件，4cee1b8 大输入恢复。矩阵由 LocalTests、ServiceTests、原主会话和 Edge 联合覆盖，含预算、并发、位置、矛盾、排除、复审、修订、过期和不确定。37 项服务、10 项网页与隔离配对 Edge 通过，模型和身份受控。一次合并覆盖 3 对、另一次访谈，复审复用全部 3 对。真实模型与签认零次。重载中断写回，数据库和页面回读一致。[11.2-accept-service-4cee1b8.json](../../../../../logs/local01/workflow-build/checks/11.2-accept-service-4cee1b8.json)、[11.2-accept-web-4cee1b8.json](../../../../../logs/local01/workflow-build/checks/11.2-accept-web-4cee1b8.json)、[11.2-preflight-edge-58d6219ccdfa4df49f1fa2fc37471e04.json](../../../../../logs/local01/workflow-build/checks/11.2-preflight-edge-58d6219ccdfa4df49f1fa2fc37471e04.json)

- 复验 254a1bc 本地失败显示、2adcd9a 原操作回读、cbf9c28 保留已证实冲突、95db411 轮次核权、859638a 访谈重试/核对、ccc4e5e 片段筛选去重、b1ef5a2 长行引用、ddff478 附件版本、83ca8c8 叙事与 UX 双侧来源含排除纯标题。九项关闭，无工程延期。
- 同一提交服务 38 项及额外 8 项、网页 10 项、隔离配对 Edge 通过。重载中断写回不影响最终回读。中英文必要片段规则可能漏掉专有术语，缺覆盖不能放行。模型和身份受控，真实请求、H1 均为零，实际预算由创作者首次使用前核实。[11.2-reviewed-service-83ca8c8.json](../../../../../logs/local01/workflow-build/checks/11.2-reviewed-service-83ca8c8.json)、[11.2-reviewed-web-83ca8c8.json](../../../../../logs/local01/workflow-build/checks/11.2-reviewed-web-83ca8c8.json)、[11.2-preflight-edge-c4d7fbc97c40478ab50502c906ffde46.json](../../../../../logs/local01/workflow-build/checks/11.2-preflight-edge-c4d7fbc97c40478ab50502c906ffde46.json)、[11.2-boundaries-service-83ca8c8.json](../../../../../logs/local01/workflow-build/checks/11.2-boundaries-service-83ca8c8.json)

## Plan Change Log

## Review Triage Log

4cee1b8，Quick 共 9 项。复核缓存、执行写入、页面、原件和样本。高 4、中 5，均为 patch，保留受控预算。

1. high。选材已合格、本地未通过时缺 findings，页面仍会遍历。
2. high。跨代次的未知回执无原操作核对入口，新旧任务都无法继续。
3. high。混有不确定项的关联不能丢掉已证实的矛盾。
4. high。迟到访谈必须核对任务所属操作轮次与写权限。
5. medium。预审访谈挂起须区分原操作重试和待核对。
6. medium。必要片段须去重并排除无关内容，缺覆盖则不通过。
7. medium。长行与 600 字排除引用规则相冲突。
8. medium。附件证据必须指向真实来源版本，不能一律标根。
9. medium。补启用叙事和 UX 正式派工的交叉验证。

## Design Notes

OQ-7 工程决定按 story-preflight.md Notes。首次真实调用前仍由创作者在产品中核实可用预算。提供可用的真实入口和预算拒绝，不臆定额度。不得使用任何真实身份或预算完成验证。各可验收小节含对应测试单独提交。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_delivery_preflight workbench.tests.test_delivery_match workbench.tests.test_guided_grill` 核对预审、选材和访谈。
- `node --test --test-concurrency=1 workbench/tests/delivery-preflight.test.cjs workbench/tests/delivery-match.test.cjs workbench/tests/conversation-progress.test.cjs` 入口与引导。
- `python -m workbench.tests.delivery_preflight_edge` 合成材料配对 Edge。
