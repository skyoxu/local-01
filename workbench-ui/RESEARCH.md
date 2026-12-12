# 桌面工作台交互研究与选型

2026-12-12 · ADR-0031 · 先做通用交互，再匹配业务。以下分开记录实见界面、文档依据和模板决定。产品可能按地区、套餐和版本分批更新。

## 可核对的观察

| 入口 | 从哪里开始，如何返回 | 本次证据边界 |
| --- | --- | --- |
| ChatGPT | 左上角控制侧栏，新聊天在侧栏上部，空会话中央是标题和圆角输入框，加号在左。搜索从侧栏或 Ctrl/Cmd + K 打开，按内容类型过滤，命中标题、正文或文件，点结果进入对象。长报告可以展开阅读、查来源。 | [公开首页](https://chatgpt.com/) 在 Edge 未登录状态观察到宽约 260px 的侧栏。登录后搜索和报告分别见 [搜索帮助](https://help.openai.com/en/articles/10056348-finding-your-chats-projects-and-files-in-chatgpt) 和 [研究帮助](https://help.openai.com/en/articles/10500283-deep-research-in-chatgpt)。 |
| Gemini | 菜单展开后可搜索或回到置顶和近期会话。悬停显示更多操作。深度研究先修改计划再开始，完成后打开报告。左边继续对话，右边画布阅读和编辑。 | Edge 显示地区不可用。依据 Google [会话](https://support.google.com/gemini/answer/13666746?co=GENIE.Platform%3DDesktop&hl=en)、[研究](https://support.google.com/gemini/answer/15719111?co=GENIE.Platform%3DDesktop&hl=en)、[画布](https://support.google.com/gemini/answer/16047321?co=GENIE.Platform%3DDesktop&hl=en) 的桌面文档。 |
| Manus | 项目边上的加号创建容器。主任务交代简报，每个并行任务可点入、反馈和查看独立结果。单条回复下的分支沿用此前历史。Wide Research 则汇集多路研究，不能与独立对话混为一谈。 | Edge 到达登录界面。依据官方 [起步](https://manus.im/docs/introduction/quickstart)、[并行任务](https://manus.im/docs/features/parallel-tasks)、[分支](https://manus.im/docs/features/branch) 和 [广泛研究](https://manus.im/docs/features/wide-research)。 |

## 通用原型的交互决定

1. 初次展示一段有成果的对话，点新聊天能看到居中空状态。首次发送后输入框贴底，大段内容只滚动消息区。输入法选字时不提交，Shift + Enter 换行。
2. 左栏可收成图标轨，也可拖边调整，窄屏用抽屉。分组可收起。悬停或键盘聚焦时会话才露出更多菜单。项目和对话各有入口。
3. 搜索覆盖当前示例工作区。先列近期，输入后显示匹配片段，按类型过滤，方向键选择，Enter 跳转，Esc 返回。子对话结果直接打开对应页签。
4. 主消息内用紧凑条目展示任务入口和摘要预览。点开才出现右侧区域，可以放大、关闭、重新打开。摘要可回跳原消息，子智能体单独输入和切换。关闭不丢草稿，分支不携带子对话。
5. 两栏拖动、摘要页签、子智能体页签共用一个阅读区是本模板的组合决定。没有将这些细节归因于三家相同的产品行为。没有业务接口的功能留空，不展示虚构的登录、分享或模型结果。

## GitHub 筛选记录

星数为本次 GitHub 页面近似值，用于判断社区规模。授权按具体包核对，采用锁文件和本地构建。

| 库 | 星数 | 复用范围 |
| --- | ---: | --- |
| [assistant-ui](https://github.com/assistant-ui/assistant-ui) | 13.6k | MIT，React 会话、消息与滚动容器，使用外部状态，无需改用其托管服务。 |
| [Radix Primitives](https://github.com/radix-ui/primitives) | 19.8k | MIT，菜单、弹窗、焦点管理、Esc 和键盘导航。 |
| [cmdk](https://github.com/dip/cmdk) | 13.3k | MIT，搜索框、结果列表和键盘选择。 |
| [react-resizable-panels](https://github.com/bvaughn/react-resizable-panels) | 5.5k | MIT，可拖动的分栏与键盘分隔条。 |
| [shadcn/ui](https://github.com/shadcn-ui/ui) | 130k | MIT，参考其组合方式，直接用底层包，避免引入整套样式工程。 |
| [Open WebUI](https://github.com/open-webui/open-webui) 和 [LibreChat](https://github.com/danny-avila/LibreChat) | 161k / 48.1k | 完整应用有自己的后端与会话约定，仅比较，不移植代码、账户或数据库。 |
