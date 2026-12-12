---
title: 'E05.1 创作者退回与非核心事项延期'
type: feature
story_ticket: '1'
created: '2026-12-10'
status: built
baseline_revision: '849ead652e52960a19379a5c118a5535182af57e'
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
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-package.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-comparison-plan.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E05-REQ-01 E05-REQ-02 E05-REQ-03 E05-REQ-04 OKR-1 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** Windows CLI 已能核对实际组合及其差异。创作者还不能对所见组合中的项目退回或登记可延期的观察。

**Approach:** 采用同一已认证本机服务，通过普通 CLI 或后续已配对网页提交确切审阅身份、材料项和人为决定。持久化可重开的项目回执。先完成并提交退回，再实现并单独提交延期。

## Boundaries & Constraints

**Always:** INV-1 在项目事务中绑定创作者所见审阅身份、项目头及所选材料项。INV-2 使用已认证的本机创作者入口并从服务端 Windows 进程身份记录人，执行器路由不持有该权限。INV-5 核心缺件、过期证据、适用核验失败继续阻断。INV-8 同作用域操作重放返回原回执，不同输入复用 ID 拒绝。INV-9 最近确认与既有原件不被退回或延期改写。

**Never:** H1 签认、替人决定、修改已有确认记录、从执行器派工启用决定、把延期当作核验通过、改认证配置、真实模型请求、C2 或上游改动。E05.2 的确认与导出在后续小节。

## I/O & Edge-Case Matrix

| ID | 场景 | 输入 | 行为 | 失败处理 |
| --- | --- | --- | --- | --- |
| E05-REQ-03 | 退回 | 已观察到的当前审阅 ID、其中可辨识的材料项、理由 | 持久记录项、人、理由、所见修订与时间，重开可看到。仍有效的同一退回项阻断就绪 | 材料、身份、修订或项目变化后拒绝原提交 |
| E05-REQ-04 | 延期观察 | 所见组合的非核心观察、负责人、下一次验证动作 | 重开显示完整理由和跟踪字段。不能使核心证据阻断消失 | 空责任、空动作、不属于当前组合或直接延期核心阻断被拒绝 |
| INV-1 / INV-8 | 重放 | 同工作区、项目及请求再次发出，随后复用 ID 但修改输入 | 原请求返回同回执，项目间记录隔离 | 冲突不写入 |
| INV-2 / INV-9 | 确认与执行边界 | 调用退回/延期、存在已确认基线，或未认证请求 | 工作台项目与确认原件保持原样。没有 H1、执行器派工或跨项目侧效应 | 未认证请求拒绝 |

</intent-contract>

## Code Map

- workbench/handoff_review.py 与 handoff_snapshot.py 已能在项目事务中重算实际审阅。他们报告材料、机制、支柱选项与规则证据和稳定 ID。应用决定后把适用决定纳入身份和比较，不把列表选项或历史上次确认时间混入身份。
- workbench/handoff_actions.py 保存确定性的回执与当前项目审阅决定。复用 execution_intent 的操作校验、ProjectIndex.project_transaction 和 SQLite 作用域。列出 stable item_id 映射到选定文档、机制、支柱、规则、视图或独立观察。不从路径定位任意文件。退回可绑定仍存在且内容身份未改的所见材料项。延期只记录明确负责人和下一步的非核心观察，并保留业务证据阻断。人用服务端可信 Windows 用户名，例如 os.getlogin，忽略调用者的代署字段。
- workbench/service.py / execution_cli.py 沿用认证回环、明确当前项目和选定审阅身份。为 webhook 或执行器添加路由均超出范围。候选仍需通过 Windows CLI 与隔离服务验证。涉及真正用户的决定仍由本人通过产品做。
- workbench/tests 使用现有回环夹具。验证状态/作用域、稳定操作回执、同修订旧客户端、缺必填字段、退回和延期的不同效果。不造真实 H1。

## Tasks & Acceptance

**Execution:**
- [x] workbench/handoff_actions.py、handoff_review.py、handoff_snapshot.py、service.py、execution_cli.py 和定向测试 — 实现 E05-REQ-03。先验证并只提交本小节，再开始下一项。
- [x] 同一入口与对应定向测试 — 实现 E05-REQ-04。验证并分开本地提交。禁止将两小节合并到一个提交。

**Acceptance Criteria:**
- E05-REQ-03：创作者退回所见确切审阅的一项时，受认证 CLI 应返回可重开核对的项、理由、实际人和修订。
- E05-REQ-04：创作者明确延期可延期事项时，CLI 应保存并展示负责人及下一次验证，核心证据阻断持续生效。
- INV-1、INV-2、INV-5、INV-8、INV-9：旧版、异项目、重复和未认证请求都有确定结果。不能写入确认或触发派工。

## Implementation Notes

环境 [local Windows workstation]，C:/kaifa/local01 的 local-01。需要连接时 strict_match=true。保留 C2 stash 21e7bb2b350eaa4a1a1471022164f9d1a691f5ed。完成并验证每项后立即单独本地提交，仅限本项文件。使用 Git 明确路径，提交作者可用 Codex。计划与验收日志汇总由协调会话维护。不要推送、合并或打开浏览器/模型服务。

## Plan Change Log

## Review Triage Log

### 2026-12-10 复核

- [high] [patch] BMAD：机制或视觉只随标题和坐标搬迁时，原退回仍应绑定所见材料。现使用材料语义及已接受来源谱系保持回执，实际证据变化由各守卫重核。
- [high] [patch] BMAD：同项目并行 GDD 的相同空规则层不能共享回执。当前或经验证的前驱来源才可匹配。
- [medium] [defer] BMAD：E03-REQ-04 的特定段落退回及相关证据传播作为独立小节跟进。此小节的材料退回阻止资格，但尚未提供段落粒度的投影。
- [medium] [patch] BMAD：延期四个合法文本字段的组合可能超出 16 KiB 请求上限。专用输入上限和四个 4 KiB 中文字段测试覆盖。
- [medium] [patch] BMAD：同一选择的不同机制参数顺序不构成不同决定。快照与请求指纹对这组参数采用相同语义。
- [high] [patch] 阶段 6 外审：标题修改导致未处理的退回消失。与第一项归因一致，真实 CLI 用例确认原回执和阻断保持。
- 阶段 6/7 外审分别核对了退回、延期以及本次修复。旧回执的精确投影可重现时继续匹配。没有足够投影的历史回执保留原记录。


## Verification

- 本小节各自运行独立的 Windows CLI 回环和对应单元测试，列出命令、结果、提交及日志。
- python -B -m unittest workbench.tests.test_handoff_actions workbench.tests.test_handoff_snapshots -v
- git diff --check
- 独立 Windows 验证 15 项通过。定格差异摘要和逐案输出见 `logs/local01/verification/e05-1-review-decisions-final-independent.txt`。Git 差异检查通过。

## Auto Run Result

Status: built

已分开保存创作者退回和非核心观察延期。材料返回和延期记录绑定所见审阅身份，延期不会提升资格。特定段落退回、Edge 接线及 E05.2 在后续独立小节。
