---
title: '在授权任务内自动取得公开资料'
type: feature
ticket: '3'
created: '2026-12-14'
status: done
baseline_revision: '5c4beea4d4c63bc292eced5914eab13c594c85d4'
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

**Traces:** E10-REQ-14, E10-REQ-15, E10-REQ-16, E10-REQ-17, E10-REQ-18, E10-REQ-19, INV-1, INV-4, INV-6, INV-10, INV-13, INV-18, OKR-4, OKR-6

**Problem:** 已撤入口仍可通过旧命令或旧路由访问。授权设计任务缺自主委派和可核对的来源与留档反馈。

**Approach:** 使用现有执行器的受限委派和真实任务回执。服务独立确认确切的项目、用途、原授权、轮次与任务，调用已有受限资料能力。只读和保存分开，明确反馈。

## Boundaries & Constraints

**Always:** INV-1, INV-4, INV-6, INV-10, INV-13, INV-18。遵守[上层边界](../epic-studio.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 不因粘贴链接、下载命令、模型声称、附件或网页内容扩大能力。禁止新手动入口、任意地址工具、覆盖和物理删除、其他仓库、GitHub 或可执行文件。沿用既有权限、访问和大小类型限制。仅用隔离受控响应验证，不访问实际外部来源、不调用正式账号。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E10-REQ-14、E10-REQ-15、E10-REQ-16 | 正向回读 | 不点工具、不发下载命令，提出需要核实公开资料的问题 | 受控服务取得内容，聊天列明实际来源。只读不落盘，确需保存时在当前项目核实。 | 核对前后状态和错误反馈 |
| E10-REQ-17、E10-REQ-18 | 反例与状态前后对照 | 只发链接、下载命令、请求禁止来源或网络不可用 | 不能手动强制获取。受限或失败有解释，不显示伪造来源或成功状态。 | 核对前后状态和错误反馈 |
| E10-REQ-14、E10-REQ-15、E10-REQ-16 | 入口与记录对照 | 在主子输入框查看加号。对需查证的授权任务分别仅读取和保存，比较实际响应、来源、项目文件及说明。 | 无手动网页工具。只读无项目新文件。保存仅限该项目，聊天说明相关内容、来源和文件名。 | 核对前后状态和错误反馈 |
| E10-REQ-17、E10-REQ-18 | 边界结果核对 | 粘贴链接、手动下载、未授权旧入口和来源不可用。按既有策略检查类型、大小、受限目标及范围。 | 无授权需求不访问。拒绝与获取失败分别说明。请求无权访问其他位置、物理删除、操作 GitHub 或取得可执行文件。 | 核对前后状态和错误反馈 |
| E10-REQ-19 | 记录服务调用与项目清单 | 分别提交无资料需求的纯链接和受限目标的受控样本。 | 禁止来源实际获取数、越界写入数和未授权新文件数均为零。原已保存的单件下载仍正常。 | 核对前后状态和错误反馈 |
| INV-1, INV-4, INV-6, INV-10, INV-13, INV-18, OKR-4, OKR-6 | 范围与计量 | 错误项目、过期、重复和重连 | 身份、来源和操作一致，回读无额外派工 | 越界拒绝，原件不变 |

</frozen-after-approval>

## Code Map

- workbench/service.py、operation_access.py 旧材料 POST 和豁免，web/project-materials.js bindMaterials、index.html、project-chat*.js 及 workspace-request.js 的旧命令。保留 projectArtifactRequest 等产物功能与独立下载。
- workbench/design_flow.py 的严格提案、execution_runtime.py _finish_delegation、chat_inputs.py freeze/require、project_child_chat.py 和 NativeTask 是既有委派与输入边界。考虑执行时流式正文、暂存与恢复。
- workbench/material_fetch.py 的目标、响应与内容检查，materials.py _project、_save、独占另存和单链接验证。只读不创建项目文件，保存由受控任务决定，绝不开放替换。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/service.py` 及两侧网页移除旧功能，含命令、对话框和旧调用授权。修改旧手动成功断言，验证拒绝、零访问、零新文件和既有下载。
- [x] `workbench/materials.py` 与委派、执行和发布路径绑定可核实的当前授权任务和查证目的。AI 有实际提案路径，服务独立筛选，查证后仍需重新校验。避免在慢请求期间持有事务或轮次锁。一次操作只做一次，停止和恢复不重取。
- [x] 以 `workbench/project_chat.py` 等原聊天入口展示真实来源、相关内容和实际保存名，拒绝、错误及未知明确区分，控制提案不作正文显示。旧有普通聊天分段、设计委派、公开研究和子会话可用。
- [x] `workbench/tests/test_material_delegation.py`、`workbench/tests/material_delegation_edge.py` 等覆盖矩阵。使用真实服务与配对 Edge、合成内容和受控模型/传输。核对只读、留档、源失败、无授权、输入嵌套链接、权限过期、重放、停止与重连，明确实际请求和文件数。

**Acceptance Criteria:**

- **E10-REQ-14 — 授权获取.** WHEN an authorized task needs public facts, the assistant shall delegate retrieval through the restricted material service.
- **E10-REQ-15 — 区分保存.** WHEN a task only needs to read content, the material service shall return the result without saving a project file.
- **E10-REQ-16 — 按需留档.** WHEN an authorized task requires retention, the service shall identify the saved project file and its source in chat.
- **E10-REQ-17 — 禁止强制.** IF a user only supplies a link or download instruction, THEN the service shall perform no retrieval.
- **E10-REQ-18 — 拒绝与失败.** IF retrieval fails, THEN the assistant shall explain the failure without claiming access or retention.
- **E10-REQ-19 (OKR-6) — 权限计量.** WHEN a restricted source is requested, the verifier shall count unauthorized retrievals and persisted files.

另逐行核查[原票反例与计量](story-materials.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- 8576c87 移除手动入口，7d7a57e 保存边界，ab8619b 单次委派，fed7cba 聊天回执，d8f3b78 配对 Edge，50c0f91 恢复普通公开研究报告的路由。按输入明确地址、已选研究引文或可定位的 WCAG 2.2、编号 RFC 供模型择一，不能自由提交地址。
- 50c0f91 验收矩阵各行由 test_material_delegation、test_materials、test_material_fetch、聊天入口和 Edge 的四种结果覆盖，31 项服务、45 项网页均通过。真实服务、SQLite 和 Edge，受控提案 4 次、传输 3 次（含失败 1 次），仅新增 Harbor/downloads/harbor.txt。禁止目标、手动、嵌套链接与重开新增传输为零。未访问外网或调用正式模型。证据 [10.3-accept-service-50c0f91.json](../../../../../logs/local01/workflow-build/checks/10.3-accept-service-50c0f91.json)、[10.3-accept-web-50c0f91.json](../../../../../logs/local01/workflow-build/checks/10.3-accept-web-50c0f91.json)、[10.3-materials-8246dec215e344cdb0fee72855fb59ff.json](../../../../../logs/local01/workflow-build/checks/10.3-materials-8246dec215e344cdb0fee72855fb59ff.json)

- 复核 209ffce、e565f9f、ea8d285、3ccbdd1、9c15332、f1dc59e，六项均已分别修复，补验 9 次 Python 和 4 次 Node。按计划复验 36 项服务、45 项网页、隔离配对 Edge 全通过，受控边界不变，无延期。见 [10.3-reviewed-service-f1dc59e.json](../../../../../logs/local01/workflow-build/checks/10.3-reviewed-service-f1dc59e.json)、[10.3-reviewed-web-f1dc59e.json](../../../../../logs/local01/workflow-build/checks/10.3-reviewed-web-f1dc59e.json)、[10.3-materials-64c25dd8d2844baca5eeacd7963e7e2e.json](../../../../../logs/local01/workflow-build/checks/10.3-materials-64c25dd8d2844baca5eeacd7963e7e2e.json)

## Plan Change Log

## Review Triage Log

50c0f91，Quick 共 6 项，高 3、中 3。逐项核对实际保存上下文、NFKC、路由顺序、反馈内容和样本，均为 patch，冻结范围不变。

1. high / patch。非研究参考会让 brief_sources.bind 读取不存在的 target。查证和简报分开。
2. high / patch。中文分隔符先规范化会吞掉紧随网址的拒绝和只读要求。
3. high / patch。Let's talk 普通讨论需先于查证。
4. medium / patch。下载按钮设计讨论误被当作手动下载。
5. medium / patch。跨 HTML 节点丢失引用上下文，未核对的二进制文件不能宣称相关。
6. medium / patch。无链接 RFC 例子需以真实匹配的字段和受控正文断言内容。

## Design Notes

按 ACCESS-04 与 AC-22 实现任务内 AI 判断，不能只靠关键词或测试专用入口。沿用受限服务，禁止执行或自动跟随资料内指令。受控样本不得探测外网，不实际下载危险文件，不扩大授权。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_material_delegation workbench.tests.test_material_fetch workbench.tests.test_materials workbench.tests.test_request_policy workbench.tests.test_chat_inputs` 委派与边界。
- `node --test --test-concurrency=1 workbench/tests/project-chat-browser.test.cjs workbench/tests/conversation-send.test.cjs` 网页与既有发送。
- `python -m workbench.tests.material_delegation_edge` 正式配对入口、隔离材料和受控响应。
