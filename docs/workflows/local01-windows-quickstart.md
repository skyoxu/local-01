# 在 Windows 安装 Local 01

## 首次使用

准备 Windows x64、64 位 Python 3.12 和浏览器，建议使用 Edge。本地工作台已包含网页资源，无需另外安装 Node、Godot、BMAD、全局 OpenCode 或 Cloudflare。

1. [下载 main 分支源码](https://github.com/skyoxu/local-01/archive/refs/heads/main.zip) 并完整解压到本机可写目录。也可以使用下方 Git 命令获取仓库。
2. 在能看到 `workbench` 文件夹的根目录双击 **安装工作台.pyw**。首次运行会从 GitHub Releases 下载约 105 MB 的工具包，校验后自动打开工作台。请预留约 500 MB 可用空间。
3. 默认使用 ChatGPT 订阅。在新打开的工作台里点「登录 Local 01 的 ChatGPT」，本人在授权窗口完成登录。已登录时按钮隐藏。如需 API 模式，按 [连接与模型配置](../../README.md#opencode-连接与模型) 设置本机文件并刷新。工作台只使用指定的模式。
4. 新建测试项目，确认项目执行器为 OpenCode。发送一条短消息后在同一会话追问。实际对话需要访问 OpenAI 并使用账号额度，账号需支持工作台指定的 GPT-6.2 Sol。只检查安装和打开页面无需发送消息。

以后双击 **GDD 工作台.pyw** 即可。再次打开 **安装工作台.pyw** 会检查现有工具，校验通过后直接启动，不会重复下载。无需管理员权限。

## 使用 Git 或命令行

如果你已经同步了仓库，直接在仓库根目录运行最后一行即可。未关联 `.pyw` 时，可用 PowerShell 运行以下命令。只有 Python 启动器的电脑可将 `python` 换为 `py -3.12`。

```powershell
git clone --branch main https://github.com/skyoxu/local-01.git local01
Set-Location .\local01
python -B '.\安装工作台.pyw'
```

## 连接受限时

从 [GitHub Releases 的工具包附件](https://github.com/skyoxu/local-01/releases/download/local01-tools-20261216/Local01-Windows-Tools.zip) 下载 `Local01-Windows-Tools.zip`，原样放在 `安装工作台.pyw` 旁边，再双击安装。无需手工解压工具包。也可以从另一台电脑复制同一文件。此方式只需在安装前准备好源码和工具包。

安装器固定使用 [local01-tools-20261216](https://github.com/skyoxu/local-01/releases/tag/local01-tools-20261216)，内含专用 OpenCode 2.5.0 和七项 GDS 0.7.2 工作流。ZIP 的 SHA-256 为 `a0496d32b89316de32953c8920d0fc4fec61f029fa34255e7e0c0b151f51e361`。安装器会自动核对压缩包、可执行程序和工作流清单。

## 常见问题

- 如提示下载失败，请检查能否访问 GitHub 及其 Release 附件下载域名，或使用上面的离线方式。
- 如提示已有目录校验失败，先确认工作台没有运行中的任务并关闭服务。将提示中的异常工具目录移到仓库外，再运行安装器。请保留个人项目和凭据。不要关闭校验或替换成全局程序。
- 工作台仍使用 `logs/local01/tooling/opencode-v2.5.0-shared-auth` 和 `logs/local01/tooling/gds-0.7.2` 两个原有工具目录。默认项目保存在 `gdd-projects`。新机安装不复制项目、授权和会话，亦不会开启公网访问。
- 如需更新已克隆的仓库，先检查本地修改和当前分支。确认任务空闲后运行 `python -B -m workbench stop`，在 `main` 上执行 `git pull --ff-only origin main`，然后重新运行安装器。专用构建与认证隔离详见 [ADR-0034](../adr/ADR-0034-local01-shared-chatgpt.md)。
