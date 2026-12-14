---
title: '从选定简报形成并行设计分支'
type: feature
ticket: '2'
created: '2026-12-13'
status: done
baseline_revision: '9f0758e7b63dd07b6aeeb7669c8aefe387f80304'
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

**Traces:** E08-REQ-09, E08-REQ-10, E08-REQ-11, E08-REQ-12, E08-REQ-13, E08-REQ-14, E08-REQ-15, INV-1, INV-4, INV-7, INV-10, INV-11, INV-15, OKR-4, OKR-5

**Problem:** 生成 GDD 时缺少可追溯简报，旧叙事建议依赖支柱，UX 缺少引导。

**Approach:** 复用项目版本目录、主路由、原生问答与配组，按明确选源派工。

## Boundaries & Constraints

**Always:** INV-1, INV-4, INV-7, INV-10, INV-11, INV-15。遵守[上层边界](../epic-guidance.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 不改原生 GDS，不把简报当 GDD 根。保留旧 TXT 原样核验、旧任务读取和 OQ-9 显式兼容。访谈归 8.3，自动核验归 9.1，通用 @ 归 10.2。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E08-REQ-09、E08-REQ-10、INV-1、INV-11 | 选源 | 零、一、多份或选择后被修订 | 先整理或明确版本，单份展示并采用 | 不猜最新，不无源派工 |
| E08-REQ-11、INV-7、INV-10 | 初稿 | 已存循环、机制、目标体验 | 叙事与 UX 可并行 | 缺项仅讨论，旧 TXT 可直接核验 |
| E08-REQ-12、E08-REQ-13、OKR-4 | 叙事 | 影响决定、结果、反馈、支柱或用户要求 | 显示理由，明确重开 | 拒绝后迟到建议无效 |
| E08-REQ-14、E08-REQ-15、INV-4、INV-15、OKR-5 | UX 问答 | 操作、信息层级、状态、反馈 | 同稿同组配套，版本可查 | 新稿不接管旧成果 |

</frozen-after-approval>

## Code Map

- workbench/artifact_catalog.py originals/exact 及 brief_sources.py 可核对显式版本。gds_sources.py 的 source_id 专指设计稿。
- workbench/gds_execution_state.py register/load 与 gds_publications.py 核对输入和成稿。design_portfolio.py 佐证配组。
- workbench/narrative_options.py suggestion 与 project_options.py 处理选项代次。web/project-chat-guide.js 显示输入。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/gds_sources.py` 与 `workbench/web/project-chat-guide.js` 提供项目级简报选择，服务端按版本固定到原生 gds-gdd，保留决定及配套文件。同一简报生成两稿后只修订一稿。
- [x] `workbench/gds_execution_state.py` 与 `workbench/gds_publications.py` 在正式入口核对初稿内容及分支前置，固定源和配组，验证并行改稿。
- [x] `workbench/narrative_options.py` 与 `workbench/web/project-list.js` 初稿后按依据显示叙事，用户拒绝优先。
- [x] `workbench/gds_workflow.py` 引导 UX，示例及逐步问题，保持原生双件同组。
- [x] `workbench/tests/test_guided_design.py` 与 `workbench/tests/guided_design_edge.py` 覆盖表格、旧文件与版本交错，核对实际入口。

**Acceptance Criteria:**

- **E08-REQ-09 — 简报选择.** WHEN one usable brief exists, the router shall show it as the default input unless another valid choice exists.
- **E08-REQ-10 — 缺少来源.** IF the brief is missing or ambiguous, THEN the router shall request a selection or preparation before formal GDD creation.
- **E08-REQ-11 — 并行.** WHEN the saved draft contains its loop, mechanics and target experience, the service shall enable parallel design branches.
- **E08-REQ-12 — 叙事.** WHEN narrative affects a design decision or the creator requests it, the router shall expose the narrative stage.
- **E08-REQ-13 — 拒绝优先.** IF the creator declines narrative, THEN the service shall ignore late suggestions until explicit reopening.
- **E08-REQ-14 — 视觉交互.** WHEN interaction design begins, the router shall guide verification of actions, information hierarchy, states and feedback.
- **E08-REQ-15 (OKR-5) — 来源计量.** WHEN a branch saves, the verifier shall compare its recorded GDD and companion group against the inputs at dispatch.

另逐行核查[原票反例与计量](story-design.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- ef8cf69、2f5010c 核实简报，02875a6、0c07f7a 固定版本与并行来源，67e5285 核对叙事，d50a53a 逐步完成 UX。981e9a0 双分支联测。手工版本单独派生，直接父稿用于追溯，不继承原生配套。后续 E09、E11 沿用源 ID、首事件与 branch_input 核对。
- 021fa81、72b685d、3d108a6 修正 TXT 直接父稿、派工依据缺失、子讨论回读。其余兼容检查至 118dd0b，[旧 TXT 与复用](../../../../../logs/local01/verification/e06-2-lineage-363d9de8cdcf44b6890414a8590abff1.json)。双身份只核对受影响的独立任务准备。
- [Edge](../../../../../logs/local01/workflow-build/checks/8.2-edge-2edce78f31734ac4b65c913ef0fda48f.json) 29 次受控请求，11 份原件，非真实提供方。服务 27 项、网页 26 项通过。外层读取脚本误取 after，核对原脚本在刷新后实时比较内容与请求数，报告只写 before 和增量，复读通过。

复核 #1–7 依次由 8ed68fc、e8187e8、f3b215b、9972d5e、0236dd1、ee4ecff、88ef278 修复。全部通过，未延期。[98 项服务](../../../../../logs/local01/workflow-build/checks/8.2-reviewed-service-88ef278.log)、[30 项网页](../../../../../logs/local01/workflow-build/checks/8.2-reviewed-web-88ef278.log)、[Edge 复验](../../../../../logs/local01/workflow-build/checks/8.2-edge-7dc94a703add4c56a54122ce31ec9324.json)。刷新前后服务快照及浏览器回读均相同，四项计数增量均零。服务日志出现一次连接中断 10053，浏览器无报错，测试正常结束。受控样本未使用实际模型。初稿与叙事识别依据可定位的正文，隐含表达需要明确选择或补充。

## Plan Change Log

## Review Triage Log

118dd0b，Quick 七项。高 3、中 4、低 0、否定 0、未证实 0。沿用已有接口与原件核对，逐项修复。

1. high / patch。binding 只查三项正文，旧 TXT 可直接派生。保留直接核验，新派生核实简报链。
2. medium / patch。主入口与 prepare 都把“包含视觉反馈的 GDD”送到 UX。优先识别创建对象。
3. medium / patch。creator_request 只匹配开头，叙事已派而选择仍未定。统一核对主动请求和拒绝代次。
4. high / patch。evidence 把 Overview 当作正文并略过完整表格。核对标题和数据行。
5. high / patch。projectProgress 只核项目修订，组合覆盖其他稿件。下一步同样按稿件筛选。
6. medium / patch。DesignFlowTurn 仅排除研究，意图不明时仍能代选 PRD。保留显式兼容。
7. medium / patch。Edge 比较浏览器请求而报告写死增量。追加固定输入、答案、游标与服务端实际计数。

## Design Notes

沿用 8.1 原生任务和既有回执。执行前核对主流程、直接请求和恢复入口。证据与当前选择分开，禁止借用其他稿件。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_guided_design` 选源、正式派生和迟到反例。
- `python -m workbench.tests.guided_design_edge` 隔离 Edge 实际流程，受控原生回复，核对原件、版本与两份配套。
