---
title: '在阶段收尾选择是否追问'
type: feature
ticket: '3'
created: '2026-12-14'
status: done
baseline_revision: '9f9cafbd56581e6366f8cbe0a6f8640d6a081505'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E08-REQ-16, E08-REQ-17, E08-REQ-18, E08-REQ-19, E08-REQ-20, INV-1, INV-3, INV-8, INV-10, INV-12, OKR-4

**Problem:** 旧访谈只认最新实例和 GDD，不能在简报及分支成稿时按实际材料选择追问。

**Approach:** 用现有 local01-grill 关联具体决定和版本，按实例保留待答，显式采纳才产生修订。

## Boundaries & Constraints

**Always:** INV-1, INV-3, INV-8, INV-10, INV-12。遵守[上层边界](../epic-guidance.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 不新增全局 Skill，不阻挡退出，不把继续或回答自动当采纳。预审邀请和失败补问归 11.2。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E08-REQ-16、INV-1 | 收尾 | 简报、GDD、已启用叙事、UX 四处 | 按实例、阶段、固定输入、时点只邀一次 | 刷新不重邀，不吞其他实例 |
| E08-REQ-17、INV-10 | 追问 | 只有简报 | 定位材料和决定，不需设计稿 | 选错版本或项目拒绝 |
| E08-REQ-18、OKR-4、INV-3、INV-12 | 中断 | 第二轮切换、重开 | 原问题及已答不变，新增调用零 | 不重问或重发 |
| E08-REQ-19 | 离开 | 关闭、拒绝、暂停 | 即时释放，可本人再开 | 不自动复活 |
| E08-REQ-20、INV-8 | 修订 | 选一条明确采纳再重放 | 仅新增所选文件的一次可追溯修订 | 未采纳或错误答案不写 |

</frozen-after-approval>

## Code Map

- workbench/interviews.py 的 latest 和 _select_source 只认最新与 GDD。保留原入口，复用 interview_rounds.py 的问题、回执和上限。
- workbench/artifact_revisions.py save 已校验原件并按操作去重，自开事务。采纳与修订须一致完成。
- workbench/web/project-chat-children.js 区分 GDS 答案与访谈，沿用子输入及关闭。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/interviews.py` 按实际材料、实例和时点提供可选邀请，接受和跳过独立可查。
- [x] `workbench/interview_rounds.py` 和 `workbench/interview_evidence.py` 复用定向访谈，支持无 GDD 简报、三轮每轮最多六问及暂停恢复。
- [x] `workbench/artifact_revisions.py` 原子绑定所选答案和文件版本，验证重复采纳、未采纳和跨项目反例。
- [x] `workbench/web/project-chat-children.js` 将邀请、拒绝、追问、回到原步骤接到真实入口，沿用聊天框、独立草稿与发送，不增加提交答案按钮。
- [x] `workbench/tests/test_guided_grill.py` 及 `workbench/tests/guided_grill_edge.py` 校验矩阵，含两实例、四阶段、跨轮、关闭、重放和实测计数。

**Acceptance Criteria:**

- **E08-REQ-16 — 邀请.** WHEN an eligible design stage ends, the router shall offer one optional interview before exit.
- **E08-REQ-17 — 材料.** WHEN interviewing a brief author, the interviewer shall accept that brief without a GDD.
- **E08-REQ-18 — 中断.** WHEN an interview resumes, the interviewer shall continue from the first unanswered material decision.
- **E08-REQ-19 — 跳过.** IF the operator closes or declines an invitation, THEN the workbench shall release the stage immediately.
- **E08-REQ-20 — 采纳.** WHEN the operator adopts an answer, the service shall create a traceable revision of the chosen material.

另逐行核查[原票反例与计量](story-grill.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- 3c36fd3 阶段与实例邀请，97abc9e 恢复原问题，3b4664f 同事务修订，95825d6 接入原子会话输入。aa84808 修正 8.2 拆分后遗留的聊天分支导入。
- 受控模型、隔离项目。四阶段各两个实例由服务测试核对。两个简报实例用真实配对 [Edge](../../../../../logs/local01/workflow-build/checks/8.3-edge-c055611ca957401abf81b3e543b494e6.json) 复验，第二轮暂停、讨论、跳过和所选答案修订，恢复四项增量均零。未用实际项目与模型。网页 61 项、服务 54 项通过。

复核 #1–7 依次为 74e7114、bc6498a、3f95138、b76b67c、f2d2483、01c3781、71eb1d9，七项修复无延期。两种在途暂停、原操作恢复、提问依据、直接祖先去重、过期只读、CLI 定向续接与重开回归通过。[60 项服务](../../../../../logs/local01/workflow-build/checks/8.3-reviewed-service-71eb1d9.log)、[62 项网页](../../../../../logs/local01/workflow-build/checks/8.3-reviewed-web-71eb1d9.log)、[Edge](../../../../../logs/local01/workflow-build/checks/8.3-edge-cee9b6eccbe143dd97fed93b28017e30.json)。实发子讨论，空草稿、跨项目、关闭、刷新与重启隔离服务。适配器受控，恢复四项增量为零，浏览器无错，服务日志含 10053。

## Plan Change Log

## Review Triage Log

aa84808，Quick 七项，高 3、中 4、低 0、否定 0、未证实 0。依原入口、E04 访谈合同和既有恢复约定修正。

1. high / patch。暂停改变版本，current 会令飞行中的有效结果失效，publish 不释放。仅核对原提问窗口。
2. high / patch。stage 控件只显示 paused 诊断，通用入口不接管访谈。接入原操作恢复。
3. medium / patch。_citation 以首行填充无关提问，impact 为文件名。核对证据并呈现问题影响。
4. medium / patch。subject 用版本号，标题更改时相同决定不会去重。仅同一可证实来源链复用。
5. high / patch。失效后不再属于可邀请原件，旧访谈又排除 offer。已暂停实例需保留只读历史及原因。
6. medium / patch。CLI 查询默认 latest 忽略阶段访谈，明确标识也走旧处理。复用标识和原权限。
7. medium / patch。Edge 未实际发送讨论，恢复只覆盖同项目刷新。验证切项目、主动关闭、空草稿与服务重连。

## Design Notes

沿用已验证的固定材料及 8.2 独立修订链。只读恢复，写入沿用操作人、代次与请求边界。保留旧访谈历史。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_guided_grill` 对照邀请、追问和采纳。
- `python -m workbench.tests.guided_grill_edge` 用隔离数据和受控回复核对真实 Edge、问题、材料原件与实际派工增量。
