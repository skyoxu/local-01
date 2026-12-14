---
title: '从一版 GDD 匹配可交付组合'
type: feature
ticket: '1'
created: '2026-12-14'
status: done
baseline_revision: '8dbac5c93c83af97b215df464073f96fb1448c9f'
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

**Traces:** E11-REQ-01, E11-REQ-02, E11-REQ-03, E11-REQ-04, E11-REQ-05, E11-REQ-06, E11-REQ-07, INV-1, INV-5, INV-11, INV-15, INV-16, INV-17, OKR-5, OKR-6

**Problem:** 缺少以一份 GDD 为根的交付选择，旧资格和目录不足以保证完整、同组和不跨树。

**Approach:** 项目服务按真实发布、血缘和证据生成交付树。持久化显式选择、代次和局部失效，提供本地资格。摘要、进度、主对话、交付 @ 和直接请求共同消费这份判断，供 11.2–4 复用。

## Boundaries & Constraints

**Always:** INV-1, INV-5, INV-11, INV-15, INV-16, INV-17。遵守[上层边界](../epic-delivery.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 禁止靠最新时间、同名、同简报或旧 review 判定资格。不可自动替换失效选择、生成、触发模型、预审、H1、出包或以不采纳支柱建议阻断。保留历史回读与旧 TXT 核验，旧入口不得绕开新资格。仅隔离样本，不触碰真实账户、资料与外部系统。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E11-REQ-01、E11-REQ-02、E11-REQ-03、E11-REQ-04 | 正向回读 | 两份同名 GDD 共用简报，分别有正文充足、缺独立 UX 文件两种情况 | 只见选定树，保留有效选择，多候选先问。正文两项充分且未选 UX 时不受残缺候选阻断。 | 核对前后状态和错误反馈 |
| E11-REQ-05、E11-REQ-06 | 反例与状态前后对照 | 启用叙事未完成、已选 UX 错组或缺件、必需机制缺失 | 准确报错并锁预审，不能借另一版。明确取消选组后重新核对，不强制采纳支柱建议。 | 核对前后状态和错误反馈 |
| E11-REQ-01、E11-REQ-02、E11-REQ-03 | 入口与记录对照 | 两版同名 GDD 复用简报，保留树内有效选择，分别测唯一、多组、已选失效、错根和缺来源。 | 浏览、搜索和替补只在本树。唯一匹配可填，多候选先选。已选失效逐项解释预期、实际和补齐入口，不替换、不静默生成。 | 核对前后状态和错误反馈 |
| E11-REQ-04、E11-REQ-05 | 边界结果核对 | 正文充分且未选残缺 UX，已选后缺件或错组，明确取消并重验，再测试正文不足与合格双件。 | 首种可预审，第二种阻断，取消需重核正文。采用的 DESIGN.md 与 EXPERIENCE.md 同组同版，两项证据合计充分。研究仅对实际所用材料核验。 | 核对前后状态和错误反馈 |
| E11-REQ-07 | 对照真实选择与关联清单 | 选根后在搜索、替补以及交付阶段的 @ 输入查看共用来源，再换根。 | 各入口跨树候选数为零。无效引用被拒，合法引用前后已选成员一致。切换根只按新树重算资格。 | 核对前后状态和错误反馈 |
| E11-REQ-01、E11-REQ-06 | ROUTE-01 连续路径与任务计数 | 在 8.1 原主会话中依次查看缺项、选择材料、补齐最后一个必需项，再询问下一步。 | 先提示实际缺口，满足条件后指向摘要的手动预审。只完成选材和引导，不触发预审、签认或导出。 | 核对前后状态和错误反馈 |
| INV-1, INV-5, INV-11, INV-15, INV-16, INV-17, OKR-5, OKR-6 | 范围与计量 | 错误项目、过期、重复和重连 | 身份、来源和操作一致，回读无额外派工 | 越界拒绝，原件不变 |

</frozen-after-approval>

## Code Map

- workbench/artifact_revisions.py history、artifact_lineage.py _selection/_check_link、design_drafts.py brief_lineage、artifact_mentions.py tree。inspect 的项目候选不能直接作交付树。核对真实发布、来源关系、修订、成组及有效复用，不沿共享上游找到兄弟树。
- handoff_review.py project_review、handoff_evidence.py composition 与规则、design_portfolio.py bound_evidence 和方向检查、project_options.choices、artifact_catalog._group、支柱回执。初稿 ready 与旧组合就绪不等于新版资格。旧 _recover_selection 可能丢掉错误选择。
- workbench/execution.py EXECUTION_ROUTES、execution_runtime.py、service.py 与现有操作人检查。artifact_mentions.delivery、purpose/eligible/query、mention_bindings.bind/_read、web/conversation-dispatch.js 联动。不信任浏览器提供的成员。
- workbench-ui/src/live/Studio.tsx Summary、web/project-list.js bindProjectProgress/projectProgress、project-chat-guide.js 及实际摘要/目录。按现有 UI 构建规则更新生成资源，沿用 12px 紧凑三列。测试复用 HandoffCombinationFixture、EvidenceService、artifact_mentions_edge 等。

## Tasks & Acceptance

**Execution:**
- [x] 实现 workbench/delivery_match.py 或同职责模块的树、选材和局部资格。真实路径覆盖已有发布版与导入原文、明确复用、已引用研究、启用叙事及有效机制、支柱完成状态。匹配无模型。校验正文两方向、UX 完整同组与取消重核，给出缺项位置、期望、实际和补齐入口。
- [x] 按现有事务和权限接入查询、切根、选择、取消与一键匹配。核对过期双窗口、选后缺件、换根和重复，守住观察模式及失效选择。保留可供 11.2 复用的确定组合与校验边界。
- [x] 在正式工作台摘要接通树、搜索与选择、可见但分步解锁的交付动作。返回目录才能看其他树。交付 @ 仅限当前树，发送后成员不变。主会话按真实缺口引导到手动预审。进度不把齐件当作已通过预审。11.2 负责发起正式预审，11.3/4 负责签认及导出，在这些入口接通前绝不使用旧路径提前放行。
- [x] 添加 workbench/tests/test_delivery_match.py、delivery-match.test.cjs、delivery_match_edge.py 等对应矩阵测试。真实配对 Edge 和隔离项目覆盖同名多版、换根选材与 @、缺件转就绪、明确取消、原主会话下一步和零多余派工。记录来源与候选比对、实际计数、未验证部分。

**Acceptance Criteria:**

- **E11-REQ-01 — 锁定根.** WHEN the operator chooses a GDD, the service shall restrict browsing and matching to that root’s verified materials.
- **E11-REQ-02 — 匹配.** WHEN matching a tree, the service shall retain valid explicit choices before filling uniquely determined required items.
- **E11-REQ-03 — 歧义.** IF multiple eligible versions remain, THEN the workbench shall request a choice within that tree.
- **E11-REQ-04 — 正文充分.** WHEN both directions are documented without selected UX files, the service shall ignore incomplete unselected UX candidates.
- **E11-REQ-05 — 成组校验.** IF selected UX files are incomplete or mismatched, THEN the service shall block preflight until correction or explicit deselection and revalidation.
- **E11-REQ-06 — 资格.** IF a required or enabled stage remains incomplete, THEN the service shall deny preflight with the precise missing evidence.
- **E11-REQ-07 (OKR-5) — 选材计量.** WHEN matching finishes, the verifier shall compare every displayed candidate against the approved source graph.

另逐行核查[原票反例与计量](story-match.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- 0fc83de 来源树、资格与缺项。2a7c950 事务、代次与交付引用。1e2a6e0 正式 Studio 及进度和原会话引导，b65151f 配对 Edge，d3206d8 研究、叙事与原件，3318ff1 跨窗口引用守卫。37 项服务和 30 项网页通过。矩阵分别由 DeliveryTests、DeliveryServiceTests、来源附加测试、原会话与 Edge 覆盖。两树同名稿与菜单逐一比较，跨树及额外派工为零。真实 Edge、HTTP、数据库，隔离样本及受控适配器。未做真实预审或 H1，正式操作后续票据另验。见 [11.1-accept-service-3318ff1.json](../../../../../logs/local01/workflow-build/checks/11.1-accept-service-3318ff1.json)、[11.1-accept-web-3318ff1.json](../../../../../logs/local01/workflow-build/checks/11.1-accept-web-3318ff1.json)、[11.1-delivery-edge-53872b3f901847398bc85c0e7af7846d.json](../../../../../logs/local01/workflow-build/checks/11.1-delivery-edge-53872b3f901847398bc85c0e7af7846d.json)

- 六项复验。cd54725 旧准备和确认只读历史，4cd156b 父稿后加复用不改变子稿，6e4d3b4 实际分支收到已选简报正文，4d540b8 未选备选异常不阻断，b7fbe98 关闭摘要仍可问下一步，3ee0f5a 首次缺件定位及明确补齐。正式发送仍须手动。补齐入口实测到填入，发送绑定由定向测试核对。54 项服务和 31 项网页通过，后续无 Python 变化。[11.1-reviewed-service-3ee0f5a.json](../../../../../logs/local01/workflow-build/checks/11.1-reviewed-service-3ee0f5a.json)、[11.1-reviewed-web-3ee0f5a.json](../../../../../logs/local01/workflow-build/checks/11.1-reviewed-web-3ee0f5a.json)
- 两次 Edge 失败分别保留于 [过早读取](../../../../../logs/local01/workflow-build/checks/11.1-reviewed-delivery_match-3ee0f5a.log)、[发送未响应](../../../../../logs/local01/workflow-build/checks/11.1-ready-delivery_match-d2412d0.log)。d2412d0 等待操作身份初始化完成再断言，82b1ada 修复历史轮询误挡交付查询，普通派工限制保留。独立复核 65 项网页、配对 Edge 通过，隔离样本和受控适配器，选材与引导额外派工、模型、预审、签认均零。无延期。[11.1-final-web-82b1ada.json](../../../../../logs/local01/workflow-build/checks/11.1-final-web-82b1ada.json)、[11.1-delivery-edge-5130ad7a67964236adf4982d79a3c8df.json](../../../../../logs/local01/workflow-build/checks/11.1-delivery-edge-5130ad7a67964236adf4982d79a3c8df.json)

## Plan Change Log

## Review Triage Log

3318ff1，Quick 共 6 项。核读旧写入口、祖先引用、分支绑定、挂载点与 UX 候选。高 3、中 3，均为 patch。

1. high。零代次尚可创建旧准备记录。现有真实确认另有本人限制，保留历史只读，不能信任旧资格。
2. high。父稿后加复用可污染子稿，按保存时的已证实关系核对。
3. high。第二份简报选择与实际分支输入不一致，补件无效。
4. medium。未采用的失效备选简报不能阻断已选且有效的组合。
5. medium。收起摘要重开后，下一步须从服务恢复，不得误派工。
6. medium。首次匹配的残缺 UX 须指明缺件、位置和可用补齐入口。

## Design Notes

按 story-match.md 的所有行和反例，重要边界单独验证。小节测试随实现一起提交。保持既有安全策略、只读观察与权限，约束旧直接请求不能签不合格的新组合，历史签认只读。不得用模拟代替真实 H1。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_delivery_match workbench.tests.test_artifact_mentions workbench.tests.test_handoff_combination workbench.tests.test_studio_workflow` 服务与关联回归。
- `node --test --test-concurrency=1 workbench/tests/delivery-match.test.cjs workbench/tests/conversation-progress.test.cjs workbench/tests/guide.test.cjs` 交付及相邻引导。
- `python -m workbench.tests.delivery_match_edge` 正式工作台配对，合成材料。
