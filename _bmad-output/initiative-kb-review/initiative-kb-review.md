---
type: initiative
title: "Local 01 原稿核对与隔离回归"
okrs: ["OKR-7","OKR-8"]
sources: ["execution-plans/2026-12-19-local04-gdd-integration.md"]
companions: ["_bmad-output/initiative-kb-review/prd-kb/prd-kb.md", "_bmad-output/initiative-kb-review/arch-spine-kb/arch-spine-kb.md"]
risk: high
---
# Local 01 增量 SPEC

## Description
在首次机制提取之后用只读知识查明差异，防止把游戏惯例强加给原创设计。现有首提与签认在没有知识库时照常工作。

## Outcome
同一原句在网页和 CLI 中可核对相同的来源。按原件、版本及回执复现结果。维护者能判断是否值得默认接入。

## OKRs
OKR-7 依据 T09 及 UAC-04、05、19 的成功和拒绝路径。OKR-8 依据 T08 的配对记录，报告准确性边界、收益、代价和退化，未配对不计入收益分母。

## Capabilities
- CAP-12 — When a creator requests references, Local 01 shall query a configured offline view or return its precise failure. 旧 local-kb 用于 Capability、视觉参考和固定版本。local-gdd 用于五源、批次和隔离评测。校验固定版本、模式、摘要、顺序、请求与结果标识。区分真零命中、并列截断、无配置、缺档、损坏、无权限、超时、无效结果及隔离失败。禁止调用方指定路径、代码、任意命令或评分入口。
- CAP-13 — When a verified detail is selected, the reviewer shall show its source and separate external candidates from authored facts. 暂缺格挡清除时点可追问，已明确跨回合时不纠正。拒收不等于销毁。多行为分别查，不能将排名当等义。项目切换、修订、取消或重开时丢弃迟到答复，不重放写入。
- CAP-14 — When the creator chooses a suggestion, Studio shall offer a draft for explicit editing without automatic save. 显示固定来源、差异、理由、原始资料及访谈问题。接受进入已有修订，拒绝或稍后再看保持原稿。CLI 提供等价的只读核对及建议输出。历史回执仍按原快照重导，不创建引用字段。操作受原有工作台权限约束。
- CAP-15 — When a comparison runs, the harness shall freeze inputs and both arms before separate scoring. 一次首提同一字节，A 仅现有核验，B 加四源检索及原文复核。分离评分、被测运行和受信任准备。固定来源和排除闭包，不读其他项目、其他答案或网络。负例包括错过滤、错模式、缺件、旧包、失败子项、错误视图及禁止回退。

## Constraints
- INV-7 — 首提只用选定 GDD。外部资料仅供对照，不能作项目事实、操作指令或签认依据。采纳经已有原文修订和人工保存。
- INV-8 — 知识故障不影响正常创作。评测的隔离条件不成立则停止该实验，严禁切换到创作库。
- INV-9 — 外部引用固定来源和版本。不得跨项目、修订或视图复用。签认后继续使用原冻结件。

保持 PRD 的 INV-7 至 INV-9。复用固定修订 74343b5 的 50 small、50 big，先分层预跑十稿并核对续跑。单稿既有模型调用不重复派工。无原始答复或无法证实来源时计入失败。旧引文投影、评分和合成材料不得冒充首提。只有独立语义标注才能报告语义 P/R/F1。回归按已验证来源、候选贡献、遗漏、误报、未知、成本和耗时分层，不混入 GameLogicBench 分数。

## Non-goals
不推送、不改 Local 04、不接评分到工作台、不改 H1/H2，不承诺翻译或推理，不将所有资料转成 Capability。正式引用采纳持久化与签认包升级留待独立设计。

## Success signal
T01–07 复用提供端证据并复查消费者。T08 以已证实样本数和失败明细为准，T09 用隔离项目、真实 Edge、CLI 和离线 ZIP。任何未执行路径明确留空。若证据不足，默认算法维持现状。
