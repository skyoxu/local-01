---
title: "在 Local 01 接通 OpenCode 公开领域研究"
type: feature
baseline_commit: 7e5819f
status: in-review
---

<frozen-after-approval reason="用户已要求接通 OpenCode 公开研究">

## 目标

从原有项目发起公开研究时，OpenCode 处理各阶段的模型回复。工作台仅在允许搜索的阶段通过 OpenCode 2.5.0 原生接口搜索。每条引用仍须对应本任务实际取得的 HTTPS 链接。

## 边界

- 沿用 AD-3、AD-4 和 ADR-0031。保留原生会话、项目、任务、提交和创作者确认归属。
- ChatGPT 登录只用于模型。搜索只向 TinyFish 提交创作者明确填写的公开主题，使用本次搜索的真实回执。阶段确认和存稿不搜索，普通模型工具仍默认拒绝。
- 遇到登录、模型或搜索不可用时，在原任务展示真实原因，不换执行器，不新增后台自动调用。

</frozen-after-approval>

## 实施与验收

- [x] 服务绑定任务专用的 ChatGPT 模型和固定搜索提供方，核对结果归属与来源，并继续使用原阶段验证器。
- [x] 工作台和 CLI 能进入同一个研究任务，明确提示登录、状态、失败与继续操作。
- [x] 在隔离工作区核对真实搜索和原生会话；生成覆盖不可用时注明真实原因。
- [x] 在普通聊天、Codex 研究、跨项目和候选保存路径覆盖回归。

## 本轮验证

- Windows 独立安装使用 OpenCode 官方 2.5.0 文件，单硬链接和发布哈希均通过。ChatGPT OAuth 在隔离合成任务里建立。 该任务以同一原生会话完成范围确认、行业、竞品、监管、技术趋势和综合预览。首个搜索阶段返回 10 项原生 HTTPS 结果，草稿有 5 条通过核验的引文。 [范围、搜索与引文](../../logs/local01/verification/opencode-research-native-first-turn/native-chatgpt-citation-verification.json) · [其余阶段](../../logs/local01/verification/opencode-research-native-first-turn/native-chatgpt-research-after-authority-query.json)
- 合成任务确认保存综合预览后，OpenCode 原生回执是 `provider.content-filter`，最终文件未生成。工作台会保留此前已核验的综合预览并展示拦截原因。
- 真实 Edge 通过正式启动器连接隔离工作区。项目主对话可以发起公开研究，显示对应任务、登录及重试动作；重开回读同一对话及任务。素材、访谈、核验、签认和导出保留各自的项目回执与原控制器。
