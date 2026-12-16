# ADR-0038 本机 OpenAI API 优先，ChatGPT 订阅备用

状态：已采纳。补充 ADR-0031、0033、0034。替代仅允许 OAuth 的连接选择约定，保留指定模型、原生会话归属和技能白名单。

每次派工先读取本机 runtime/openai.local.json，只接受 provider.openai.options 中的 baseURL 和 apiKey。未配置时不请求外部地址。配置有效时通过 HTTPS 读取模型目录，不跟随重定向，不附带对话或项目内容。要求目录列出工作台固定模型。查询失败、未授权、未列出该模型时回到原有工作区订阅路径。API 连接并不证明有实际生成额度，模型请求失败后不跨账户重发。

OpenCode 使用进程内环境变量 OPENAI_API_KEY 和 OPENCODE_CONFIG_CONTENT。仅转换指定的地址到 v2 的 providers.openai.settings.baseURL，不允许从配置加载插件、改写工具权限或改变指定模型。API 进程不挂载订阅凭据库，订阅进程不注入 API 地址或密钥。任务目录与历史会话保持原有隔离和模型绑定。读回和分支复制不触发外部探测。

第三方兼容地址会接收发送给模型的项目上下文及其专用密钥。需要使用者在本机明确填写受信任的地址和对应密钥。示例文件不含密钥，本机文件由 Git 忽略。
