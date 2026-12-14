---
epic: epic-studio
date: 2026-12-14
verdict: accepted
criteria: declared
headless: true
---

# E10 在聊天中选材和回读复盘

## Epic summary

[E10 在聊天中选材和回读](epic-studio.md) 的 3 条 Story 均已构建，pending_tickets 为空。核对 tickets.py status、find、trace 和 BMAD git_evidence。19 项要求均有映射。末段截至复盘前版本。

- [10.1 在三栏工作台找到并继续流程](tickets/story-studio.md) · [记录](tickets/story-studio-plan.md) built，'5dffd38d155fc643b939537695cbb3545f065956..fcd7eca547259a5bfafa0687089229c0b366dfab'，11 次提交、32 条路径。
- [10.2 引用和下载指定产物版本](tickets/story-mention.md) · [记录](tickets/story-mention-plan.md) built，'fcd7eca547259a5bfafa0687089229c0b366dfab..5c4beea4d4c63bc292eced5914eab13c594c85d4'，15 次提交、42 条路径。
- [10.3 在授权任务内自动取得公开资料](tickets/story-materials.md) · [记录](tickets/story-materials-plan.md) built，'5c4beea4d4c63bc292eced5914eab13c594c85d4..bd31365f847e2411bc5bff24aac9551812fcf526'，14 次提交、31 条路径。

## Findings

BMAD Review 三视角与独立 PO、架构回读，另按七阶段外审第 6、7 阶段检查真实输入、输出和证据。候选 bd31365 相对 5dffd38。无已证实 P0。需要处理工作流误派、草稿和跨步骤一致性。19 项均已有实现与验证，不能据此推断所有组合成立。

- 29 个变动 Python 模块和 19 个前端源文件，比较两端 AST 与静态相对导入。Python 顶层边 768→804，无循环，前端 36 不变。含局部导入的既有强连通分量 89→93，未证实故障。去掉注释、空白与导入，连续 5 或 8 行未见新增跨文件重复。生成副本不计。
- 仅复用各 Story 真实对应版本的定向结果。方法和每次补验见各计划。复核同一提交的 Edge 运行记录与命令退出状态，不宣称完整 TDD 历史。

## Behavior verification

Windows Edge、SQLite 和 HTTP 真实，登录、模型、原生分支和传输受控。10.1 首屏、进度、主子并发和关闭恢复，回读的派工、适配、原生发送、发布与写入增量均为零。10.2 四次单件校验及主子输入，过期和重开派工为零。10.3 四种回执，仅新增 harbor.txt，禁止、手动与重开新增传输为零。10.2 关闭期间有 10053，浏览器断言与退出状态通过。三条互相独立，未覆盖查证中引用公开地址。[10.1-navigation-3290b317215746108e33c8bfa26464c6.json](../../../../logs/local01/workflow-build/checks/10.1-navigation-3290b317215746108e33c8bfa26464c6.json)、[10.1-evidence-beb752d3d710428c862f71fe6f225132.json](../../../../logs/local01/workflow-build/checks/10.1-evidence-beb752d3d710428c862f71fe6f225132.json)、[10.1-streams-d0ab9e73d3ee4673bdef155b8f54a2d1.json](../../../../logs/local01/workflow-build/checks/10.1-streams-d0ab9e73d3ee4673bdef155b8f54a2d1.json)、[10.2-mentions-bec23684aeb845e1ac68937b25a4de20.json](../../../../logs/local01/workflow-build/checks/10.2-mentions-bec23684aeb845e1ac68937b25a4de20.json)、[10.3-materials-98242339d1e848a69290005cde589def.json](../../../../logs/local01/workflow-build/checks/10.3-materials-98242339d1e848a69290005cde589def.json)

## Previous-retro follow-through

E09 支柱提示不强制修改，10.1 按当前稿展示。正式交付选择与本人身份由 E11 接续。

## Action items

下列为本组立即处理项，按小节验证提交。1、5 影响主操作流程或草稿，其余为重要 P2 及核验缺口。

1. artifact_mentions.purpose 与 guide_inputs.prepare 判定不一致。查证 @ 只列可用公开引文，发送与提案消费同一地址。混合写稿与查证不能静默消费材料。检查真实 Edge。
2. material_intent 与网页查证分类会截走核对视觉与交互规范。中文标点紧随开头网址也可能被误拒。
3. project_chat.send 可能为查证占用无关的正式文件名，拒绝并保留草稿。
4. 补真实 fetch 内部授权时序和公开研究选定引文到实际适配输入的定向测试。现有替身覆盖不了这两个边界。
5. project-chat-grill 与 conversation-dispatch 在已有临时讨论时可能无法保存迟到编辑，核实旧问题守卫和重开路径。
6. mention_bindings.receipt 一条坏摘要牵连整页历史。局部降级，继续拒绝对异常绑定的操作。

## Decision records

不追加架构决策。保留可信来源、正文隔离、服务端重核和独立恢复边界。

## Acceptance verdict

初判不通过，修复及实测后另记。

### 169e60d 复验通过

复核 ed0f78e 后增量，初判保留供追查。六项均关闭，未变更冻结要求。

1. 17d440f 在查证用途只接受已验证的公开地址。Edge 主入口 @ 选中一条并实际委派，私有和混合任务保留草稿，零派工。
2. 9c6b606 恢复项目 UX 路由，保留明确查证及地址开头的中文提问。
3. 5e0a999 在占名前拒绝查证指定产物名，同名可继续使用。
4. a6ff4a1 离线模拟解析或握手中撤权，分别不连接、不发 GET。c520a9d 真实发送到受控研究适配器，仅传所选网址，不传私有资料或另一引用。
5. edda09f、bf742d8 分离访谈临时讨论和只读保留稿。早期 Edge 刷新中断有视图冲突，169e60d 保留原请求守卫。回读 [正常](../../../../logs/local01/workflow-build/checks/10.1-grill-normal-ae1d73a726124c99a75bac622a88c0cf.json) 和 [回执前刷新](../../../../logs/local01/workflow-build/checks/10.1-grill-reload-3d0a4d257adb4854b3991b8cadeac17f.json) 的修订 10，三份文字均在，额外派工为零。
6. 69854a5 损坏引用只影响对应消息，拒绝重放、分支和错误确认。

同一提交 129 项服务、130 项网页通过。四组隔离 Edge 通过。关闭及重载仍有 10053，核实结果、退出码和日志散列，受控范围同初验。OKR-4、5 恢复不重发、独立文件逐份比对，OKR-6 在此仅覆盖无授权访问及新增文件均为零。未签认或对外发布。

[E10-final-service-169e60d.json](../../../../logs/local01/workflow-build/checks/E10-final-service-169e60d.json)、[E10-final-web-169e60d.json](../../../../logs/local01/workflow-build/checks/E10-final-web-169e60d.json)、[10.1-navigation-8f4ca356abab405995c632284bca4bfc.json](../../../../logs/local01/workflow-build/checks/10.1-navigation-8f4ca356abab405995c632284bca4bfc.json)、[10.1-evidence-49335ed90193454fa93ae9348391aef1.json](../../../../logs/local01/workflow-build/checks/10.1-evidence-49335ed90193454fa93ae9348391aef1.json)、[10.1-streams-8568679500ed4646bfdebe369528aeaf.json](../../../../logs/local01/workflow-build/checks/10.1-streams-8568679500ed4646bfdebe369528aeaf.json)、[10.2-mentions-23d9d8bddea14016b2fddcd9cf18e042.json](../../../../logs/local01/workflow-build/checks/10.2-mentions-23d9d8bddea14016b2fddcd9cf18e042.json)、[10.3-materials-ce690f9d3ba44e9ebe9f6a8eb17a78b8.json](../../../../logs/local01/workflow-build/checks/10.3-materials-ce690f9d3ba44e9ebe9f6a8eb17a78b8.json)、[10.3-public-mention-ac526e4c129941599f5265f86f2c5b2f.json](../../../../logs/local01/workflow-build/checks/10.3-public-mention-ac526e4c129941599f5265f86f2c5b2f.json)

## Open questions

E11 承接树与快照引用的复验。

## Assumptions

仅本地工程验收。无外网传输、真实身份、正式签认或出包。
