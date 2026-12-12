---
title: '项目内在线创作聊天'
type: bugfix
ticket: ''
created: '2026-12-11'
status: built
baseline_revision: '7360491fdb970ba6f24fb835e93627303bb1bec5'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 1
followup_review_recommended: false
context: ['AGENTS.md','_bmad-output/initiative-local-01/acceptance-contract.md','_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md','_bmad-output/initiative-local-01/tickets/epic-workspace/tickets/story-intake.md']
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E01-REQ-10, E02-REQ-01, E02-REQ-02, E02-REQ-03, E02-REQ-04, E02-REQ-05, E02-REQ-08, INV-1, INV-4, INV-6, INV-8, INV-10, OKR-1. Library r8 L18、L240、L267–288、L296、L353、L455。

**Problem:** 现有页面只能在素材处保存聊天文字，另在任务处派发执行。需要像 ji-mu-yun 项目聊天一样，创作者直接发送，主界面显示实时回复和可恢复的历史，可以继续追问。

**Approach:** 当前项目显示创作对话、消息输入框和明确的发送动作。复用已授权的项目执行器、原生会话、事件和恢复。设计工作仍通过现有受验证的委派路由。保留 TXT 和其来源。

## Boundaries & Constraints

**Always:** INV-1、INV-4、INV-6、INV-8、INV-10。按工作区、项目、角色、任务、执行器和原生会话验证归属。保留发送原文和可重试的稳定操作 ID。同一会话每次只接纳一项未决发送。主会话使用当前项目经核验的摘要，并保持委派为唯一可能的行动。消息是纯文本渲染。

**Never:** 不把子任务原始输出送入创作对话或委派调用。不改上游、默认模型、认证、付费和系统策略。不扩大七项白名单或自动 H1。不将旧「保存聊天」入口、原始日志或单任务 JSON 当作实时交谈。

## I/O & Edge-Case Matrix

| ID | 场景 | 输入或状态 | 预期 | 失败处理 |
|---|---|---|---|---|
| E01-REQ-10, E02-REQ-02 | 主页面直接发送 | 项目 A，中文创意 | 创作者原文进入时间线；同处流式显示自然语言答复；完成态可回读 | 可看见执行器原因 |
| E02-REQ-03, INV-1 | 追问及重开 | 刷新或新服务后重新打开 A，继续追问或新开对话 | 普通追问绑定同一原生会话；服务端回读旧对话；显式新对话才新建；B 完全隔离 | 失配拒绝 |
| E02-REQ-02, INV-8 | 丢回执和并发 | 同一操作重复提交，换项目或结果未知 | 同一发送至多派发一次；跨项目不显示旧回复；停在原操作核对 | 不静默换会话或重复派发 |
| E02-REQ-04, E02-REQ-05, E02-REQ-08, INV-10 | 从创作转设计 | 作者明确请求设计处理 | 在聊天上下文能直接发起现有受验证的设计路由；处理详情归任务区 | 非法工作流拒绝；无原始工具文本 |

</intent-contract>

## Code Map

- `workbench/web/index.html`、`workspace.js` 区分当前素材表单与实际创作聊天。新输入框和时间线优先展示，已有 TXT、项目选择和任务控制保留。
- `execution_intent.py`、`execution.py`、`execution_runtime.py` 复用原生任务登记、重复请求回执、验证归属、续接和检查点。新增代码按责任拆分。既有严格 `DesignFlowTurn` 委派协议不接受任意文本。
- `execution_answers.py` 的预览只供运行中当代次，不是历史。持久化聊天回复与对应执行回执在同一成功提交；原文保留为可定位的项目对话来源。读回按项目和会话过滤并限制分页。
- `codex_reply.py` 和 `opencode_native.py` 复用限定目录、无工具的原生文本流和续接。普通设计任务保持现有结构化输出。

## Tasks & Acceptance

**Execution:**
- [x] 实现并定向验证一个端到端小节，含会话登记/重开、流与持久回读、正常网页主入口和两轮对话。按用户节奏验证通过后立即单独本地提交。若拆分，只有正常入口能独立验证的小节才提交。
- [x] 经聊天输入的创意可直接沿原受验证路由进入设计流程。核对独立 TXT、七项菜单、项目切换、原任务恢复及父子隔离。
- [x] 使用正式 Windows 工作台与 Edge 做一段合成对话。优先复用已授权 Codex 的真实调用验证至少两轮同线程并在重开后读回。默认 OpenCode 外部阻塞保留真实状态；受控协议证据另记。

## Implementation Notes

沿用先前工作目录和本地提交约定。已知未跟踪的原恢复计划不属于改动。参考固定 ji-mu-yun 提交 `4cabe16027bef1d474d89a4180fa31606f3f0520` 的 `BrowserUiRenderer.cs` 4698–4758 行，核对行为包括按项目发送、同处显示回复、读取服务端历史和项目切换隔离。界面按 Local 01 自身布局实现。

## Plan Change Log

## Review Triage Log

### 2026-12-11 — 第一轮 BMAD Quick 与外部第 6、7 阶段复核

BMAD Quick 独立报告 6 条，外部复核报告 3 条实现问题和 1 条验收证据边界。二者共同确认设计上下文与原生历史替代需要修复。已通过的网页真实流式、CLI 同会话、跨服务恢复和项目隔离保留。

- [high] [bad_plan] 设计动作丢失同对话前文。补带范围的创作者原文与已确认决定，验证子任务最终产物。
- [high] [bad_plan] 原生会话已确认不可读时没有聊天专用替代。补对话内精确绑定的替代，保留旧引用，结果不明仍暂停。
- [medium] [patch] 聊天和一般执行的重复操作指纹可冲突。核对角色和操作身份，包括旧尝试记录。
- [medium] [patch] 首次发送结果待核对时，后续认证失败会丢失原请求 ID。保持原 ID，重认证时查询原请求。
- [medium] [patch] 原页面移除后，8 KiB 到 1 MiB 范围的原文缺少网页素材入口。恢复独立的材料入口，模型输入限额继续适用。
- [medium] [defer] 默认 OpenCode 拒绝双硬链接，暂时没有正向真实模型验收；Native Codex 的真实对话单列。设计派工已控测，实际 Edge 派发及终态要分别补触达。
- [high] [bad_plan] 外部确认对话内指代的设计请求无法找到前面创意；与 BMAD 第一条共用同一修复。
- [high] [bad_plan] 外部确认通用替代未绑定聊天表及原任务；与 BMAD 第二条共用同一修复。
- [low] [patch] 外部发现聊天任务链接只指向通用列表。按已验证子任务 ID 定位。
- [medium] [defer] 外部核对范围显示设计按钮可见和子任务已派发仍不足以证明发布完成；补核终态与对应材料。

### 计划修订

保留正常入口、实际流式、原生会话续接、旧浏览器与 CLI 正式调用、TXT 独立路径和项目隔离。补有界同对话设计原文、缺失历史替代、旧素材数据入口、认证迟到回执身份、精确任务链接。已有独立功能严格按用户节奏保留本地提交，新增修复继续分小节验证和提交。


### 2026-12-11 — 第一轮修复及外部复查

- `5cca1b9` 核对角色绑定，`484f362` 保留重新配对后的原发送身份，`ee7fce5` 恢复独立 1 MiB 原文素材入口，`22f817e` 定位精确子任务，`5dbb708` 保存同一对话的设计前文，`24457d5` 支持确认未派发的缺失历史原消息恢复。
- 真实 Codex 经实际 Edge 在任务运行中显示正文。工作台 CLI 沿同一原生会话追问，Edge 读回两轮，重启隔离服务和切换项目通过。旧连接排队容量 5，独立接受 12 个正常规模连接时仅接纳 5 个。独立修复 `417d4e2` 后接纳 12 个，实际 Edge 连续刷新 8 次，未见脚本加载错误。 [真实网页与 CLI](../../logs/local01/verification/v8-project-chat-edge-7360491/edge-native-observations.json)
- 外部确认实际 Edge 的指代请求携带第二条既定创意；受控子任务已完成并在独立任务卡读到 `brief.md`。第一次夹具缺少原生资源，原子任务未派发；用正确夹具恢复同一任务后仅实际派发一次。 [设计与材料证据](../../logs/local01/verification/v8-project-chat-edge-7360491/controlled-edge-design-result.json)
- 受控 Edge 验证已确认原生历史缺失时只恢复原未派发消息，保留前一条回复与旧会话，新会话使用新 ID，刷新仍可读。外审确认恢复核心路径，同时发现还需为表单中的设计决定补回有界项目记忆。 [历史恢复](../../logs/local01/verification/v8-project-chat-edge-7360491/controlled-edge-history-result.json)
- 默认 OpenCode 的第二个目录项符合上游保留服务映像命名，实例 PID 已退出，进入网页前的单链接检查依然拒绝。上游独立 ZIP 是可核验的独立安装来源。已安装工作台仍指向固定程序。 [社区及本机核对](../../logs/local01/verification/v8-project-chat-edge-7360491/opencode-windows-community.md)

## Verification

**Commands:**
- Windows 正式服务的隔离测试覆盖矩阵四行。核对两次发送的 workspace/project/task/session 记录及切换/丢回执。节点脚本语法和 `git diff --check` 通过。
- 实际 Edge 从正式启动器进入当前项目聊天，看到实时答复，刷新恢复旧消息，追问沿同一线程，另一个项目无串话。真实和受控样本分别记录。

## Auto Run Result

Status: built

- 源码交付 `d10d6d178aaae63852bab1893f7828b98948d3db`。项目主界面的发送、时间线、自然语言预览、同会话续接、现有设计派工和原生历史替代均已建立。
- 网页由 `workbench/web/project-chat.js`、样式和工作台入口承接。会话、派发及恢复由 `project_chat.py`、`project_chat_context.py`、`project_chat_recovery.py`、`session_memory.py` 和现有原生执行器承接。旧素材保持独立。
- BMAD Quick 和外部第 6、7 阶段复核发现的上下文、历史替代、身份、重认证、原文保存与精确子任务均经修复。最终修补保留当前访谈的人可读已核验问题、答案、待决项和轮次，运行 7 项定向测试通过。最终修补前的组合有 9 项 Python、9 项浏览器脚本通过。另有 13 项 Windows 服务测试通过。扩展旧用例的已知基线失败未用于证明本次结果。
- 实机 Edge 与现有 Codex 完成两轮原生流式／正式 CLI 续接。受控 Edge 验证设计派工和最终简报、原生历史缺失的原消息恢复。完整验收定义与实测写入同目录的 [集中审核](review-log.md#e01e02-项目内在线创作对话)。
- 残余边界为默认 OpenCode 尚缺安装恢复后的真实网页正向样本，正式 H1 使用创作者真实材料，保持既有验收要求。用户正在测试的两套本机服务保留会话，最新提交在隔离服务验收。
- Follow-up review recommended: false. 当前复核发现已修复，外部安装阻塞和人工验收不属于新的实现回归。
