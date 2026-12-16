# ADR-0034 Local 01 的 ChatGPT 授权按工作区复用

状态为已接受。范围为 Local 01 中通过 OpenCode 执行的项目聊天与公开领域研究。本决策更新 [ADR-0033](ADR-0033-local01-opencode-public-research.md) 的 OAuth 存储范围。

## 决定

将原生 OAuth 数据存到当前 Windows 用户的 Local 01 私有目录下。每个工作区由其规范路径派生的 ID 选择独立的 `credential.sqlite3`。授权由项目专用 OpenCode 的官方浏览器入口取得。工作台只查看 OpenCode 的公开连接状态。Windows 任务目录、原生会话 ID、会话数据库、研究检查点和证据在原作用域内继续保存。

OpenCode v2.5.0 源码中，`Credential` 和会话默认使用同一个 SQLite 连接。项目专用构建在明确收到 Local 01 路径时，只将 `Credential` 的读写和刷新锁指向工作区凭据目录。凭据表由原生 SQLite 层创建。同一工作区的多个进程沿用 OpenCode 自带的刷新互斥与重读。这个数据库没有会话表。工作台发起 OAuth 之前核对原生连接状态。首次授权使用工作台入口，已有任务继续沿用各自原生会话。

补丁只用于从官方 v2.5.0 提交 `e6b216fd824d02493c7696e0dd012ddead3e6135` 构建的 Windows 文件。Local 01 校验文件内容与单链接条件后才启动。任务原有的默认拒绝策略、搜索范围、技能核验、回包模型核验和 CLI 所有权检查继续适用。

## 2026-12-11 模型范围更新

用户决定将 Local 01 的 OpenCode 调用统一到 GPT‑6.2 Sol。普通聊天、公开领域研究、设计任务分派、GDS 技能及其他通过 OpenCode 执行的任务，每轮都使用所属工作区的 ChatGPT OAuth 登录。工作台在发送前核对原生会话绑定的模型，并验证该轮完成回包的模型身份。登录或指定模型不可用时保留原操作的未发送回执，供恢复后重试。Codex 执行器仍使用自己的模型配置。

## Windows 工具包分发（2026-12-16）

经仓库所有者授权，将专用 OpenCode 2.5.0、七项 GDS 0.7.2 工作流及其许可作为 `Local01-Windows-Tools.zip` 发布到 [local01-tools-20261216](https://github.com/skyoxu/local-01/releases/tag/local01-tools-20261216)。该标签指向构建说明所在的提交 `4de35d0`，安装器随 main 源码提供。附件不包含账号凭据、工作区项目或会话。

仅本机入口 `安装工作台.pyw` 使用 `workbench/install_tools.py` 安装。优先检查已安装的工具，再使用仓库根目录的同名 ZIP 或从固定的 Release 下载。解压前检查大小和 SHA-256，安装前复核程序与工作流的摘要。校验失败保留已有目录，不覆盖原文件。更新时使用新标签并同步审核安装器固定的版本、大小和摘要。安装过程不改变登录方式或公网访问设置。

## 构建来源

`workbench/tooling/opencode-v2.5.0-credential-store.patch` 是唯一的 OpenCode 原生改动。按照 v2.5.0 的 Bun 1.4.4 和锁文件安装依赖，用 `git apply --unidiff-zero` 将补丁应用到官方源代码，再以 `OPENCODE_VERSION=2.5.0` 运行 `bun run packages/cli/script/build.ts --single --skip-install --skip-web-ui --skip-ripgrep --outdir=<fresh-local-directory>`。构建产物位于本地忽略目录，运行入口使用 `logs/local01/tooling/opencode-v2.5.0-shared-auth/opencode.exe`，校验值在 `workbench/opencode_native.py`。更换构建产物时需要先通过原生隔离和模型范围验收。

[OpenCode v2.5.0 发布记录](https://github.com/anomalyco/opencode/releases/tag/v2.5.0) · [原生凭据实现](https://github.com/anomalyco/opencode/blob/v2.5.0/packages/core/src/credential.ts)
