# ADR-0033 OpenCode 公开研究使用受限的原生搜索

- 状态：已接受
- 范围：Local 01 的 `gds-domain-research`。涉及 [AD-3、AD-4](../../_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md) 和 [ADR-0031](ADR-0031-security-profile-host-safe-default.md)。

## 决定

OpenCode 研究任务用自己的 ChatGPT OAuth 登录和 `openai/gpt-6.2-sol`。工作台在搜索步骤通过 OpenCode 2.5.0 的本地搜索接口调用固定的 TinyFish，只发送创作者明确提供的公开主题及该步骤的检索目标。模型收到已筛选的 HTTPS 结果和限长摘要，引用核验仍随后逐条比对实际返回的网址。范围确认和最终存稿不调用搜索。

同一个研究任务的所有步骤按原任务、原生会话和检查点继续。模型工具仍默认拒绝。工作台必须从原生接口看到唯一允许的搜索提供方；不满足时保存原任务状态并说明原因。ChatGPT 登录使用 [ADR-0034](ADR-0034-local01-shared-chatgpt.md) 定义的 Local 01 工作区凭据存储。

## 影响

ChatGPT 套餐用于模型回合。TinyFish 接收明确公开的搜索词。搜索前保存该次尝试的提供方、阶段和提交意图。任务的未派发状态表示模型输入还未发送。已开始的搜索可能在停止后返回，本次任务不会因此再调用模型。已有 Codex 缓存搜索和报告格式继续走原合同。

## 普通聊天

项目执行器为 OpenCode 时，普通对话也显式选择 openai/gpt-6.2-sol，验证同一原生会话的模型和返回身份。每条对话沿用该会话的独立任务配置。普通聊天和公开研究复用创作者在 Local 01 工作区完成的原生 OAuth 登录。普通聊天继续禁止工具、技能和公开搜索。

未登录或指定模型不可用时，工作台保留原消息及未派发记录。创作者可在聊天中重试原操作，沿用相同项目、消息和原生会话。旧免费模型用量失败记录继续可见，可在该会话登录后发送下一条消息。

[OpenCode 搜索文档](https://opencode.ai/docs/websearch/) · [OpenCode 模型提供方文档](https://opencode.ai/docs/providers/)
