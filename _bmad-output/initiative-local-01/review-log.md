# Local 01 阶段审核记录

## 来源及基线

- 资料库原稿 `local-01-design-prd-v0.1.md`，版本 8，105729 字节，625 行。本次通过 Library 完整分段读取，包含 §6.3.1。
- Windows 克隆基线 `8cc609834f389f2356542fb8d83bf5f9368c6235`，本地分支 `local-01`。AGENTS 适配 `a6cc3ce`。
- BMAD v7.2.1 `5b9138e610fb5f9d16e302b4be3f5f031f440864`，Core Tools 12 和 Method 14 项全局 Codex 技能。仓库 setup 选单仓库、无已有工作台设计系统。
- GDS v0.7.2 `2486f5f5f3b8870baa6cee4615a870c0330f441c`，安装 7 个入口和 99 个工作流文件，另外通过 Codex 全局技能目录的逐文件 SHA-256 比对，源归档 SHA-256 为 `dc694f2df0c30e0f370d0637f524f5120b1faad45bba33e02a82323f2c230ff0`。

## 外部审核 A

| 阶段 | 核对对象 | 结论与处理 |
| --- | --- | --- |
| 1 原稿 | Library v8 全文、用户最新权限和签认要求、模板静态基线 | 可进 PRD。§5.1 全权限示例和不降低控制冲突，按用户最新约束处理。核对 D1 输入解析、D3 文本规则、旧 GDS 入口与现有持久审查；产品运行仍待测 |
| 2 PRD 初审 | 草稿 SHA-256 `e18716fbdfabcedeb93d3ab7edddf4d6caf4fa08268f621bad0321d4ca776ec2`、原稿和本地规范 | P1 两处：补 H1 审阅资格及提交时的修订一致性，补主 Agent 仅派工及 GDS／回报执行边界。P2：补外部宿主三项入口及历史失效回退 |
| 2 PRD 修订复核 | `prd-local-01/prd-local-01.md` 的 INV-2、INV-4、INV-7、INV-10、接口与 E04 | 修订已覆盖上述问题，详细分层行为、失败场景和校准要求交 SPEC。结论只支持进入 SPEC |

## BMAD review

同一 PRD 草稿使用 `bmad-review` 的 adversarial、edge-case-hunter、structure 和 prose 文档视角。将核心资格、原会话历史缺失、日志复述、任务归属不明和完整 GDS 宿主边界保存在 PRD。关联修订失效、不同请求复用 ID、跨重启及校准样本的具体输入输出继续派生到 SPEC。保留能力矩阵和 Epic 的依赖，调整首次 H1 释义、验收度量范围和来源位置。

PRD 走 `bmad-agent-pm` 与 `bmad-facilitate` 的 initiative `prd` 模板，`list_templates.py` 返回模板 1.5.0。BMAD `spec_lint.py` 检查 PRD。阶段审核没有执行产品验收。

## SPEC 与 Architecture 审核

| 阶段 | 审核依据 | 发现与处理 |
| --- | --- | --- |
| 3 SPEC，外部 A | SPEC `38c4fa329cf4`、验收契约 `0491f0ea1959`、原稿与 PRD | P1 原生指定会话续接、不同客户端重复签认；P2 提取失效粒度、公共表单身份、恢复分支、相对交付。已回填 |
| 3 SPEC，BMAD | adversarial 与 edge-case-hunter 两个视角 | 补单任务技能范围、项目绑定、有效 H1 的原子比较、固定格式结果、缺失证据分支、有效材料相对路径及复用准入 |
| 4 Architecture，外部 A | Architecture 候选 `732e5ae537c2`，PRD/SPEC/契约及 ADR | P1 区分创作者与执行器的签认权限；P2 并发启动所有权、单一写入方和可用的主助手字段。已纳入 AD-1 至 AD-5 |
| 4 Architecture，BMAD | edge-case-hunter 与 structure | 明确未确认的派工不补发、同一工作区的启动和权限边界，包须完整后发布，接收方核对相对材料。图及契约绑定更新 |

SPEC 使用 Sofia 的 `SPEC`，Architecture 使用 Winston 和 Facilitate 的 `arch-spine` 1.0.0。架构用于工作台工程的跨 Epic 运行边界，创作端不提供 GDS 技术架构。PRD 与 SPEC 适用的 BMAD lint 运行均为零，验收契约保留 63 个唯一 EARS 要求标识。文档审核未执行产品验收。

## 规划和首个验证切片

外部审核 A 第 5 阶段按当前 BMAD TICKETS 的票据树核对。整体面向五个 Epic。首个 E01 的 13 项要求和 2 个度量均有归属，Story 1.1 的 Build 计划引用和 ID 齐全。后续四 Epic 保留薄票据，按各自启用顺序细化。历史原稿和 §6.3.1 的复用仍绑定验收契约。

初次`tickets.py trace` 发现 OKR 映射未覆盖，两个已有验证在 `5b38930` 绑定到 E01-REQ-06 和 E01-REQ-13。复跑 `tickets.py trace` 返回 `clean=true`。严格 `spec_lint.py` 检查 E01 的 4 份文档，零发现。

外部审核 A 第 6 阶段的项目索引子切片锁定 `b3eaa057f5a1bc2f15b47c8976f6ac0b3268d339`。发现两个 P2，SQLite 初始化中断误报就绪，另有一个异常项目可截断整个扫描。修复 `c5c28d8` 核对已落盘项目记录、单项目报告错误，Windows 项目索引测试 9/9 通过。该证据覆盖扫描、新建、打开、恢复和错误处理的 Python 项目索引，回环服务和浏览器由各自入口另验。

环境曾断连，按原环境 ID 重新严格连接。已验明索引及规划提交落盘，断连时的服务文件保留在工作树。服务、CLI、真人 H1 的验收结论须来自后续实际验证。

## E02 双执行器基线实测

- OpenCode v2.5.0 的 Windows x64 官方 npm 包仅装在本仓库忽略目录。npm 供应包 SRI 为 `sha512-V7BWOC6XU0GtpMAhSQSYjDpnPCkFAw1NtdYwmgY8RPxYRNfhDW9sLMnaHeIkUqZSgI9E+81+0Hsw2zAY/QCcog==`。[官方 API](https://opencode.ai/docs/build/api)
- 独立目录 `logs/local01/verification/opencode-api-shfdbye6` 通过真实 `opencode serve --hostname 127.0.0.1 --port 0` 测试。Basic 鉴权前 `GET /api/info` 返回 401，鉴权后返回 200。两次 `POST /api/session` 均返回 200，实际封装是 `data.id`。两 ID 不同，按明确 ID 读取结果一致。另一个干净目录的 `/api/model/default` 返回空，`/api/model` 可用项为 0。模型调用及工作台实际派工尚待验证。
- Codex CLI 0.173.0 使用虚构游戏标题做只读测试，见 `logs/local01/verification/codex-resume-dl5w9kag` 的两个 JSONL。测试以 `codex exec --sandbox read-only --disable shell_tool --skip-git-repo-check --json` 新开会话，再以 `codex exec --sandbox read-only resume --disable shell_tool --skip-git-repo-check --json <明确线程 ID>` 恢复。两次均退出 0，原生 ID 和记忆中的标题一致。测试仅覆盖原生 CLI，工作台 API/UI、主子投影和完整 GDS 宿主隔离尚待验证。
- 原稿列出的三个 [A2Z 固定样本](https://huggingface.co/datasets/KRAFTON/A2Z-GameSpec-Bench/tree/74343b5fa8522b4167a355bedbe8c004cb7450e2) 和 MIT 许可已保存到忽略目录。确认 `safe_dial` 规则锚点 M1、41 条来源要求，`siege_deck_2d` 的 MOD-06 在 427、794、1230 行出现。该检查只验证校准输入，未运行产品抽取或 G1–G4。

## 待批准的后续 Epic

- E02–E05 共十条 Story 草稿。BMAD 跟踪 50 项要求、各 Epic 的度量和依赖。E02 的自动审批拒绝设置 `refined: true`，因为当前 BMAD 模板要求需求和验收条件已获正式批准。后续草稿保留 `refined: false`，H1 保留人工环节。
- 草稿以原 PRD/EARS、当前工作台代码、验收契约和 Architecture Spine 为依据。直接依赖用准确 Story ID，传递链由上游依赖表达。

## E01 实施与复验

- 外部 A 第 6 阶段核对从项目索引、回环服务与真实 CLI，到浏览器项目确认、聊天与 TXT。BMAD Quick 分别检查启动 Story 和输入 Story。项目根、迟到扫描及票据确认修复后，以实际 Edge 复跑端口回退、两次配对复用、关页保留服务、切根与同名隔离。输入复验覆盖 22 个 Windows 测试、真实 Edge 原件及来源位置、收据丢失和同基差异。实际证据保存在对应 Story 计划。
- 外部 A 第 7 阶段的部分证据已记录。CLI 与隔离实际 Edge 身份及文本场景可复查。Windows 资源管理器物理双击、系统 Retry 按钮、E02–E05 产品入口及人签 H1 尚无完成依据。
- Codex 的 `debug prompt-input` 实测中，`--enable skip_host_skill_discovery --disable skill_search` 下仍可见模板的范围外 GDS 名称。E02 必须另行验证运行时发现边界，不能以这些参数作为隔离证据。GDS 七项全局文件的原生 customization resolver 分别退出 0。

- 在同一真实 Codex 版本使用单次 `-c skills.config`，沿用当前用户规则并追加 32 项范围外 GDS 路径的禁用规则。 `debug prompt-input` 退出 0，只报告七项允许的 GDS 名称。另测 `skills.include_instructions=false` 与禁用技能检索时，模型输入不包含各组 GDS 名称。此证据限原生模型输入，应用实际直调、嵌套调用、运行权限及回报隔离还需走 E02。 [Codex 技能配置](https://learn.chatgpt.com/docs/build-skills#enable-or-disable-local-codex-skills)


## E02.1 实施与复验

- 主会话确认 E02 实施范围。BMAD 签认字段只表示可以实施，见 `a16b8fe`。三个产品小节分别为 `6f69b3f`、`8b2e79c`、`b5dde12`。
- BMAD Quick 核对 9 条结果，外部 A 第 6 阶段依据实际工作台收件者及项目隔离证据复核。校正迟到选择、历史回执、无回执续接和畸形回包。详见 [E02.1 计划](tickets/epic-execution/tickets/story-executors-plan.md)。
- 36 项 Windows 测试通过。真实 Edge 从工作台启动，普通 CLI 续接相同 Codex 0.173.0 原生线程，两次退出 0。两个已标明零价格的 OpenCode 测试和工作台实际运行均返回 `provider.free-limit` 429。原生目录加载后有 13 项模型记录，替代启动初期的空目录观测。没有可验收的 OpenCode 生成结果。 [OpenCode 免费模型说明](https://opencode.ai/docs/console/models/#free-models)
- 原生 OpenCode 策略测试在完整模板环境只登记七项 GDS，七个资料路径均匹配固定版本，范围外读取返回 404。证据 `logs/local01/verification/opencode-v2.5.0-gds-native-scope.json`。该预检没有执行模型工作流。 [OpenCode 策略文档](https://opencode.ai/docs/policies/#mcp-servers-skills-and-plugins)

## E02.2 实施、复核与验收范围

- 以本机 `225bdfa23222a100f2f4a53c6cacf309f6c9bfae` 代码候选和 [Story 2.2 实施计划](tickets/epic-execution/tickets/story-gds-design-plan.md) 为准。Story 2.2 从 `905495c` 起保留 28 次独立本地验证提交。第四轮复核的三个修补分别记录在 `171e384`、`b0e78fa`、`225bdfa`。
- 外部 A 第 6 阶段复核了原始权限、来源、队列、提交及浏览器路径。已确认接通 GDS 原件逐字出处、具名共享适配、同页来源、历史分页和真实主助手。第 7 阶段以实际 Edge、CLI、Codex 和 OpenCode 回执为依据，保持部分验收。BMAD Quick 的四轮判定与修补单独保存在 Story 计划。
- 在干净夹具与完整模板技能宿主核对七项。三项直调与四项共享适配通过真实 Codex 入口运行，实测完整 GDD 校验 18 项、引导及 Express 原线程续接、历史 PRD、UX 双文件、脑暴四步、叙事十一步和公开研究六步。合成夹具仅证明页面显示、出站绑定、容量和状态转换，未替代原生模型终态。
- 公开研究真实最终稿的 58 个网址都属于同任务缓存搜索结果，首末确认阶段无搜索。后续仅测试修正后的技术趋势阶段及由历史真实回执重放验证的规范终稿进度。详见 [六步原生研究](../../logs/local01/verification/story-gds-staged-public-research-2tpjn49c/result.json) 与 [最后结构修补](../../logs/local01/verification/story-gds-technical-shape-tg0nzqzo/result.json)。
- 最终 Windows 全量回归 79 项通过，四个网页脚本语法和 Git 差异检查通过，原生 BMAD 追踪 63 项且五个 Epic 均干净。两套执行器的凭据、计费与系统控制保持现有配置。OpenCode HTTP 429 的正向缺口仍在，实际 Edge 与 CLI 证据不覆盖 Explorer 实体双击和 Retry。现有用户 H1 资格和实际所见修订仍是签认依据。 [Windows 回归](../../logs/local01/verification/e02-workbench-225bdfa-tests.txt) · [BMAD 追踪](../../logs/local01/verification/bmad-ticket-trace-225bdfa.json)
## E03–E05 实施批准

- 主会话按用户委托确认了 E03–E05 的三个 Epic 及八条 Story。核对清洁基线 `3a84e90`。经 BMAD 核对依赖后，从 E03.1 开始分小节实施和验证。
- 本次授权包含 E05.2 本地实现及非签认验证。创作者查看实际有效修订后自行作出 H1 决定。Explorer 实体双击及 Retry、OpenCode 原生正向结果仍单独记账。

## E03.1 实施、原生验证与复核

- BMAD Build Auto 使用 full 与 Quick。需求、修补和把关逐项保存在 [E03.1 计划](tickets/epic-design-review/tickets/story-mechanics-plan.md)。原文 v8 §2.6、§4、§6.3.1 经 SHA-256 校验。机制提取采用原稿指定的 LangExtract 示例和原文对齐方法，工作台沿用原执行器。A2Z 的固定原件用于核对出处。 [LangExtract 示例](https://github.com/google/langextract/blob/0c2cd083f42a4ea5a38fdf6b135eca5e405cc271/skills/langextract-usage/examples/relationship_extraction.py) · [A2Z 附录 B.2](https://arxiv.org/html/2609.39564v1#A2.SS2)
- 本地候选为 `dc7c0dfd921a8a279301bb17a6a816c9b75b6f46`。从 `8b12412` 起各小节分别验证、提交。真实 Codex 从 CLI 核对固定 A2Z 的 M1 第 82 行四条原文，并在实际 Edge 验证中文独立四段归组、同一容量、待决溢出与原文跳转。 [原生回执](../../logs/local01/verification/story-mechanics-native-BAlDD2/result.json)
- 真实活动覆盖接受修订、标题和容量、正文和表格同时变化、整段撤回、只读历史、迟到处置和同操作重交。最后三个修补分别在 `ec6e92e`、`dff6f1f` 和 `dc7c0df` 通过针对性测试，Windows 最终 127 项复跑通过，JS 语法与 Git 差异检查通过。 [待核对修订](../../logs/local01/verification/story-mechanics-browser-replay-dQQozq/scoped-pending-recheck.json) · [同时改动](../../logs/local01/verification/story-mechanics-browser-replay-dQQozq/simultaneous-focused-edit.json) · [历史待核对](../../logs/local01/verification/story-mechanics-browser-replay-dQQozq/historical-pending-edge.json) · [Windows 回归](../../logs/local01/verification/e03-mechanics-dc7c0df-tests.txt)
- 外部 A 第 6 阶段复核最后三笔修补路径、运行日志与先前原生证据。第 7 阶段支持 Codex CLI 和 Edge 范围的后续交接。OpenCode 正向、Explorer 双击与 Retry、创作者 H1 的独立验收待补。

## E03.2 实施与复核

- E03.2 用 BMAD Build Auto full 与 Quick 实施。 [实施计划与复核](tickets/epic-design-review/tickets/story-pillars-plan.md) 已保留原版意图归档校验值，并提供中文等义归档。首次三个小节分别为 `678e059`、`763a999`、`542e0fb`，最终代码候选 `de68db8c5ec75a582b5607002e452ae61be23e38`。
- 真实 Codex、Edge 和 CLI 验证六类审阅、具体方案采纳、原文定位、四种处置中的实际保留张力和幂等重放，旧稿刷新故障与恢复也有日记。 [审阅](../../logs/local01/verification/story-pillars-body-native-ujRIGy/result.json) · [刷新与重放](../../logs/local01/verification/story-pillars-body-native-ujRIGy/revision-refresh-result.json)
- 真实 Edge 和 CLI 核对所选 GDD 视觉说明与 E02 已授权生成的原生 UX 文件对。对新版测试 GDD 新发 GDS UX 生成的调用被自动审批拒绝，原因是额外生成和传输授权不足，调用未执行。外部 A 第 6 阶段复核修补通过，第 7 阶段支持已实测路径交接。Windows 全量 160 项、脚本语法和 Git 差异检查通过。 [视觉与原件](../../logs/local01/verification/story-pillars-visual-classification-uVxuAb/visual-classification-result.json) · [Windows 全量回归](../../logs/local01/verification/e03-pillars-de68db8-tests.txt)

## E03.3 实施与核验

- E03.3 的 G1 原文结构、G2 权威值、G3 有序行为和 G4 数值结算均从同一选定稿件定位证据。结果保留项目和修订身份、出处及历史。每个独立小节与复核修补均单独提交。最后代码候选为 `04ebf16e5267ba4deedae76dc936698f58792cac`。 [BMAD 实施与判定](tickets/epic-design-review/tickets/story-rule-checks-plan.md)
- 外部 A 第 6 阶段复核了 Apache-2.0 复用、原文结构校验、真实附件、DBT 权威、有序分支和老记录。最后一项 P2 为有效转义锚点误报，在 `04ebf16` 修复并通过独立定向复核。第 7 阶段覆盖实机 CLI、Windows Edge 158、修订后由 4/4 更新为 3/4、G2 证据保留、历史重放、项目隔离、中文 10／9／3 算例和 A2Z MOD-06 的实际 SU4 分支。最终 Windows 回归 205 项通过。 [主路径与 A2Z](../../logs/local01/verification/story-rule-checks-final-LUjkft/result.json) · [锚点定向验证](../../logs/local01/verification/rule-check-anchor-NUoMXg/result.json) · [Windows 回归](../../logs/local01/verification/e03-rule-checks-04ebf16-tests.txt) · [BMAD 追踪](../../logs/local01/verification/bmad-ticket-trace-04ebf16.json)
- G3 的区间遮挡证明限定在能够复算的一维可验证区间。来源不足时对应检查保持待查。A2Z 样本的 SU4 个案通过，剩余数值场景仍待核对。Explorer 实体双击及 Retry、OpenCode 原生正向与创作者 H1 仍分别待验。

## OpenCode 桌面登录与 Local 01 隔离状态

- 创作者已在 Windows 桌面默认配置完成 ChatGPT 登录，原生认证列表显示 OpenAI。这次核对只读取本机安装元数据、Local 01 路径策略及四个 E02 隔离验证配置的 OpenAI 活跃标记。四个配置均无该标记。未查询桌面数据库或输出账户内容、令牌与凭据。原生 `auth list` 的实际调用未执行，版本及帮助预检在只读沙箱内因默认日志路径不可写停止。未修改代码、认证配置、计费或工作台任务，也未发模型请求。
- 当前 OpenCode 2.5.0 按任务设置独立用户目录和四个 XDG 路径。官方文档描述 ChatGPT 的原生 OAuth 流程、原生 SQLite 存储、认证导入和导出。这里没有找到适用于现有隔离约束的桌面登录透明接入。后续最小接入为先确定一个授权验收任务的专用配置，由创作者在该配置单独完成原生 ChatGPT 登录，再核对 OpenAI 模型及 Edge 发起的原生会话能由 CLI 续接。保留现有七项 GDS 白名单、项目与任务隔离和权限。需等单独授权再进行接入或发请求。 [OpenCode 认证与模型](https://opencode.ai/docs/cli/providers/) · [OpenCode 原生命令](https://opencode.ai/docs/cli/commands/)

## E04.1 项目选择、实机验证与复核

- 以 [E04.1 计划与逐项判定](tickets/epic-recovery/tickets/story-options-plan.md) 和候选 `3e273c37d124b31b2cccb270aecba09f65738aab` 为准。显式开始或跳过、叙事建议、拒绝、重开、选项代次和迟到结果均走共同的项目事务。三段实施和后续修补分别验证、分别本地提交。
- 外部 A 第 6 阶段依据 Library 原稿 v8 §1.3、§4、§6.2 及当前代码复核全部前案；BMAD Quick 的逐条判定单独保留。实际 Edge 和 CLI 验证同机隔离、选项跨改稿重启保持、原文定位、迟到旧审阅历史、69 条决定分页、旧主题和原操作重放。末轮实际工作台核对 10 个明确标记的回放场景和同一行两个相隔 253 代码点的原句。 [首轮修补证据](../../logs/local01/verification/story-options-review-repairs-evidence.md) · [最后因果与指称](../../logs/local01/verification/story-options-review-continuation-T1jalp/result.json) · [最终双出处](../../logs/local01/verification/story-options-review-final-anchors-JYN2jR/result.json)
- Windows 独立完整回归 226 项及 JavaScript、Git 差异检查通过。第 7 阶段支持所见的本地状态、来源、回放和流程入口。实际研究进入工作流后返回可重试的搜索不可用。新增叙事字段尚缺该功能启用后的新原生模型回包。本轮模型请求为零。承接 E02 已存原生产物时保留其独立历史。 [Windows 回归](../../logs/local01/verification/story-options-root-3e273c3-tests.txt) · [BMAD 追踪](../../logs/local01/verification/bmad-ticket-trace-3e273c3.json)

## E04.2 定向访谈与跨入口恢复

- [E04.2 计划与复核](tickets/epic-recovery/tickets/story-interview-plan.md) 以最终代码 `074a4464922507d6768e6b151854ae7c7c9b2a47` 为依据。原稿 v8 §2.2、§4 和 §6.2 所示的手动入口、决策依赖、精确出处和上游分轮法已落实在本地。各功能及修补均分小节验证和本地提交。 [固定分轮方法](https://github.com/mattpocock/skills/blob/1fffdf0c54d934d4cde43044cdf7477ec5284dfd/skills/productivity/grilling/SKILL.md)
- 两路复核确认已知范围失配、同义重复、后台中断、结束空轮、隐式代签关联决定及混合证据缺口均已修正。实际 Edge 与 CLI 核对第二轮 4／6 后恢复剩 2，三轮 6／6／6，真实服务进程重启、附件变更后拒绝旧问题、可定位的历史与 108 条独立答复。串行复跑通过了并发夹具时出现的一次浏览器配对超时。 [最终访谈历史](../../logs/local01/verification/story-interview-c-WxDvSI/result.json) · [双入口证据缺口](../../logs/local01/verification/story-interview-followup2-IChgF5/result.json) · [重启](../../logs/local01/verification/story-interview-final-restart-rPVFBw/result.json)
- 独立 Windows 全量 258 项、JavaScript 语法和 Git 差异检查均通过。外部 A 第 7 阶段以实际零模型请求的本地回放认定所覆盖路径，真实原生访谈正向仍待补。OpenCode 原生正向、Explorer 实体双击与 Retry、正式创作者 H1 各自持有独立的验收边界。 [Windows 回归](../../logs/local01/verification/story-interview-root-074a446-tests.txt) · [BMAD 追踪](../../logs/local01/verification/bmad-ticket-trace-074a446.json)

## E04.3 恢复与实际入口

- Windows 后端独立回归在 `0daf127` 通过 293 项。A2 在已配对的 Edge 中实际关页、重开及服务换端口后恢复，同项目保留原操作并回放 218 条无重复记录。B2 在 Edge 验证定向停止，保留原检查点，邻任务继续。B2 小节为 `dcc3794`。 [Windows 回归](../../logs/local01/verification/recovery-root-0daf127.txt) · [A2 重开](../../logs/local01/verification/recovery-a-edge-manual/reopened-edge-evidence.json) · [A2 换端口](../../logs/local01/verification/recovery-a-edge-manual/new-port-edge-evidence.json) · [B2 停止](../../logs/local01/verification/recovery-a-edge-manual/b2-edge-stop-evidence.json)
- C2 原候选和基线 `dcc3794` 可凭本地 Git 保存点 `21e7bb2b350eaa4a1a1471022164f9d1a691f5ed` 对照。两个隔离请求都记录为写入结果待核对。目标配对界面应分别显示找回原回执，以及仍待核对的预期与实测摘要。Computer Use 看到的是旧 `Recovery Harbor`，其服务连接失败。`Recovery Ledger` 的实际界面和双路径结果仍待核对。 [C2 状态](../../logs/local01/verification/recovery-remaining-edge/c2-pending-edge.json)
- D2 `5229dd7` 将迟到内容保留在原任务历史。E2 `035f1d4`、`0131b72`、`e7f6123` 展示原生会话缺失的确切状态、保留检查点，并让替换请求等候原操作的权威回执。独立 Node 覆盖两种请求丢响应与后台轮询顺序、跨项目迟到和原内容展示。D2/E2 的真实 Edge 及真实原生替换保留待验。 [D2 与 E2 验证](../../logs/local01/verification/recovery-remaining-edge/e2-poll-repair-result.txt)

## E05.1 人审、退回与非核心延期

- 对账沿用 Library 原稿 v8 的 §3 和 §4。`c03b2cb`、`8e73d3e`、`849ead6` 聚合确切 GDD 与附件、规则层证据、机制范围和依赖、支柱采纳、视觉反馈及相对最近确认的变化。独立 Windows 各阶段分别通过 24、18、19 项。BMAD Quick 和外审修复了所选证据不符、占位内容、传递依赖和旧版来源重绑。 [原件与规则](../../logs/local01/verification/e05.1-gdd-rule-evidence-repair.txt) · [组合](../../logs/local01/verification/e05.1-design-combination-final.txt) · [修订对比](../../logs/local01/verification/e05-1-review-comparison-final-independent.txt)
- 本地阶段 `0a5e0c3`、`9acd5f7`、`033374b`、`dfb48b8`、`758f141` 分别保留作者退回、独立或关联延期、旧来源连续性、有效长理由和原文段落身份。独立回归覆盖 15 项决定场景。段落与规则组合另有 30 项，含相同原句多处出现、标题移位及适用数量证据的复查范围。 [决定](../../logs/local01/verification/e05-1-review-decisions-final-independent.txt) · [段落](../../logs/local01/verification/e05-1-review-passage-final-independent.txt)
- 配对工作台代码 `aaa3d43`、`e1df412`、`2613e39`、`3c1ed9a` 提供可见的审阅、退回和延期。末次 BMAD 及阶段 6 外审修正同修订变化、迟到原回执、同源重开及失效目标。独立通过 15 项 Node 和 4 项 Windows 认证回环。阶段 7 保留真实 Edge 和创作者操作待验。 [网页审阅计划](tickets/epic-handoff/tickets/story-review-edge-plan.md) · [独立验证](../../logs/local01/verification/e05-1-edge-review-repair-independent.txt)

## E05.2 签认、重导和独立接收

- E05-REQ-05 至 E05-REQ-07 由 `bc574e4`、`5543d7b`、`040bd1c` 连通确切所见准备、事务内资格复查、附件与目录锁定、冻结原文及只读原操作回执。独立 Windows 事务回归 26 项。 [签认事务计划](tickets/epic-handoff/tickets/story-confirm-transaction-plan.md) · [独立事务验证](../../logs/local01/verification/e05-2-handoff-confirm-final-independent.txt)
- E05-REQ-08 至 E05-REQ-10 由 `a6863c0`、`1fd2039`、`ec921cd`、`1577c83`、`dba6b79` 支持历史 H1 稳定重导、只凭 ZIP 和读者入口定位来源及决定、原相对路径碰撞处理和可定位缺件。作者进入 v4 草稿并确认后，在 Windows 夹具中仍可导出与前次字节相同的 v3。原相对链接通过 `inspect-handoff` 定位实际归档成员，根 Markdown 原文继续保留。 [冻结包计划和双路复核](tickets/epic-handoff/tickets/story-confirm-package-plan.md)
- 配对入口 `a46d3ee`、`1ade5df` 及复核至 `f329ba8`。阶段 6 与 BMAD 独立记录了所见快照、迟到冲突、原操作别名和持久恢复、不同编码的原件、历史 ZIP 的项目／确认／内容身份与浏览器脚本接入。阶段 7 的全量 Windows 自动回归通过 364 项，最后网页代码另有 36 项 Node 检查和 12 项配对 Windows 定向复验。 [网页签认计划和双路复核](tickets/epic-handoff/tickets/story-confirm-edge-plan.md) · [全量 Windows 自动回归](../../logs/local01/verification/local01-v8-final-windows-unittest.txt) · [最终 Node](../../logs/local01/verification/local01-v8-final-node.txt) · [最终配对 Windows](../../logs/local01/verification/local01-v8-final-paired-windows.txt)
- Computer Use 再次列出旧工作台标签，仍未见 `Recovery Ledger`，旧标签调试器未连接。C2、D2、E2 的实际浏览器验证、E05 的实际审阅和下载、创作者 H1、E02 的 Explorer 双击／Retry 及 OpenCode 隔离配置正向结果仍待验。原稿 v8 为本轮验收依据。BMAD 跟踪 5 个 Epic 的 63 项无未关联要求。 [BMAD 跟踪](../../logs/local01/verification/bmad-ticket-trace-e05-v8.json) · [v8 与 v9 范围对账](../../logs/local01/verification/local01-library-v8-v9-h1-delta.md)

## Windows 启动器双击与 Retry 补验

- 在 chatgptPC 的 Windows 资源管理器实际双击调用 `GDD 工作台.pyw` 的测试快捷方式。工作目录缺失时出现原生 `Local 01 could not open` 对话框。补建隔离工作区和测试项目后，在原对话框点击「重试」。Edge 新标签显示「本机服务已连接」和 `Launcher Retry Proof 已就绪`。
- 再次从资源管理器正常双击同一个快捷方式，独立打开第二个 Edge 标签。两个标签连接同一验证工作区的同一 PID，分别经本机健康检查确认。验证基线为 `6e69f8d` 的本地工作树，含保留的 C2 草稿。 [Windows 启动器和 Retry 证据](../../logs/local01/verification/e02-windows-launcher-acceptance/edge-native-launcher-evidence.json)

## OpenCode 隔离登录与原 Edge 会话续接

- 创作者在原 E02 测试任务的独立配置完成 OpenAI OAuth 登录。Windows 上的 OpenCode 2.5.0 原生认证列表确认连接，开放模型目录后按工作台顺序通过原有技能检查。本次普通任务在发送前的原生技能清单为空。
- 原生 CLI 用 `--session` 指定 Edge 工作台原派工的 `ses_da3473a24ffeihvtK7luWmCD21`，仅在本次运行显式指定标准 `openai/gpt-6.2-sol`，发送一条无附件的合成提示。CLI 退出 0，原生日记在同一会话新增恰好一条用户消息并记录模型成功，真实回复为 `LOCAL01_E02_OK`，原消息仍在，无工具执行。 [原 Edge 派工](../../logs/local01/verification/opencode-workbench-xlDOHT/result.json) · [同会话续接实测](../../logs/local01/verification/e02-windows-launcher-acceptance/opencode-native-continuation-evidence.json)
- 上述结果覆盖原 Edge 派工和原生 CLI 正向续接。工作台默认模型仍为 `muse-ember-1.1-free`，其较早的真实 429 保留为历史结果。

## v8 收口复核

基于两轮独立对账确认的缺项，从 `411d7d3` 向前单独核对并验证了 `6f4eb3d`、`51e5d19`、`bc1af83`、`a1d51f3`。原 C2 保存点 `21e7bb2b350eaa4a1a1471022164f9d1a691f5ed` 与原草稿计划保持原样。C2 配对障碍现已关闭，E04.3 代码已交付，验收状态为待审。后续文档修订维持只读差异记录。

- C2 原真实 Edge 已观察到 130 字节原件回执找回与 53 字节变更目标暂停。产品文件、补测和原件摘要可回查。[原实测](../../logs/local01/verification/recovery-remaining-edge/v8-edge-c2-d2-e2-e05-observations.json) · [最终定向验证](../../logs/local01/verification/recovery-remaining-edge/c2-final-targeted-411d7d3.txt)
- E2 替代任务重开和 E04.2 原访谈重试，用 `a1d51f3` 的实际 Edge 同一新隔离工作区验证。原任务、关联与代次从隔离库只读核对。模型请求为零。[新实测](../../logs/local01/verification/recovery-remaining-edge/v8-final-targeted-edge-a1d51f3/observations.json)
- E05.2 草稿审阅失败的历史导出由浏览器脚本与 Windows 出口测试验证。此前实际 Edge 已验证合成 v3 与 CLI 同字节。本轮旧合成工作区的实例占用阻止新增失败分支的实际 Edge 验证，现有实例保留。[定向验证](../../logs/local01/verification/recovery-remaining-edge/history-export-targeted-bc1af83.txt) · [历史 Edge ZIP](../../logs/local01/verification/recovery-remaining-edge/v8-e05-actual-edge-zip-observations.json)
- 交接时还需核对 v8 的实际整机重启、工作台默认 OpenCode 的正向收发、可见的流式答复正文和创作者真实 H1。原生 CLI 显式选模的同会话正向、真实 Windows 启动器与 Retry 均已有独立证据。模拟历史缺失符合 v8 指定的故障注入形式，原生生产缺失及新会话真实生成属于额外证据。阶段审核和未关闭项分别记录在 [BMAD Story/Epic 回读](../../logs/local01/verification/final-v8-bmad-review-411d7d3.md) 与 [Library r8 回读](../../logs/local01/verification/final-v8-library-r8-reconciliation-411d7d3.md)。

## E02.1 流式答复回读

Library r8 §4 L239 明文要求从网页发送、看到流式答复并由工作台 CLI 接续同会话，两执行器分别验收。§5.1 L269、L287 和 §5.2 L314 保留原生文本的执行详情边界。旧交付 `2b8feef` 浏览器轮询状态和结构化终态。OpenCode 等待结束才提取文本，Codex 旧 JSONL 读取器只在消息完成时保留正文。由相同 Story 的 E02-REQ-02 和 E02-REQ-03 补验。

- `c11711a` 通过已绑定 OpenCode 原生会话的文本增量提供预览。实际 Edge 中，首段在运行时出现，第二段和独立完成回执在放行后出现，两项目隔离已触达。正式工作台 CLI 在隔离服务重启后续接同一原任务和会话，两个入口各派发一次。 [Edge 实测](../../logs/local01/verification/e02-streaming-edge-opencode-final/observations.json) · [CLI 续接](../../logs/local01/verification/e02-streaming-edge-opencode-final/resume-observations.json) · [OpenCode 原生事件](https://opencode.ai/docs/build/api)
- `94cf63c` 让一般设计任务消费 Codex 原生 app-server 的文本增量。实际 Edge 在终态前分别显示两个片段，随后正式 CLI 续接同一线程。安装版 0.173.0 已实际接受只读线程配置，未发回合。技能和研究的原接入回归通过。 [Edge 和 CLI 实测](../../logs/local01/verification/e02-streaming-edge-codex/observations.json) · [安装版只读核对](../../logs/local01/verification/e02-codex-native-stream-metadata.txt) · [Codex App Server](https://learn.chatgpt.com/docs/app-server)
- `eb21570` 后再次验证预览按代次、纯文本显示、任务回执和主子隔离。两路 Edge 使用受控原生协议，模型请求为零。真实 OpenCode 默认模型的 429 仍是提供方验收缺口。过去显式选模的原生 CLI 正向继续单独有效。 [最终定向](../../logs/local01/verification/e02-stream-browser-details-94cf63c.txt)

## v8 真实提供方补验

固定产品提交 `4fc970e`，chatgptPC 正式 Windows 启动器、Edge 与工作台 CLI。两项实测共用小型合成潮汐钟项目。

- E02.1 的 Codex 正向已经实测。Edge 在任务运行时显示真实模型正文，随后同一任务展示完整的六条设计记录。工作台 CLI 沿原任务和精确线程续接，前后两笔操作均完成。 [真实流式与续接](../../logs/local01/verification/v8-final-native-provider-4fc970e/codex-live-stream-and-resume.json)
- E04.2 在实际 Edge 从同一合成 GDD 得到一个真实 Codex 问题，第一轮余量从 6 降至 5。Edge 和 CLI 均读回所引第 10 行，问题绑定第 9、10 行。本轮采用定向访谈作为真实设计回包样本。 [真实访谈](../../logs/local01/verification/v8-final-native-provider-4fc970e/interview-live-native.json)
- E02.1 的默认 OpenCode 样本在派工前停止。项目本地已装可执行文件的硬链接数为 2，现有单链接检查返回 `unsafe_path`。工作台保留 `paused/outcome_unknown`、`not_sent`，未建立原生会话或进程。这次无模型请求、无 429、无重试。历史默认 429 与显式选模的原生 CLI 正向保留为不同证据。工具文件、认证和默认模型保持现状。 [唯一工作台样本](../../logs/local01/verification/v8-final-native-provider-4fc970e/opencode-default.json) · [只读安装检查](../../logs/local01/verification/v8-final-native-provider-4fc970e/opencode-executable-readiness.json) · [既有原生 CLI 正向](../../logs/local01/verification/e02-windows-launcher-acceptance/opencode-native-continuation-evidence.json)
- E02.2 的研究沿用同一真实线程六个批准步骤和 58 条核验引用。现有 E04.1 跳过、拒绝和重开动作证据继续有效。E04.1 叙事重开后新增真实产物、整机重启和创作者 H1 保留原边界。 [六步真实研究](../../logs/local01/verification/story-gds-staged-public-research-2tpjn49c/result.json)

## OpenCode 项目安装只读核对

已按原来记录的 npm SRI 复核本机缓存的 `@opencode/cli-windows-x64` 2.5.0 归档。归档中的 `opencode.exe` 是普通文件，与当前项目安装字节一致。Windows 为当前文件列出两个目录项。拦截由安装后的硬链接布局触发，现有记录无法归因到创建链接的进程。

工作台从源码所在仓库的固定路径寻找已装二进制，项目配置没有可用的 OpenCode 路径选择入口。保留现有安装和单链接检查后，没有可用于原工作台的隔离安装入口。本轮只读取归档、哈希和链接数，旧样本仍未派工，也没有再次请求模型。 [归档与文件核对](../../logs/local01/verification/v8-native-narrative-reopen-ab5c44a/opencode-installation-readonly.json) · [Windows 硬链接记录](../../logs/local01/verification/v8-native-narrative-reopen-ab5c44a/opencode-hardlink-locations.json)

## E04.1 重开叙事并产出新稿

固定产品基线 `ab5c44a`，沿用合成项目 Long Line Harbor 和同一份第 1 修订原文。正式 CLI 读到第 1 代拒绝后显式重开为第 2 代，原拒绝仍可读。新任务在一个真实 Codex 原生线程经过 15 次回合、完成 11 个官方步骤。每次均核对原生技能调用回执和实际步骤文件。因输入是叙事原文片段，本次选用原生流程的无完整 GDD 模式。

工作台登记新的 `narrative-design.md` 为第 1 修订的当前候选。CLI 核对 25,719 字节和 SHA-256 `ea64f8ddab8b095839dd123b86429f0d10513ca973399f691a95b1a9363fd6fe`。正式 Edge 展开同一终态卡片可读候选和全文。原 GDD 来源身份、修订和原拒绝保持可读。历史建议的原有场景和本次真实产物分别留证。 [原生叙事回执](../../logs/local01/verification/v8-native-narrative-reopen-ab5c44a/result.json) · [Edge 候选回读](../../logs/local01/verification/v8-native-narrative-reopen-ab5c44a/edge-readback.json) · [原拒绝与重开历史](../../logs/local01/verification/v8-native-narrative-reopen-ab5c44a/option-history-verified.json)

## E04.2 Windows 整机重启验收

chatgptPC 的 Windows Kernel-General 启动事件由 2026-12-02 21:15:11 的记录 1769 更新至 2026-12-11 12:38:00 的记录 3127（北京时间）。CIM 独立记录了新启动时间。使用产品代码 `9d31e69`，正式 CLI 在新服务实例上打开同一隔离工作区及项目。草稿 v4、研究跳过、访谈第 2 轮四条旧答案和已确认未派发的原任务均可回读。正式 `recover-dispatch` 保留原任务与原操作 ID，代次从 0 到 1，执行器只接收一次，新增两条未问过的第 2 轮问题。十条旧答案完整保留。隔离服务验证后已停止。 [重启前](../../logs/local01/verification/v8-machine-reboot-9d31e69-fixture/before-reboot.json) · [新实例及恢复前回读](../../logs/local01/verification/v8-machine-reboot-9d31e69-fixture/reopened-before-recovery.json) · [恢复结果](../../logs/local01/verification/v8-machine-reboot-9d31e69-fixture/after-reboot.json)

本次输入和执行器回包为合成样本。实测覆盖 Windows 重启后的 CLI 草稿回读、跳过状态、问答额度、原任务识别及续接。正式 Edge 的历史导出已有独立样本。r8 L234、L251 中同一真实项目的网页与 CLI 打开 v4、正式 H1 v3 及其跨重启导出仍缺组合实证。

## E01／E02 项目内在线创作对话

Library r8 L18、L239、L296、L353、L355 和 L455，以及 BMAD PRD 的 UJ-2，要求按项目收发并恢复对话，再从实际输入进入 GDS。原 E01-REQ-10 验证素材存储，原 E02-REQ-02、03、08 分别核对事件、会话与设计路由。此前两轮对账漏验了主界面连续收发的完整路径。新实现按 ji-mu-yun 固定提交 `4cabe160` 的项目收发、服务端历史及意图转接行为适配 Local 01。 [ji-mu-yun 项目聊天](https://github.com/skyoxu/ji-mu-yun/blob/4cabe16027bef1d474d89a4180fa31606f3f0520/PhaseA.Platform/Browser/BrowserUiRenderer.cs#L4698) · [BMAD Build 与审核](plan-project-live-chat.md)

- `dc117be` 提供项目内输入、流式自然语言和可回读的时间线。`f6e3362`、`22f817e`、`5dbb708` 把同一输入框的设计请求及已核验前文交给现有 GDS 派工，并定位对应子任务。真实 Edge 与已有 Codex 完成原生流式、同线程 CLI 追问、回读及项目隔离。受控 Edge 设计样本实际生成并打开了对应的 `brief.md`，无模型请求。 [真实对话](../../logs/local01/verification/v8-project-chat-edge-7360491/edge-native-observations.json) · [受控设计入口和终态](../../logs/local01/verification/v8-project-chat-edge-7360491/controlled-edge-design-result.json)
- `24457d5`、`37598d1`、`d10d6d1` 在确认原生历史不可读且原请求未发送后，保留原任务与消息，只替代一次。新会话带入当前来源、已确认决定和对应访谈问题、回答及轮次，受控 Edge 恢复、刷新和精确身份已验证，项目记忆由最新定向测试验证。`417d4e2` 提高 Windows 回环页面资源队列容量，实际 Edge 连续八次刷新未见缺脚本。 [受控恢复](../../logs/local01/verification/v8-project-chat-edge-7360491/controlled-edge-history-result.json)
- 默认 OpenCode 仍在模型派发前被本地安装的第二个硬链接拦住。现场另一链接的名称对应上游 Windows 保留映像，标记的进程已退出。官方提供同版本独立 ZIP。当前固定二进制路径和认证未更改。原生真实 OpenCode 网页收发仍待验。真实项目 H1 和正式交付仍归创作者。复核保留了在基线重现的旧执行控制用例失败。 [OpenCode 现场与上游](../../logs/local01/verification/v8-project-chat-edge-7360491/opencode-windows-community.md)

## E02.1 OpenCode v2.5.0 独立包正向到派发、默认模型限额

以 `1f68773087f095c9c7f6768eb42caa0612a5a7b2` 的正式工作台代码和启动器在 chatgptPC 做隔离验收。分段续下的官方 Windows x64 ZIP 匹配上游 SHA-256。此前先用匹配公开 SHA-512 的官方 npm 平台归档解出独立程序，后与官方 ZIP 中的可执行文件逐字节校验一致。程序报告 v2.5.0，测试文件是普通单链接，既有校验通过，原路径仍为两个硬链接，原程序哈希未变。七项 GDS 资源及摘要在隔离包校验通过。 [官方 Windows x64 附件](https://github.com/anomalyco/opencode/releases/expanded_assets/v2.5.0) · [独立安装](../../logs/local01/verification/v8-opencode-standalone-1f68773/isolated-installation-verified.json) · [ZIP 校验](../../logs/local01/verification/v8-opencode-standalone-1f68773/official-release-zip-verified.json)

正式 Edge 从当前项目聊天框发送一条合成消息，工作台启动 OpenCode 并取得原生会话 `ses_d9c5556eaffetnoN4FXGgCadTC`。正式 CLI 回读同一项目、同一任务和 `session_ready → running → unavailable` 的实际回执。原生消息库只显示一条用户消息，助手和 idle 状态均保存 `provider.free-limit`、HTTP 429。真实流式正文和 CLI 同会话续接因本次默认提供方限额未通过。账号、认证配置、默认模型、生产安装和两个既有测试服务保持原状态。隔离服务已关闭。 [正式网页与任务回执](../../logs/local01/verification/v8-opencode-standalone-1f68773/edge-default-opencode-result.json) · [原生错误](../../logs/local01/verification/v8-opencode-standalone-1f68773/native-session-outcome.json) · [服务状态](../../logs/local01/verification/v8-opencode-standalone-1f68773/cleanup-and-user-services.json)

## E02.1 OpenCode 重试时间与显式模型核对

`5b90e05` 的默认免费模型 `muse-ember-1.1-free` 在真实 Edge 派发时返回 HTTP 429。原生 `assistant` 和 `idle` 事件均报告 `retryAfterMs=65131000`。按较晚的 `idle` 时间计算，最早重试时间为北京时间 2026 年 12 月 12 日 07:59:50.813，届时是否放行仍需实测。本次未再派发或安排重试。 [原始额度回执](../../logs/local01/verification/v8-opencode-standalone-1f68773/native-session-outcome.json)

`411d7d3` 的原生 CLI 曾用 `openai/gpt-6.2-sol` 续接 Edge 创建的会话并取得正文。只读核对确认该模型仍绑定旧原生会话。旧任务的专用配置和新 Edge 项目彼此隔离，且旧临时工作台项目已清理。当前项目聊天入口不接受模型字段，适配器发送正文和续接标志。隔离 Edge 的首条正文、同会话追问和重开回读仍待实测。 [只读核对](../../logs/local01/verification/v8-opencode-standalone-1f68773/retry-and-explicit-model-assessment.json) · [OpenCode 选模文档](https://opencode.ai/docs/models)
