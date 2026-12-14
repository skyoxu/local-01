# Local 01 设计工作流规划索引

从[需求源 v0.2](../../local01-workflow-requirements.md)进入本轮增量。原有 E01 至 E05 保留在[原规划](../initiative-local-01/initiative-local-01.md)中。这里的编号从 E06 接续。本文只提供导航，范围与验收以链接中的规划文档为准。

## 本轮工程核对

[BMAD 逐票核对](review-stories.md) · [原始需求逐项核对](review-requirements.md)。6 个 Epic、17 条 Story 工程关闭。正式身份映射、真实预审预算、创作者 H1 和正式导出仍单列。

## 从目标到验收

| 想查的问题 | 打开文档 |
| --- | --- |
| 为什么改工作台，哪些目标算达成 | [BMAD PRD](prd-workflow/prd-workflow.md) |
| 哪些行为必须实现，哪些边界不能改变 | [SPEC](initiative-local-01-workflow.md) · [待确认的五项选择](acceptance-contract.md#可复查的默认选择) |
| 操作权、会话、版本、核验和签认分别由谁负责 | [Architecture](arch-spine-workflow/arch-spine-workflow.md) |
| 入口如何显示，退出、恢复和引用如何处理 | [工作台布局](DESIGN.md) · [交互与异常](EXPERIENCE.md) |
| 逐条需求由谁验收，成功和拒绝时看到什么 | [验收合同](acceptance-contract.md) · [原始 23 个场景](../../local01-workflow-requirements.md#10-可直接派生的验收场景) |

## Epic 和 Story

[BMAD 顺序与依赖](tickets/tickets.toml)给出跨组前置。各票的 Verification 列出验收设计，执行记录见计划及复盘。阅读时可从 6.1 开始，也可按目标直接查看。

| Epic | Story | 票据表 |
| --- | --- | --- |
| [E06 项目成果可追溯](tickets/epic-artifacts/epic-artifacts.md) | [6.1 从任一会话找回同名成果](tickets/epic-artifacts/tickets/story-catalog.md)<br>[6.2 核对旧稿、来源与复用记录](tickets/epic-artifacts/tickets/story-lineage.md) | [依赖](tickets/epic-artifacts/tickets/tickets.toml) |
| [E07 共享工作台可安全续作](tickets/epic-continuity/epic-continuity.md) | [7.1 在共享工作台区分操作和观察](tickets/epic-continuity/tickets/story-operator.md)<br>[7.2 重新打开时回到同一个问题](tickets/epic-continuity/tickets/story-resume.md)<br>[7.3 停止或重连后核对原操作](tickets/epic-continuity/tickets/story-reconcile.md) | [依赖](tickets/epic-continuity/tickets/tickets.toml) |
| [E08 一个入口引导创作](tickets/epic-guidance/epic-guidance.md) | [8.1 从讨论和研究走到可用简报](tickets/epic-guidance/tickets/story-guide.md)<br>[8.2 从选定简报形成并行设计分支](tickets/epic-guidance/tickets/story-design.md)<br>[8.3 在阶段收尾选择是否追问](tickets/epic-guidance/tickets/story-grill.md) | [依赖](tickets/epic-guidance/tickets/tickets.toml) |
| [E09 每版都有可解释的反馈](tickets/epic-evidence/epic-evidence.md) | [9.1 保存设计稿后查看分层与机制证据](tickets/epic-evidence/tickets/story-evidence.md)<br>[9.2 机制变化后阅读支柱建议](tickets/epic-evidence/tickets/story-pillars.md) | [依赖](tickets/epic-evidence/tickets/tickets.toml) |
| [E10 在聊天中选材和回读](tickets/epic-studio/epic-studio.md) | [10.1 在三栏工作台找到并继续流程](tickets/epic-studio/tickets/story-studio.md)<br>[10.2 引用和下载指定产物版本](tickets/epic-studio/tickets/story-mention.md)<br>[10.3 在授权任务内自动取得公开资料](tickets/epic-studio/tickets/story-materials.md) | [依赖](tickets/epic-studio/tickets/tickets.toml) |
| [E11 从一版设计到一份交付](tickets/epic-delivery/epic-delivery.md) | [11.1 从一版 GDD 匹配可交付组合](tickets/epic-delivery/tickets/story-match.md)<br>[11.2 低消耗预审并定位冲突](tickets/epic-delivery/tickets/story-preflight.md)<br>[11.3 登录者亲签所见版本](tickets/epic-delivery/tickets/story-owner.md)<br>[11.4 独立重读历史签认交付](tickets/epic-delivery/tickets/story-export.md) | [依赖](tickets/epic-delivery/tickets/tickets.toml) |

## 使用本轮规划

本轮 BMAD 目录为 `_bmad-output/initiative-local-01-workflow`。查看票据时显式指定此目录。保留原工作区的默认选择。

[OQ-5 已确定](acceptance-contract.md)，所有登录者均可手动签认和导出。实际受邀访问及语义预审的验收条件见 [7.1](tickets/epic-continuity/tickets/story-operator.md#notes) 和 [11.2](tickets/epic-delivery/tickets/story-preflight.md#notes)。登录者核实实际材料后亲自签认。导出需单独发起。
