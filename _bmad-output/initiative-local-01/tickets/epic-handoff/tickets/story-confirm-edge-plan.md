---
title: 'E05.2 配对工作台签认与交付'
type: feature
ticket: '2'
created: '2026-12-10'
status: built
baseline_revision: 'ec921cd940edd365dbac3d0d327d2045892d67ff'
route: full
route_source: pinned
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md'
  - '_bmad-output/initiative-local-01/acceptance-contract.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-confirm-export.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-confirm-transaction-plan.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-confirm-package-plan.md'
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Traces:** E05-REQ-05 E05-REQ-06 E05-REQ-07 E05-REQ-08 E05-REQ-09 E05-REQ-10 OKR-1 OKR-2 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** 已配对工作台能展示审阅材料及资格。创作者还缺少同页准备、明确 H1、查原回执和下载已确认包的入口。

**Approach:** 现有页在确切所见组合下提供两个动作，经同一认证服务保存准备和签认。另提供只读核对和冻结 ZIP 下载。

## Boundaries & Constraints

**Always:** INV-1 绑定工作区、项目、选择代次、所见组合和响应身份。INV-2 仅明确点击才能签 H1。INV-5 以服务所报资格和原子复查为准。INV-8 固定原操作并可只读核对。INV-9 下载固定已确认快照，数据离线可读。

**Never:** 自动签认、自动重发未知签认、将旧回复应用到别的视图、用最新草稿替换既有 H1、扩大凭证或权限、调用模型、代真实创作者签认、改变 v8 范围或 C2 草稿。

## I/O & Edge-Case Matrix

| ID | 场景 | 状态 | 可观察行为 | 异常 |
| --- | --- | --- | --- | --- |
| E05-REQ-05 / INV-2 | 所见审阅 | 同一来源、版本、组合及基线 | 明确准备后显示可核对标识，只有用户随后明确点击才发签认 | 阻断、过期或变更时冻结旧资格并提示重审 |
| E05-REQ-06 | 两端并行编辑 | 准备后另端改内容 | 显示可核对实际差异；需重选时列明并保留用户选择权 | 迟到或错范围回执不得改变当前视图 |
| E05-REQ-07 / INV-8 | 丢失确认回复 | 同源重开后仍有原操作 ID | 显示原记录人、时间、版本及快照或当次未登记；核对只读 | 不以同一请求自动重签 |
| E05-REQ-08 / INV-9 | v3 已签，v4 在编辑 | 所见页默认最近确定的 H1，或明确录入旧 H1 ID | 下载按确切确认 ID 的 ZIP，服务与 CLI 输出一致 | 范围、格式、身份或摘要失配不触发下载 |
| E05-REQ-09/10 | 接收者只收到 ZIP | 标准导出或必需成员缺失 | 既有 `inspect-handoff` 能核对原件及确认或报告缺失 | 实现不依赖会话数据库 |

</intent-contract>

## Code Map

- `workbench/web/handoff-review.js` 的已配对作用域、`load`、视图代次和同源 handoff 存储由现状保留。新增专用控制器，随作用域及已验证视图更新，使用同页 `handoff-review-view.js` 文本渲染。`index.html`、`browser.py` 注册相应按钮、状态和脚本。`workspace.js` JSON 错误保留已认证服务的 `details`。
- `workbench/handoff_prepare.py` 有 `/prepare` 与只读 `/prepared`。保存准备引用而非令牌。恢复校验项目、所见 revision/source/review/baseline。若相异，保留可见标识及重审选择。不要在恢复时签。
- `workbench/handoff_confirm.py` 使用 `/confirm` 与 `/confirmation-receipt`。签认前保留同范围操作 ID。核对外层操作 ID 与内层审阅身份，允许服务原回执复用原操作/准备 ID。404 或暂未登记均无签成功依据。给可复制的 ID 供换端口时使用 CLI 正常恢复入口。只读核对失败或未知的处理保留原信息，支持用户显式继续。
- `workbench/handoff_export.py` 的 `/export` 返回 ZIP，使用现有同源配对认证，不改服务权限。点击时捕获项目和确认。按 `application/zip`、工作区、项目、确认 ID、SHA-256 校验后下载；迟到、错误和作用域更换不提交下载。优先共享现有 HTTP 请求逻辑。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/web/handoff-confirmation.js` 与配对页面注册文件实现完整的准备、显式 H1、冲突、重开和只读原回执。Node 和认证回环验证后独立提交。
- [x] 在同一审阅页加入既有 H1 下载，校验实际 ZIP 与范围。对应 Node 和认证回环验证后独立提交。

**Acceptance Criteria:**
- E05-REQ-05/06/07，经两个明确用户动作才产生隔离 H1 夹具提交。审阅、准备及回执恢复阶段只读取或记录它们各自的对象。陈旧输入展示服务差异并要求重审。
- E05-REQ-08，v4 草稿不改变 v3 的浏览器或 CLI 下载内容。相同冻结快照重复输出一致。
- E05-REQ-09/10，独立接收者用已验证读入口识别原件、决定及缺件，禁止以新文件代替旧文件。
- OKR-1/2/3，记录正常页面、可见状态、版本和原件相关验证分别用到的真实入口。真实配对 Edge 与真实作者 H1 均由实际可用会话和创作者验收。

## Implementation Notes

- Use only chatgptPC, strict environment `[local Windows workstation]`, `C:/kaifa/local01`, branch `local-01`. Preserve C2 stash `21e7bb2b350eaa4a1a1471022164f9d1a691f5ed`, package stage, and other edits. Stay within existing paired browser and Windows fixture routes. Do not open actual Edge for this stage or submit a real creator confirmation. No push or merge.
- After the first slice passes, make a separate local `git commit --only` selecting just that slice, citing AD-5, ADR-0032 and E05.2. Then implement, verify and separately commit the export slice. Save commands and outcomes in `logs/local01/verification`. The root maintains the plan and final review. Report each local commit when green.

## Plan Change Log

## Review Triage Log

### 2026-12-10 · BMAD Quick

- [high] [patch] 直接确认回执必须对应本次操作和准备。原回执别名由 `/confirmation-receipt` 绑定本次操作后才能显示成功。`902c4fa`。
- [high] [patch] 首次准备冲突或重开需显示原所见实际差异。`3c8efd5` 用经范围核对的原材料和当前比较。`f329ba8` 在同项目刷新先到时也保留原请求差异。
- [high] [patch] 关闭标签后仍能核对签认原操作。`902c4fa` 要求在提交前持久记录并读回操作。
- [medium] [patch] 坏记录不干扰有效回执。`902c4fa` 忽略无法读出的条目。`f67a794` 对可识别但缺绑定的指针保留原 ID 和 CLI 核对指引。
- [medium] [patch] 无中央目录的截断 ZIP 即使摘要相同也应拒绝。`996a12e` 加入目录、末尾与本地条目边界核对。
- [low] [patch] 共享请求实现从超限脚本独立。`e5d00a6` 后 `workspace.js` 为 399 行，仍使用同源配对权限。
- [defer] 实际配对 Edge 页面操作、Edge 保存与创作者真实 H1 需单独记录。自动夹具只验证范围、状态和文件。

### 2026-12-10 · 七阶段外审第 6 与第 7 阶段

- `fc7d886` 保留原签认进行中即返回未登记的操作 ID，并把迟到的确定拒绝归到原项目和原请求。`6bd4fdd` 使冻结下载不随新草稿刷新丢失，清楚标出所下载的最近或历史 ID。
- 固定提交只读复核分别确认原操作、别名绑定、持久化、ZIP 边界、历史选取、坏指针以及同项目先刷新后返回冲突的修补结果。阶段 7 的认证回环和组件测试范围见下文。实际配对 Edge 和真实 H1 尚无验收记录。

## Verification

- `node --test workbench/tests/handoff-browser.test.cjs workbench/tests/handoff-browser-repair.test.cjs workbench/tests/handoff-confirm-browser.test.cjs workbench/tests/handoff-export-browser.test.cjs` 与所改 JS 的 `node --check`。覆盖准备与确认分离、陈旧差异、错误回执、未知回执恢复、作用域切换、稳定历史下载和完整身份摘要。
- `python -B -m unittest workbench.tests.test_handoff_browser -v` 以及确切的确认与导出回环用例。使用隔离 Windows 夹具、无模型请求、不执行真实创作者 H1。各小节单独记录日志与本地提交。

## Auto Run Result

Status: built

浏览器准备、明确签认和原回执 `a46d3ee`，冻结 ZIP 下载 `1ade5df`。按需修补完成至 `f329ba8`。最终 36 项 Node、12 项最终 Windows 认证回环、所有工作台 JavaScript 语法和 Git 差异检查通过。实际 Edge 配对、保存和创作者 H1 留作阶段 7 的人工验收。 [最终组件复验](../../../../../logs/local01/verification/local01-v8-final-node.txt) · [最终 Windows 回环](../../../../../logs/local01/verification/local01-v8-final-paired-windows.txt)
