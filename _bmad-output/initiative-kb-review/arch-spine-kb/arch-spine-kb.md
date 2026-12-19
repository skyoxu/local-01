---
template: arch-spine
status: final
sources: ["_bmad-output/initiative-kb-review/initiative-kb-review.md"]
---
# Local 01 事后检索架构增量

## Context and inherited invariants
保留 ADR-0031、0032、0035、0046、0047、0052 和 INV-7/8/9。现有签认、登录、执行器、项目隔离与草稿写入路径不变。

## Coupling radar
工作台原文编辑器、CLI → 固定参数的只读适配器 → Local 04 离线协议。服务校验项目和版本，资料以纯文本呈现。迁移风险在接错历史原稿、把外部建议当作原文及把评分材料带入复核。

## Design paradigm and boundaries
读取请求不注册模型任务。应用只能读可信本地部署的 v1 入口和创作包。网页不提供配置、任意文件、命令、评测或评分入口。以项目、版本、摘要及本次请求确定作用域，切换时失效。不缓存跨项目结果。

## AI and probabilistic boundaries
首次提取逻辑不导入本模块。只对已存在的首提做检查。原文和候选分区，规则依据必须能回指当前 GDD。查阅和故障不触发 AI。访谈、修订和保存由用户主动发起。

## Invariants and decisions
- AD-16 双协议按职责分开。v1 继续精确查词、视觉与历史版本。五源视图按模式预置可信 ZIP 和回执摘要，原样调用包内 CLI，不复制检索算法。批次按请求 ID 校验，每次最多 32 项。
- AD-17 同一次比较固定输入摘要、代码、配置、题目来源和过滤范围。被测侧仅接触当前样本、首提及准入的 evaluation 视图。准备、被测和评分分离。仅运行受控的本地算法，不执行资料中的代码。检查失败停止而非切包。
- AD-18 查看资料不授予采纳权。关联建议进入既有编辑状态，可丢弃。不会写入旧 H1，不创建新版本或补写引用。

## Consistency conventions
失败代码与退出码按提供端映射，未返回有效结果不得称为零命中。只读重试须重新检查原身份。中断后仅复用完全匹配的已冻结记录。

## Stack
Windows、Python 3.12 标准库与现有 React 工作台。读取器以参数数组、UTF-8、隔离解释器、超时、有限并发及精简环境启动。只读适配器不持有模型密钥。

## Structural seed and operations
创作端由本机配置授权的 Local 04 目录，无配置时不阻塞。评测方单独安装整源排除包，默认拒绝旧演练包。停用时移除本机设置即可，项目库无迁移。证据按运行 ID 单独存放，正式服务不自动重启。

## Contract index
Local 04 的 kb/contracts、kb/gdd/contracts 与对应 README 是协议依据。固定快照 kbs-07b076cddbbd05bd。创作包摘要前缀 47e5473d，评测包 dd54886e。两者均须核对完整摘要和过滤回执。

## Capability map
CAP-12 → AD-16 读取及错误映射。CAP-13/14 → AD-18 关联原稿、建议及拒绝。CAP-15 → AD-17 成对复核及独立评分。

## Explicitly deferred decisions
外部引用正式持久化、主机制、默认自动查询和未知样本泛化不在本次变更。

## Open questions
当前旧答复哪些可用由 E15 逐项判定。无法证明的结果不参与正向结论。
