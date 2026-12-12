# Studio v1 实施 SPEC

依赖同目录子 PRD、既有项目聊天计划及 ADR-0031。小节各自验证后本地提交。

1. workbench-ui/build.mjs 将本机客户端打入 workbench/web 下已有的 workspace-request.js 和 workspace.css，原版源码在 src/live 中。正式资源随仓库提交，缺失 dist 仍可正常启动。保持原 CSP、会话票据和 API。由 workbench/tests 验证资源交付与旧入口回退。
2. workbench-ui/src/live 下组合 React 分栏、搜索、摘要和真实项目控件。沿用 workbench/web/workspace.js、project-chat.js 和 project-chat-children.js 持有的节点和事件，不复制认证数据、原生会话状态或构造新发送协议。界面切换复用已挂载节点，分隔条支持键盘。消息按纯文本展示。摘要和搜索在项目变化后不得保留上一项目的可选结果。
3. 从 GDD 工作台.pyw 进入，检查窄屏、主子区域、项目切换、历史、发送回执与续接。使用测试专用内容。记录 Edge 核对和自动测试的范围。

## 验收条件
- AC1 Given 已配对的本机页面，When 切换 Studio 和原版，Then 同一项目、输入、任务、历史及活动回执均保留，无新增请求派工。
- AC2 Given 选中项目并加载历史，When 搜索、切换对话或查看摘要，Then 只使用当前授权范围内的数据，切换项目时清空上一项目摘录。
- AC3 Given OpenCode 可用，When 通过主输入框发送两条相互依赖的合成消息，Then 第二条能接续首条，重开后仍可见两条记录。错误和停止只能按原回执呈现。
- AC4 Given 有真实子会话，When 打开、收起、重开，Then 仍使用原任务绑定和独立输入，未触发额外发送。
- AC5 Given 缺少预览 dist 或没有有效配对，When 打开，Then 既有入口可用且未配对时不能访问项目数据。
- AC6 Given 已授权的正式受邀页面，When 打开 https://local01.example.invalid/，Then 默认显示 Studio 并可切回原版。保留受邀身份校验、登录限制、原会话与共享到期时间。隔离测试入口及其他域名不激活 Studio。

## 交付记录

首次单独静态路由方案要求重启已绑定正式共享的本机服务。6f686e4 改用原有静态入口，撤销临时路由，保留网关绑定和原到期时间。d8c25be 完成错误文案、历史定位和窄屏回读。验收证据在 logs/local01/studio-v1/edge-1212.md。
