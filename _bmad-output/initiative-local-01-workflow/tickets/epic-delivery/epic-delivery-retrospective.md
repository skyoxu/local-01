---
epic: epic-delivery
date: 2026-12-14
verdict: accepted-with-open-items
criteria: declared
headless: true
---

# E11 预审、本人签认与历史交付复盘

## Epic summary

[E11 预审、本人签认与历史交付](epic-delivery.md) 的 4 条 Story 均已构建，pending_tickets 为空。核对 tickets.py status、find、trace 和 BMAD git_evidence。23 项要求均有映射。末段截至复盘前版本。

- [11.1 从一版 GDD 匹配可交付组合](tickets/story-match.md) · [记录](tickets/story-match-plan.md) built，'8dbac5c93c83af97b215df464073f96fb1448c9f..cd524abdf4bbbd1fdf2fda271121b57a3b54314e'，16 次提交、37 条路径。
- [11.2 低消耗预审并定位冲突](tickets/story-preflight.md) · [记录](tickets/story-preflight-plan.md) built，'cd524abdf4bbbd1fdf2fda271121b57a3b54314e..2c1a98373bdb4792ac6b26f53664a611cd2931f0'，18 次提交、29 条路径。
- [11.3 由所有者亲签所见版本](tickets/story-owner.md) · [记录](tickets/story-owner-plan.md) built，'2c1a98373bdb4792ac6b26f53664a611cd2931f0..71ad52ca8a3f887a45a5c05805b52536c7c85edd'，12 次提交、37 条路径。
- [11.4 独立重读历史签认交付](tickets/story-export.md) · [记录](tickets/story-export-plan.md) built，'71ad52ca8a3f887a45a5c05805b52536c7c85edd..62aa2f5a75cf92ffa3db03d97c1631e4faa0188f'，12 次提交、21 条路径。

## Findings

BMAD Review 三视角与 PO、结构独立复核，按七阶段外审第 6、7 阶段复查入口、版本图与离线消费。8dbac5c..62aa2f5，差异 SHA-256 为 68bd4fd747b75efa0ff4e3fd982ef9c0cd41f7454f9283e03ed396d608162d15。未确认 P0，以下 1–5 为影响交付的 P1 风险，6 为实际 P2，7 为重要缺证。重复指出的来源断链合为 1。除已标明实测外为静态路径判断，先用用例核实。

- 对 154→167 个顶层 Python 模块复核，导入边 828→946。selection、frozen、preflight 构成一处新环，调用时才读取成员，暂无入口故障。前端静态导入无新增环。46 个变动生产文件排除生成包，未见跨文件新增连续五行重复或 Python 函数 70% 以上相似。暂不做无关重构。
- “三道入口完全不可见”不成立。Studio.tsx 把 flow-summary 挂入摘要，project-list.js 持续创建三个操作，详情条件渲染。保留第 6 条的具体状态偏差。

## Behavior verification

使用同一版 Windows 配对 Edge、HTTP、SQLite。11.1 [实测失败](../../../../logs/local01/workflow-build/checks/E11-retro-delivery_match-62aa2f5.log)，标题空壳触发两处 no_design_excerpt，预期手动预审的等待超时。11.2–4 分别通过手动预审、受控身份丢回执恢复、未签 v4 后重导 v3，两个 ZIP 哈希相同。[11.2-preflight-edge-5d1b18a45f9a43bbadcb796140c60b3e.json](../../../../logs/local01/workflow-build/checks/11.2-preflight-edge-5d1b18a45f9a43bbadcb796140c60b3e.json)、[11.3-owner-edge-d0171675e04e48d38b0283394b7a6062.json](../../../../logs/local01/workflow-build/checks/11.3-owner-edge-d0171675e04e48d38b0283394b7a6062.json)、[11.4-export-edge-ee9460af680c4129873f7a16af4a62a4.json](../../../../logs/local01/workflow-build/checks/11.4-export-edge-ee9460af680c4129873f7a16af4a62a4.json)

## Previous-retro follow-through

E10 的树内引用、观察者和恢复边界延续，本轮仍需补组合与历史消费证据。

## Action items

1. delivery_tree / delivery_package 仅冻结当前组，派生 GDD 的带 source_id 上游原件缺席会在导出失败。冻结可证的来源链，隔离其他候选。
2. delivery_package 在 H1 后才会拒绝绝对本地路径。提前按同一可移植性规则验证，拒绝时保留原件。
3. 同组 UX 等正文相对引用不在 G1 解析范围。核对组内文件名与锚点，清单和离线回读一致。
4. delivery_receipts 暂存回执在原轮次结束后无法发布，后续任务持续加入旧项。验证原请求并提供显式安全终结，禁止继承权限或自动重发。
5. delivery_preflight 漏掉标题下的短值，如玩家人数下一行 1 人。保留对应决策上下文及行位，按规则版本隔离旧缓存。
6. project-list 在本地检查拒绝时仍显示就绪。统一入口，匹配正例改用有效材料，保留反例。
7. 补同根双签认指定旧版重导，以及有据排除冲突复审、签认到离线读取的证据链。

## Decision records

延用 AD-11、AD-12，保持来源、权限和隐私限制。

## Acceptance verdict

初判不通过。修复并复验后再判定。

### 49aa854 工程复验

accepted-with-open-items。原候选 62aa2f5 的失败保留。逐个核实差异及复验日志，以上七处工程问题关闭。以下均为隔离样本。

1. 4d77a67、e777d74。复现派生稿签认后因原来源不在包内失败，按确切输入链冻结只读依据。检查三件生成稿及其固定前稿、手工修订输入、同名无关候选隔离。另见 [来源和边界用例](../../../../workbench/tests/test_delivery_provenance.py)。
2. 9467b1b。本地路径在预审阻断，H1 事务内按实际冻结格式预检，不产 ZIP、不改原件。
3. 1c85335。所选组按组和原生名解析，核对 UX 跨文件及本页锚点，独立重建相对引用清单。未选原件不能补缺。
4. dab1de2。[修复前暂停](../../../../logs/local01/workflow-build/checks/E11-red-round-b9ece3a.log)。现任操作人明确核对原请求和暂存证据，原轮次操作、批准和排除决定不可复用。原冲突保留，须手动复审，累计只发一次。
5. 49aa854。玩家人数等决策字段的标题及短值保留原行号，空值或只有代码示例阻断。规则升级使旧缓存失效。仅覆盖已识别的标签和中英文表达，不宣称穷尽自然语言。
6. cc15806。摘要三道操作保留。无正文时本地拒绝，选材完整不再单独表示就绪。有效稿显示手动预审，重开无额外派工。
7. 149377c、b9ece3a。同根先后确认两组，显式回到第一组的原 ZIP 和决定。排除争议后未复审拒绝，复审后由离线读取方核对原争议、位置和依据。见[交付验证](../../../../workbench/tests/test_delivery_export.py)。

151 项服务、43 项网页及四个 Edge 入口通过。HTTP、SQLite、CLI、Edge 158 和下载真实。11.2 刷新有 WinError 10053，浏览器断言和命令成功。受控凭据、身份和适配器，无真实模型请求。11.3 拒绝未核实及失效版本，回读单一受控决定。11.4 两次下载 SHA-256 同为 25861107eb9c939731ebeb4bbbaba9fda364e6568bf56c20c462ffa4d5965e0e，额外派工为零。OKR-5 具备独立回读，OKR-6 仍缺正式联合身份和创作者决定。

[E11-final-service-49aa854.json](../../../../logs/local01/workflow-build/checks/E11-final-service-49aa854.json)、[E11-final-web-49aa854.json](../../../../logs/local01/workflow-build/checks/E11-final-web-49aa854.json)、[11.1-delivery-edge-810959886cb2414d8336f0a34f5ccfab.json](../../../../logs/local01/workflow-build/checks/11.1-delivery-edge-810959886cb2414d8336f0a34f5ccfab.json)、[11.2-preflight-edge-1ed97abe673b47d9bbf4b228315a4eb3.json](../../../../logs/local01/workflow-build/checks/11.2-preflight-edge-1ed97abe673b47d9bbf4b228315a4eb3.json)、[11.3-owner-edge-4ebd26fe31ce4b85966420aead1ecec9.json](../../../../logs/local01/workflow-build/checks/11.3-owner-edge-4ebd26fe31ce4b85966420aead1ecec9.json)、[11.4-export-edge-8ebffbdc1f294892bcabdd2d4e81216e.json](../../../../logs/local01/workflow-build/checks/11.4-export-edge-8ebffbdc1f294892bcabdd2d4e81216e.json)

### 65d36f5 跨组入口

相对 49aa854 仅变动两份验收脚本。E08 访谈、E10 界面和引用通过。另两项首次结果保留。观察者[原脚本](../../../../logs/local01/workflow-build/checks/workflow-consumers-operation-49aa854.log)没有登记 E11 新增的只读进度路由。424562f 核实请求和响应字段、单一操作权与无越权写入。首次修正检查因断线未取得完整记录，后续独立执行完整通过。[旧页冲突](../../../../logs/local01/workflow-build/checks/workflow-consumers-resume-49aa854.log)首次等待 409 超时，未据此判定产品故障。65d36f5 先核实本页退回聊天的成功回执，再确认旧页用较早修订编辑、409 拒绝且文字保留。五次恢复均无派工。7.1、7.2 实际 Edge 使用合成身份和项目，未启正式服务。

[8.3-edge-77ad30785d07467194f48b2eef1aff96.json](../../../../logs/local01/workflow-build/checks/8.3-edge-77ad30785d07467194f48b2eef1aff96.json)、[10.1-navigation-86c6cbfcbdb04468a025c1daca599f51.json](../../../../logs/local01/workflow-build/checks/10.1-navigation-86c6cbfcbdb04468a025c1daca599f51.json)、[10.1-evidence-344b7325f17a48ad9fb1b70a7b23c1f2.json](../../../../logs/local01/workflow-build/checks/10.1-evidence-344b7325f17a48ad9fb1b70a7b23c1f2.json)、[10.1-streams-935fee3197cc45319cb4012e89104b46.json](../../../../logs/local01/workflow-build/checks/10.1-streams-935fee3197cc45319cb4012e89104b46.json)、[10.2-mentions-afd55b8942344ecfbdfaa669454fee07.json](../../../../logs/local01/workflow-build/checks/10.2-mentions-afd55b8942344ecfbdfaa669454fee07.json)、[7.1-edge-1292da76067043c998bc23a98ddf89b3.json](../../../../logs/local01/workflow-build/checks/7.1-edge-1292da76067043c998bc23a98ddf89b3.json)、[7.2-edge-b54eb5a9f9fa4e8db52f0c4833110bec.json](../../../../logs/local01/workflow-build/checks/7.2-edge-b54eb5a9f9fa4e8db52f0c4833110bec.json)

## Open questions

OQ-5 真实身份映射、OQ-7 实际预算及创作者本人首轮交付仍单列。

## Assumptions

隔离样本、受控身份和模型。无真实签认、正式出包或上线。
