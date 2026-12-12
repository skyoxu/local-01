# Repository Guide

本仓库是 Windows Godot 4.5 + C# (.NET 8) 模板。Local 01 是在本检出中开发的本地 GDD 工作台。根文件用于选择入口，详细规则沿用各自的维护文件。

## 共同规则

- 与用户使用中文。代码、脚本、测试、注释和机器输出使用英文。不使用 Emoji。
- 使用 Windows 兼容命令。用 Python 显式指定 UTF-8 读写中文与文档，写入时使用 LF。
- 按小节实施并验证。Local 01 每个能独立验收的小节通过对应验证后立即做一次本地提交。进度较长时持续更新。保留用户已有修改。
- 遵守 [执行规则](docs/agents/12-execution-rules.md) 的脚本体量、测试和恢复约定。修改代码或测试时引用适用的已接受 ADR。策略、阈值、契约或发布规则变更进入 ADR 流程。
- 运行日志、审查和验收证据归入 `logs/`。任务恢复绑定明确的任务或运行 ID。决策或分阶段交接材料放在 `decision-logs/` 或 `execution-plans/`，仅按本次任务的引用读取。
- 默认交付档位是 `fast-ship`，派生 `host-safe`。模板游戏运行时保持 `res://` 和 `user://` 路径界限、HTTPS、外部主机许可列表、离线开关和动态代码加载限制。详见 [交付档位](DELIVERY_PROFILE.md) 和 [安全运行规则](docs/agents/15-security-release-health-and-runtime-ops.md)。
- 保持所有适用测试和真实运行结果。H1 由看到实际修订的创作者明确签认。

## 按任务读取

重开会话时，根据当前工作选择下表入口。历史日志只在任务、ADR 或恢复对象明确引用时展开。

| 工作 | 首要入口 | 按需阅读 |
| --- | --- | --- |
| 模板启动、项目结构 | [README](README.md) | [启动与栈](docs/agents/14-startup-stack-and-template-structure.md)、[目录职责](docs/agents/16-directory-responsibilities.md) |
| 模板定制与升级 | [模板定制](docs/agents/10-template-customization.md) | [初始化清单](docs/workflows/template-bootstrap-checklist.md)、[升级约定](docs/workflows/template-upgrade-protocol.md) |
| Local 01 产品需求、计划与验收 | [BMAD 规划输出](_bmad-output/) 中本任务指定的 initiative | 资料库原稿 v8、阶段审核与当前 Story 的直接证据。工程使用 BMAD Method v7.2.1，创作端 GDS 入口按实施 SPEC 限制 |
| Chapter 3–5、Capability、MVG | [工作流](workflow.md)、[正式入口](docs/workflows/stable-public-entrypoints.md) | [来源选择](docs/agents/13-rag-sources-and-session-ssot.md)、适用的三联、Overlay、Contract 或目标 manifest。先确认真实文件已生成 |
| Chapter 6、任务恢复与审查 | [恢复](docs/agents/01-session-recovery.md)、[运行协议](docs/workflows/run-protocol.md) | [持久 Harness](docs/agents/03-persistent-harness.md)、[Agent 审查](docs/agents/07-agent-to-agent-review.md)、选定运行的 sidecar |
| Chapter 7 与 UI | [Chapter 7 GDD](docs/gdd/ui-gdd-flow.md) | [组件路由](docs/workflows/chapter3-7-component-routing.md)、[UI 政策](docs/workflows/ui-ux-implementation-policy.md)、[档位说明](docs/workflows/chapter7-profile-guide.md) |
| 原型 | [原型入口](docs/workflows/prototype-lane.md) | [原型手册](docs/workflows/prototype-lane-playbook.md)、[原型 TDD](docs/workflows/prototype-tdd.md) |
| 架构、契约 | [ADR 索引](docs/architecture/ADR_INDEX_GODOT.md)、[架构规则](docs/agents/05-architecture-guardrails.md) | [Base](docs/architecture/base/00-README.md)、作用域内 Overlay、`Game.Core/Contracts/` |
| 测试、质量、发版 | [测试框架](docs/testing-framework.md)、[质量与完成规则](docs/agents/09-quality-gates-and-done.md) | [本地硬检查](docs/workflows/local-hard-checks.md)、[MVG 验收](docs/workflows/mvg-integration-acceptance.md)、[发布与安全](docs/agents/15-security-release-health-and-runtime-ops.md) |
| 引导规则维护 | [Agents 索引](docs/agents/00-index.md) | [构建原则](docs/agents/11-agents-construction-principles.md)、[规则反馈](docs/workflows/workflow-rule-feedback-protocol.md) |

Game Name、Game Type、Game Type Source 与 Game Type Guide 保持待模板使用者设置。

## 正式入口与恢复

- 优先读已有 `logs/ci/active-tasks/task-<id>.active.md`，然后运行 `py -3 scripts/python/dev_cli.py resume-task --task-id <id> --recommendation-only`。
- Chapter 6 续作先运行 `py -3 scripts/python/dev_cli.py chapter6-route --task-id <id> --recommendation-only`。确需进一步证据时用 `inspect-run --kind pipeline --task-id <id>`，检查目标运行的 compact 结果、execution context 或事件。
- Chapter 6 新任务与 Chapter 7 的参数见[正式入口](docs/workflows/stable-public-entrypoints.md)。排查本地审查可读 [scripts/sc/README.md](scripts/sc/README.md)。
- `rerun_guard`、`llm_retry_stop_loss`、`sc_test_retry_stop_loss` 或 `waste_signals` 表明应先检查当前失败依据。按恢复入口的明确原因处理后再决定下一次运行。
- 原型用 `py -3 scripts/python/dev_cli.py run-prototype-workflow --prototype-file <path>`。独立测试入口仅在其维护文档授权的工作范围使用。

## 模板边界

- 纯 C# 领域逻辑归 `Game.Core/`，Godot 适配和运行资产归 `Game.Godot/`。`Game.Core/Contracts/` 是游戏契约的权威源。领域逻辑用 xUnit，场景和引擎侧用 GdUnit4。
- 按 arc42 从不可逆决定到横切规则、运行骨架和功能纵切。Base 第 08 章保留为模板，具体纵切进入关联 PRD 的 Overlay，引用 Base 和 ADR 的权威值。
- 模板共用 [项目文档索引](docs/PROJECT_DOCUMENTATION_INDEX.md) 和 [来源选择](docs/agents/13-rag-sources-and-session-ssot.md)。只有实际生成后才使用对应的任务三联。
- 维护运行协议时保持 `summary.json` 结构兼容，新增恢复信息进 sidecar。

路由结构参考 [newrouge 已核对版本](https://github.com/skyoxu/newrouge/blob/47c8e1f02a3fd68af97fe2d218c066e7bcb79d11/AGENTS.md)。
