---
id: 1
type: story
title: "连接 OpenCode 与 Codex"
parent: epic-execution
covers: ["E02-REQ-01", "E02-REQ-02", "E02-REQ-03", "E02-REQ-04", "E02-REQ-05"]
okrs: ["OKR-1", "OKR-2"]
invariants: ["INV-1", "INV-3", "INV-4", "INV-6", "INV-7", "INV-10"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: ["1.3"]
refined: true
hitl: false
risk: high
---

# 连接 OpenCode 与 Codex

## Description

创作者在项目中选用执行器，并看到归属该项目的进展和可复核结果。

## Requirements

- **E02-REQ-01 — Executor selection:** WHEN the creator starts work, the service shall use OpenCode unless the project selects Codex.
- **E02-REQ-02 (OKR-1) — Execution events:** WHILE a task runs, the service shall report execution events only for the project bound at dispatch.
- **E02-REQ-03 (OKR-2) — Session ownership:** WHEN an executor returns a session identifier, the service shall bind it to workspace, project, role, task, executor, and working directory.
- **E02-REQ-04 — Separate contexts:** WHEN a parent delegates, the service shall create independent execution context containing only the task inputs.
- **E02-REQ-05 — Parent projection:** WHEN a child reports results, the service shall construct the parent payload from verified structured design records.

## Invariants & Boundaries

- 约束 INV-1、INV-3、INV-4、INV-6、INV-7、INV-10。
- 每个可独立验证的小节通过对应核对后做一次单独本地提交，再开始下一小节。

## Verification

- E02-REQ-01。默认项目用 OpenCode，明确选择 Codex 的项目使用 Codex，保留可用模型和明确故障。
- E02-REQ-02。依 r8 §4 第 239 行，从网页发起一般设计任务，在任务仍运行时从执行详情看到逐步累积的答复正文。切换项目时事件只送往原项目。用工作台 CLI 接续原任务和原生会话。默认 OpenCode 与可选 Codex 分别验证。
- E02-REQ-03。分别创建两种原生会话，按身份精确续接；错项目、角色、目录或执行器须拒绝。
- E02-REQ-04。合成断线和未知回执须先核对；子上下文只接受本任务输入。
- E02-REQ-05。有效子结果按结构投影；原始工具文本、复述和无效回包不进入主助手请求或历史。

## References

- parent — [E02 创作执行](../epic-execution.md)
- architecture — [Architecture Spine AD-3 与 AD-4](../../../arch-spine-local-01/arch-spine-local-01.md#ad-3-resume-and-write-identity)
- verification — [验收契约](../../../acceptance-contract.md)
- design — [创作者旅程与界面约束](../../../prd-local-01/prd-local-01.md)

## v8 流式答复核对

`c11711a` 和 `94cf63c` 各接入一种原生增量协议，`eb21570` 收拢执行详情和预览采集。预览按工作区、项目、操作和运行代次匹配，原生文本仅在任务执行详情显示，已有结构化终态、派工及原会话绑定照常验证。真实 Edge 与工作台 CLI 已使用受控协议验证两执行器的一次派工和同会话续接。真实提供方在新版路径上的正向流式验收单列。 [集中实测与剩余项](../../../review-log.md#e021-流式答复回读)

## OpenCode 独立包 Windows 补验

`1f68773` 的正式入口在隔离验收环境使用 OpenCode v2.5.0 的官方 Windows x64 二进制。测试文件通过原单链接检查，Windows 官方 ZIP 摘要、仓库平台包完整性和同一可执行文件哈希均已核对。正式 Edge 的一条小型消息成功进入原生会话。正式 CLI 回读正确的任务与会话，原生错误记录明确给出 `provider.free-limit` 和 HTTP 429。本次仅派发一次，默认模型真实正文及正向续接仍待可用额度；原生 CLI 显式选模的旧正向证据继续单列。 [安装与派发记录](../../../review-log.md#e021-opencode-v250-独立包正向到派发默认模型限额)
