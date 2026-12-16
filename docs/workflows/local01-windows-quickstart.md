# Local 01 在第二台 Windows 电脑上试用

适用于 Windows 11 x64 的本机测试。请准备 Git、64 位 Python 3.12（含标准库和 SQLite）与 Microsoft Edge。以下命令在 PowerShell 中运行。只运行工作台时，可以直接使用仓库里已经构建好的网页，无需安装 Node、Godot、BMAD 或 Cloudflare。

## 首次安装

1. 从可信的原电脑复制 `runtime\transfer\Local01-Windows-Tools.zip` 到新电脑的下载文件夹。只需这一个包。它含有工作台专用 OpenCode 2.5.0、七项 GDS 0.7.2 资源及许可证。这个文件由原设备单独提供，Git 不会下载它。
2. 新电脑请用有仓库读取权限的 GitHub 账户。选择较短的本机目录，在空目录中克隆。已有检出可直接进入其根目录，使用 `git status -sb` 确认分支和本地修改，再按需运行 `git pull --ff-only origin main`。
3. 下面的校验适用于 2026-12-16 在 chatgptPC 生成的这一份包。请在干净检出中执行，不覆盖已有工具。若文件摘要不匹配，请停止并核对来源。

```powershell
git clone --branch main https://github.com/skyoxu/local-01.git local01
Set-Location .\local01
python --version
$tools = Join-Path $HOME 'Downloads\Local01-Windows-Tools.zip'
$expected = 'a0496d32b89316de32953c8920d0fc4fec61f029fa34255e7e0c0b151f51e361'
if ((Get-FileHash -LiteralPath $tools -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expected) { throw 'Check the tools archive' }
if ((Test-Path .\logs\local01\tooling\opencode-v2.5.0-shared-auth) -or (Test-Path .\logs\local01\tooling\gds-0.7.2)) { throw 'Tools already present. Verify before updating.' }
Expand-Archive -LiteralPath $tools -DestinationPath . -ErrorAction Stop
```

若系统只提供 Python 启动器，使用 `py -3.12` 替换下文中的 `python`。工具包使用工作台当前固定的相对路径。保留解压生成的目录结构。

## 验证与启动

在含有 `GDD 工作台.pyw` 的仓库根目录执行。第一条检查程序哈希、文件链接和七项工作流清单，不读取登录内容、不发模型请求。

```powershell
python -B -c "from workbench.opencode_native import _installed_executable; from workbench.gds_registry import GDSRegistry; r=GDSRegistry(); ready=sum(e['available'] for e in r.catalog()['entries']); print('GDS',ready,'/ 7'); from contextlib import ExitStack; c=ExitStack(); c.enter_context(_installed_executable()); c.close(); print('OpenCode verified'); raise SystemExit(0 if ready==7 else 1)"
if ($LASTEXITCODE -ne 0) { throw 'Local tools not ready' }
python -B '.\GDD 工作台.pyw'
```

- 用启动器打开的浏览器标签完成配对。默认浏览器设为 Edge 时会在 Edge 中打开。以后也可以双击已关联 Python 3.12 的启动器。
- 点击「登录 Local 01 的 ChatGPT」，本人在授权窗口完成登录。新设备、新 Windows 用户或新工作区路径需要独立登录。同一工作区内的 OpenCode 任务可以复用这次授权。已有授权时登录按钮会隐藏。
- 新建测试项目，确认项目执行器是 OpenCode。用一条短消息验证正文回复，再在同一会话追问。实际回复使用该账号的模型额度，账号需能使用工作台指定的 GPT-6.2 Sol。只做启动与离线校验时不需要发送消息。
- 默认项目保存在 `gdd-projects`。新机不会继承原机项目、历史和登录。请勿复制原机的用户目录、凭据、会话数据库、虚拟环境或整个日志目录。这个流程不会启用公网访问。

## 常见问题

- 显示“无法验证支持统一登录的 Local 01 OpenCode”时，检查 `logs/local01/tooling/opencode-v2.5.0-shared-auth/opencode.exe` 是否存在并通过上述校验。全局安装的普通 OpenCode 无法替代这个固定版本。不要修改哈希或关闭文件校验。
- GDS 少于 7 项时，检查 `logs/local01/tooling/gds-0.7.2` 有没有多套一层目录。不要编辑原始资源或转换换行符。
- 如需停止本工作区，在确认任务空闲后运行 `python -B -m workbench stop`。更新代码后重新打开启动器。请用 `git rev-parse --short HEAD` 比较两台电脑的代码版本。仅同步 GitHub 会得到已推送版本，工具包只补齐运行依赖。
- 专用构建和认证隔离见 [ADR-0034](../adr/ADR-0034-local01-shared-chatgpt.md)。本机离线包已按 GitHub `ca27db2` 的校验值和七项清单核对。将来版本变更后请按对应版本重新校验。
