---
title: '保存设计稿后查看分层与机制证据'
type: feature
ticket: '1'
created: '2026-12-14'
status: done
baseline_revision: 'a0ac8f37b2a369f1b72d5f02ab6a101532c47ddb'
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

**Traces:** E09-REQ-01, E09-REQ-02, E09-REQ-03, E09-REQ-04, E09-REQ-05, E09-REQ-06, E09-REQ-07, INV-1, INV-3, INV-5, INV-8, INV-11, INV-12, INV-15, OKR-4, OKR-5

**Problem:** 分层与机制目前靠手动触发。手工修订可能共用项目修订号，旧证据易跨稿误用。

**Approach:** 在公布 GDD 成功的事务内分别登记两类任务，提交后由服务核对原授权和回执，按版本展示证据。

## Boundaries & Constraints

**Always:** INV-1, INV-3, INV-5, INV-8, INV-11, INV-12, INV-15。遵守[上层边界](../epic-evidence.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 不在页面读取、流式输出、失败保存、建议或重放时新派工。不补造数值，不自动重跑未知发送。机制到支柱交 9.2。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E09-REQ-01、E09-REQ-02、E09-REQ-07、INV-3、INV-8、OKR-4 | 事件 | 首稿、手改、访谈修订与重放 | 每版分层和机制各一次 | 写入失败零派工 |
| E09-REQ-03、INV-5 | 分层 | 缺引用、错用定义、不可达、组合错误 | G1 恒适用，G2 至 G4 有结果、原因、原文和下一步 | 未知与过期不计通过 |
| E09-REQ-04、INV-11、INV-15 | 机制 | 玩家操作与必要规则表 | 触发、条件、结果、限制、例外、出处 | 缺依据留未决 |
| E09-REQ-05、E09-REQ-06、INV-1、OKR-5 | 局部变化 | 共用数值或规则变化 | 失效项定位，复用列明输入与规则 | 迟到只归原任务 |
| E09-REQ-07、INV-12 | 恢复 | 取消、超时、启动或重连 | 核对授权、回执和计数 | 失效不发，失败可定向重试 |

</frozen-after-approval>

## Code Map

- workbench/gds_publications.py publish、artifact_revisions.py append_revision、guided_grill.py 和 TXT 原稿路径区分真正成功的新版本与既有读取。
- workbench/execution_runs.py dispatch_boundary 与 execution_runtime.py _recover 处理派工。operation_access.py 空上下文不是授权证明。
- workbench/rule_checks.py _evaluate、rule_check_lineage.py compare、mechanics.py 与 mechanics_revisions.py 复用已验证计算。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/gds_publications.py` 与 `workbench/artifact_revisions.py` 在同事务登记项目、版本、种类、输入和规约指纹。含首次生成、修订、显式采纳。验证中断、回滚与幂等。
- [x] `workbench/execution_runtime.py` 接入实际服务授权和原回执。启动检查未决任务，确认过期、取消、目标重试及重连零派工。沿用受限执行器。
- [x] `workbench/rule_checks.py` 与 `workbench/mechanics.py` 按来源运行 G1–G4、DBT、RT、LED 与机制提取，保留必要规则表与原文、推断、未决。新稿比较依赖，旧稿不借用。
- [x] `workbench/web/rule-checks.js` 与 `workbench-ui/src/live/Studio.tsx` 接入所选版本摘要和失败重试，首次定位遵守主动关闭和输入焦点。
- [x] `workbench/tests/test_save_evidence.py` 及 `workbench/tests/save_evidence_edge.py` 覆盖矩阵和规则单独变化，核对实际服务与派工前后计数。

**Acceptance Criteria:**

- **E09-REQ-01 — 保存事件.** WHEN a GDD version commits, the service shall register one layer assessment and one mechanics extraction for that input.
- **E09-REQ-02 — 重复保护.** IF a save fails or its event repeats, THEN the dispatcher shall create no additional assessment or extraction.
- **E09-REQ-03 — 分层证据.** WHEN verification finishes, the workbench shall show each layer’s applicability, outcome, source and next step.
- **E09-REQ-04 — 规则来源.** WHEN extraction finishes, the service shall distinguish source statements, inferences and unresolved values for each mechanic.
- **E09-REQ-05 — 过期.** IF an input changes, THEN the service shall exclude affected old evidence from current passing results.
- **E09-REQ-06 (OKR-5) — 证据计量.** WHEN reusing evidence, the verifier shall record which inputs and rules remained unchanged.
- **E09-REQ-07 (OKR-4) — 事件计量.** WHEN a saved event reappears, the verifier shall count dispatches per revision and check type.

另逐行核查[原票反例与计量](story-evidence.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

### 2026-12-14 执行记录

以下日志均在本机 `logs/local01/workflow-build/` 下，使用隔离项目和受控适配器，不含正式账号、真实模型或 H1 验收。

- `c78af57` 登记和回滚，25 项通过（`e091-registration-v2.txt`）。`abfeb75` 授权、派工边界、启动核对与定向重试，18 项通过（`e091-runtime-v2.txt`）。
- `fcba0d6` 绑定来源、规则指纹和直接父稿，16 项通过（`e091-report.txt`）。变更规则语义时须同步维护分层规则版本。`0e95f3e` 补验证访谈采纳与重放，含相关服务和分层用例共 64 项通过（`e091-final-service.txt`）。各轮存在重叠。
- `c16711f` Studio 构建及 35 项控制器测试通过（`e091-browser-unit.txt`）。[9.1 配对 Edge 回执](../../../../../logs/local01/workflow-build/checks/9.1-edge-ed0e28952117407cb066ef26d9a01444.json)记录同一项目修订号下四个版本，各分层一次，机制分别 1、2、1、1 次，第二版包含一次显式失败重试。切稿、原文、焦点、关闭和重载通过。页面关闭或重载期间服务记录 Windows 10053 连接中止，浏览器和数据库断言均通过。
- `44602a0` [8.2 引导流程兼容验证](../../../../../logs/local01/workflow-build/checks/8.2-edge-8c59ac1b2d7f451ab8745cfbfb6cb64d.json)保留原有 29 次请求，另核对两份 GDD 的 2 次机制提取，恢复前后派工、发布、结果写入、请求增量均为零。

- dbe9b3e 独立复验 [14 项服务检查](../../../../../logs/local01/workflow-build/checks/9.1-accept-service-dbe9b3e.json) 与 [Edge 回读](../../../../../logs/local01/workflow-build/checks/9.1-edge-3eacc6e0f2f24e74baa5bc1f230a31d0.json) 通过。保存与重复、四层反例、未决、规则和输入分别变化、失效和重试均有断言。受控供方，刷新关闭记录 10053。

复核 6481102。9 项均按上述次序完成，65bf63a、fe8dc04、e7ab2f4、860cd95、a93c774、ddddabc、c7ddd08、1d759ad、6481102。验证活动重启、授权回滚、机制散列和交接、TXT 一次评估、失败次数、数值引用、层范围、弃用传播和手动选择后的新版本。旧结果缺规则版本保守视作过期。

[121 项检查](../../../../../logs/local01/workflow-build/checks/9.1-reviewed-service-6481102.json) 及 [Edge 回执](../../../../../logs/local01/workflow-build/checks/9.1-edge-ff74c24e0bb94cc0a14c992efe7d4484.json) 均通过。隔离模型，未触及真实登录。重载或关闭记录 Windows 10053，不影响浏览器与落库断言。

## Plan Change Log

## Review Triage Log

dbe9b3e，Quick 9 项。逐项回读调用路径，3 高、6 中。均可在现有契约和内部数据内修复，沿用已验证实现和用户要求的逐节提交。

1. high / patch。native_state 对仍活跃的任务读取 pid、created，SQL 投影缺字段。启动中断回读需覆盖。
2. high / patch。_finish_workflow 完成发布时直接进入写事务，register 才取轮次锁。复用现有短提交边界，保持先权限后事务。
3. high / patch。mechanics_revisions 的缺省散列直接使用最新规则。需绑定手动、复查和旧稿的确定规则。
4. medium / patch。TXT 修订时 reconcile_edit 和保存后分层各执行一遍。核对实际计算次数和旧资格。
5. medium / patch。失败未计本地已执行派工。按真实执行次数度量。
6. medium / patch。数字字符相同不能证明单位和出处，中文数词也需保守处理。
7. medium / patch。首段不等于来源，空依据应按事实显示核对范围和缺口。
8. medium / patch。needs_review 及其缺项不可仍标原文有效。
9. medium / patch。先手动选版后保存，新结果被原选择遮住。确保用户知晓，保留关闭与焦点。

## Design Notes

沿用 E08 的 source_id、branch_input 和直接父稿。机制成功公布保留 9.2 可消费的精确修订依据。只在隔离工作区使用受控适配器，不触发真实账号或正式服务。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_save_evidence` 原子保存及任务证据。
- `python -m workbench.tests.save_evidence_edge` 真实配对 Edge 核对登记、展示、重放和恢复，留存版本和增量。
