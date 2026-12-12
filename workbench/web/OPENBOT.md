# OpenBot 界面来源

Local 01 采用 [OpenBot 对应提交](https://github.com/CopilotKit/OpenBot/tree/99d26cf65ee58e4b9b12500d33f5cd7fe2bf6944)的三处界面做法。适配内容保留 [MIT 许可声明](OPENBOT-LICENSE.txt)。

- `app/src/lib/sidebar.ts` 提供侧栏展开、折叠和默认展开的交互。工作台在浏览器标签页内保存此状态。
- `app/src/components/ui/message.tsx` 提供消息行、内容槽位及两端对齐。工作台将它们应用于当前项目对话。
- `app/src/components/ui/card.tsx` 提供平面卡框。工作台为当前项目素材设置标题和样式。

界面资源和需要认证的项目 API 由本机工作台服务提供。
