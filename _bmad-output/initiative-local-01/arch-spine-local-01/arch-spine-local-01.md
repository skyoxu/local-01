---
title: "Local 01 工作台 Architecture Spine"
template: arch-spine
version: 1.0.0
status: final
created: "2026-12-09"
updated: "2026-12-09"
sources: ["_bmad-output/initiative-local-01/initiative-local-01.md", "_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
---

# Local 01 工作台 Architecture Spine

## Context and inherited invariants

[Initiative SPEC](../initiative-local-01.md) 的 INV-1 至 INV-10 约束全程。采用 Windows 平台边界、唯一状态写入意见和证据绑定。现有 Godot 游戏域及基础设施各自维持模板边界。工作台不需要启动引擎。

[ADR-0011 Windows 平台](../../../docs/adr/ADR-0011-windows-only-platform-and-ci.md)、[ADR-0031 host-safe](../../../docs/adr/ADR-0031-security-profile-host-safe-default.md)、[ADR-0032 审查证据](../../../docs/adr/ADR-0032-review-evidence-gate.md)。

## Coupling radar

项目身份跨 A–P 所有节点。执行结果、草稿版本、选项、分层证据和待审快照必须经同一写入规则。OpenBot 交互与本机 CLI 共享操作，执行器原始历史、服务持久化和 H1 交付各有明确读取者。A2Z/SPINE 接口给当前项目使用，并保留一次性调用方式。

## Design paradigm and boundaries

一个本机服务承接网页和 CLI，使用普通 HTTP 操作与事件游标；每个 GDD 项目目录独立保存事务状态。服务将创作者输入绑定项目与修订，对执行候选、检查、回执和最终签认裁决。前端复用 OpenBot 的开源侧栏、时间线、输入与卡片交互，接本地 API。CLI 面向同一 API。

```mermaid
flowchart TD
  W[Windows 启动器] --> L[回环服务]
  B[工作台网页] --> L
  C[本机 CLI] --> L
  L --> P[项目事务状态]
  L -->|可核验摘要| M[主助手仅派工]
  M -->|委托请求| L
  L --> J[隔离执行上下文]
  J --> O[OpenCode 或 Codex]
  J --> X[执行证据]
  B -->|人确认所见版本| L
  C -->|人确认所见版本| L
  L -->|原子校验并记录| H[已确认 H1 快照]
  H --> R[独立收件方]
```

## AI and probabilistic boundaries

执行器选择在发起时持久化。主助手只能产出委托请求，服务验证其目标与能力。执行会话输入只含任务范围数据。需要外部检索时由选题授予适用能力，正常创作依据已读项目素材。确定性的项目写入、数值计算、证据资格、规则版本、签认和导出归服务。主助手只接收服务根据已验证记录生成的状态、ID、计数与固定类别，以及由已登记结构化字段生成的简短设计结论、待人决定和来源/候选引用。无约束的输出不作为摘要来源。原话、任意模型摘要和工具日志留在执行详情。日志需可证明确实从主请求和历史排除。

## Invariants and decisions

### AD-1 Project persistence and shared API

- **Binds** E01、E03–E05，INV-1、INV-8、INV-9。
- **Prevents** 浏览器和 CLI 双写、把其他项目目录当成本项目及覆盖用户草稿。
- **Rule** 选定工作区决定项目根。只读扫描直接子目录。项目目录下建独立 SQLite 状态。服务是权威状态唯一写入者。执行器仅提交任务目录中的候选与来源。服务在一个事务内绑定候选、操作标识和适用修订。拒绝无效目录名、重解析点和越界路径。旧结果保存为候选。用户原件单独留档。

### AD-2 Loopback and launcher

- **Binds** E01、E02，INV-6。
- **Prevents** 服务复用到错误进程、网络侧访问工作台和网页伪造本机操作。
- **Rule** 仅绑定 IPv4 `127.0.0.1`。以工作区身份和本机令牌验证实例。Windows 采用无终端窗口启动，验证健康后打开默认浏览器。所有数据操作进行本机认证；浏览器用同源会话并验证写请求来源，CLI 使用本机令牌。主机校验和默认禁止跨站访问在服务内执行。按规范工作区身份先取得唯一启动权，再绑定实际端口和发布健康实例。拒绝采用异源或陈旧记录。

### AD-3 Resume and write identity

- **Binds** E01、E02、E04、E05，INV-1、INV-3、INV-8。
- **Prevents** 按最近会话误续接、重复任务结果和把不明改动当作本任务写入。
- **Rule** 操作身份绑定工作区、项目、任务种类、请求指纹和基础修订。先登记派工意图，只向所选执行器派发，收到后绑定原生会话 ID。原请求是否送达不明时暂停核对。活跃运行继续跟踪，新会话只在旧历史确不可用且任务仍可继续时建立。相同操作返回已有状态。不同输入复用身份报冲突。事务保存写入标识，已知写入只补回执，未经归属核对继续等待。按项目、角色、任务、执行器、工作目录续接原生 ID，原历史不可用时保留指针并用本项目记忆重开。

### AD-4 Evidence, isolation and capability discovery

- **Binds** E02–E04，INV-3 至 INV-7、INV-10。
- **Prevents** 额外 GDS 通过继承环境进入任务，或模型回传原始工具明细。
- **Rule** 发布运行时仅登记 v0.7.2 七项 GDS，服务检查直接与间接请求。每项任务的权限限定适用材料和所需技能，不继承环境里的额外技能或工具。执行适配器必须限制原生发现及派工。若现有权限不能保证该边界，报告不可用。现有操作系统与执行器安全设置继续生效。用明确定义的输出 schema 和确定性状态记录接收候选。主助手不直接读写文件或调用执行器。结构、引用、行为和数值分别存当前证据。

### AD-5 Reviewed revision and export

- **Binds** E03、E05，INV-2、INV-5、INV-8、INV-9。
- **Prevents** 迟到请求确认旧稿、同一审阅重复签认或导出与用户所见不一致。
- **Rule** 人工签认提交在一个事务内匹配实际所见审阅身份、当前修订及有效证据。签认仅授权创作者的网页或 CLI 会话。执行进程的环境、工作目录、清单和证据不包含该权限或凭据。每个项目与审阅身份只有一个生效的签认记录，重复请求返回原决定。迟到输入进入差异和重新审阅。快照和决定以相对附件路径输出可读文稿与版本化机读记录。以原子发布或最后写清单方式确认包完整，接收方核验成员和相对引用。

## Consistency conventions

| Concern | Convention |
| --- | --- |
| 项目与局部修订 | 先解析并校验 Windows 名称；多项目允许 Unicode；持久记录含稳定 ID、修订及 UTC 时间 |
| API 与错误 | 响应使用显式状态、稳定错误码、人可读诊断。状态变更遵守 AD-1、AD-3 |
| 事件、缓存与恢复 | 递增游标和操作 ID；并发提交由事务核对，不利用缓存重建人的决定 |
| 权限与凭据 | 项目、日志与进程的控制面分离，执行器使用自己的既有模型配置，凭据不在事件和交付中 |
| 选择与实际状态 | 项目选项与运行/产物状态分别保存，原始证据不直接播给主助手 |

## Stack

| Name | Version / source |
| --- | --- |
| Windows | 本机平台，Python 3.12.10 已实测 |
| Local service and storage | 标准库 HTTP、SQLite、Windows 无窗口启动 |
| OpenBot UI | MIT 源码，commit `99d26cf65ee58e4b9b12500d33f5cd7fe2bf6944` |
| OpenCode | 默认执行器，原稿核查 v2.5.0，安装后锁定实测 API 行为 |
| Codex | 外部 CLI，宿主可见 0.173.0，实机验证权限与 JSON 续接 |
| BMAD / GDS | Method v7.2.1 用于工程开发；GDS v0.7.2 七项用于产品创作 |

## Structural seed and operations

工作台代码集中在 `workbench/`，项目默认位于根目录下 `gdd-projects/`。运行服务、模型执行与 H1 导出各有独立日志与查询入口。启动失败显示具体原因，任务失败保留版本与诊断。应用升级在测试项目先验证；回滚代码不能撤销已经确认的项目状态。测试使用仓库忽略的隔离项目根。验收检查实际运行入口与写入耗时、事件去重和原生执行状态。运行模型沿用使用者现有配置与限额。

## Contract index

| Contract | Status | Owning epic | Canonical details |
| --- | --- | --- | --- |
| 项目、素材与修订 | 约束已定 | E01 | [验收契约](../acceptance-contract.md) E01 |
| 执行事件、隔离成果及七项 GDS | 约束已定 | E02 | [验收契约](../acceptance-contract.md) E02 |
| 设计记录、出处和分层证据 | 约束已定 | E03 | [验收契约](../acceptance-contract.md) E03 |
| 配置、访谈、恢复与回执 | 约束已定 | E04 | [验收契约](../acceptance-contract.md) E04 |
| 签认、快照、交付 | 约束已定 | E05 | [验收契约](../acceptance-contract.md) E05 |

## Capability map

| Capability | Implementation boundary | Decisions |
| --- | --- | --- |
| CAP-1 | 本地服务、CLI 与工作台网页 | AD-1、AD-2 |
| CAP-2 | 执行接口与设计工作流注册 | AD-2、AD-3、AD-4 |
| CAP-3 | 机制、支柱、检查与出处 | AD-1、AD-4 |
| CAP-4 | 选择、访谈、会话和恢复 | AD-1、AD-3、AD-4 |
| CAP-5 | 人审事务及独立交付 | AD-1、AD-5 |

## Explicitly deferred decisions

表中链接为当前行为契约。消费接口字段前，由相应 Epic 维护版本化结构、兼容规则与验证。逐个 Epic 实施时再定详细字段和 UI 交互。没有需要 AG-UI 的组件时，客户端直接连工作台 API。Z3 仅在 G3/G4 的明确约束难以用普通断言覆盖时考虑。

## Open questions

- 首次实际连接 OpenCode 与 Codex 时核对权限与模型状态。如果现有宿主安全配置阻止某项任务，保留失败原因。
- 实际 H1 须由创作者通过正常入口签认。完整 Local 02 对接由其负责。
