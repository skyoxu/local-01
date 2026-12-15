# Local 01 受邀访问

遵循 [ADR-0035](../../docs/adr/ADR-0035-local01-invited-access.md)。本机启动器不会自动开放外网。选择下面一种模式，二者互斥。

- 正式工作台使用当前运行的默认桌面实例、全部可见项目、既有模型额度和导出功能。远程移除项目也会影响本机列表。模型账户的重新登录仅在本机操作。H1 仍由创作者本人核对实际版本并决定。邮箱或浏览器被接管会暴露这些权限，请只在自己的设备上使用。
- 隔离验收区只包含临时样例和本次创建的测试项目，仅可扫描、打开和新建。请勿在验收区输入真实资料。切换时请刷新原页面，两个工作区的数据不会相互导入。

## 本机和公网的操作名额

本机配对的网页和本机 CLI 可以编辑，不占公网名额。本机显示「已连接 · 本机」。每轮第一位通过验证的公网用户显示「已连接 · 主操作人」，其余公网用户显示「只读观察」。两端共用项目，建议避免同时编辑同一个版本。观察者仍可按既有条件手动签认和导出。

关闭标签、断网或重启不会转让公网名额。需要换人时，由本机或公网主操作人明确点击「结束本轮操作」，所有页面都要重新登录。升级时仅清除旧版本的本机占位。

## 本机邀请管理

在主机双击仓库根目录的 **邀请管理.pyw**。单独的临时回环端口使用一次性票据配对，闲置半小时后自动退出。勿分享本机页面地址。公网入口不提供这个页面。

1. 初次准备时保留 gateway.json 中唯一所有者，将控制台中核对过的账户 ID、应用 UUID 和仅用于此应用的策略 UUID 写到同目录下的 policy.json，键名分别为 account、application、policy。不要放入令牌。部署保留原 EMAIL_HASHES 且逐次验证访客哈希的 Worker，使用支持邀请名单的正式网关。
2. 点击「绑定 Cloudflare」。使用仅限目标账户的 Access 应用和策略编辑令牌，复制后立刻在本机窗口点「验证并保存」。若剪贴板隔离，可在原生窗口的掩码输入框粘贴后验证。关闭剪贴板历史和同步，勿粘贴到聊天。程序只向 Cloudflare 官方 API 发起请求，仅在应用标识、受众、绑定、会话和精确名单均核对通过后写入 Windows 凭据管理器。返回页面刷新。
3. 填写完整邮箱，点击「添加邀请」。看到「已同步」后复制工作台链接，自行交给对方。此操作不发送邮件，不会启动或延长共享。受邀者与所有者共用正式资料、执行器额度、编辑、项目移除和导出权限。仅邀请可信测试者。
4. 点击「移除」并确认。已运行新版网关时，后续请求将被本机拒绝。若提示待同步，排除网络或凭据问题后点击「同步名单」，名单会统一核对所有待处理变更。若发生冲突，请核对控制台专用策略。不要通过手动启用访客或放宽策略来排错。已签发的 Cloudflare 登录状态可能仍然有效，本机继续检查邀请状态。重新邀请后可能需要重新登录。
5. 如需撤销同步权限，在 Cloudflare 撤销专用 API 令牌，并清理 Windows 凭据管理器中对应的 Local01/Access 凭据。已生效的邀请需要单独撤回。如从旧网关迁移，在首次重连前保留原截止时间。必要时用专用 Python 运行 `-B -m workbench.owner_access --until <原截止时间的Unix秒数>`。有效期内取两个截止时间中较早的一个。

## 启停正式工作台的 72 小时连接

先双击仓库根目录的 **GDD 工作台.pyw**，等正式工作台就绪。停止隔离连接器和隔离网关后，双击同目录的 **Cloudflare 连接器.pyw**。窗口初始状态为离线，打开窗口不会开放公网。管理邀请时单独双击 **邀请管理.pyw**。

本机目录分工如下。

| 位置 | 用途 |
| --- | --- |
| `runtime/venv/` | 连接器面板和邀请管理共用的 Python 3.12 环境 |
| `runtime/cloudflared/cloudflared-windows-amd64.exe` | 专用隧道程序，启动前校验固定 SHA-256 |
| `config/cloudflare-until.json` | 本机共享截止时间，以 Unix 秒记录。重开窗口沿用仍有效的截止时间 |
| `%LOCALAPPDATA%\Local01-Invited\` | 生效的网关、策略配置和邀请名单，分别为 `gateway.json`、`policy.json`、`invitations.json`。令牌继续使用 Windows 凭据管理器 |
| `config/invited-emails.json` | 仅迁移后的旧名单存档，运行时不读取。增删邮箱使用邀请管理页面 |
| `logs/` | 日志、验收记录及临时测试文件 |

`runtime/` 和 `config/` 不进入 Git。迁移时如果保留了 `runtime/rollback/venv/`，它仅用于恢复原安装，启动器不会使用它。请勿将这些本机文件上传或作为日志清理。

在 Cloudflare 控制台选定对应专用隧道，复制 Windows 连接命令，确认共享范围和截止时间后，点击窗口中的 **Resume until** 继续原有效期，或在没有有效期时点击 **Use copied tunnel command** 开启新的 72 小时共享。不执行安装命令。面板在本机核对隧道标识，清空当前剪贴板并以内存环境变量传给已核对版本的连接器。不要开启剪贴板同步或将令牌贴入聊天。窗口显示 Online 和北京时间截止点后，使用受保护的 Worker 首页，按提示完成邮箱验证。连接器版本更新后应先验证官方发行包并复核代码中的摘要。

从首次注册连接起计 72 小时，重连不延长。关闭窗口或选择 **Stop sharing and close** 可提前终止。关机、退出登录、原工作台退出或更换实例会中断开放，不自动重启或续期。浏览器的登录会话时长独立于这个窗口。停止共享后已派发的任务可能仍在运行，已下载的数据不会收回。

入口采用 [workers.dev](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/) 和 [Workers VPC Service](https://developers.cloudflare.com/workers-vpc/get-started/)，无需购买域名。Cloudflare 建议将 workers.dev 用于个人、非关键用途。VPC 尚在 Beta，当前对各 Workers 套餐开放，正常 Workers 请求量及 Access 用户仍受各自套餐限制。若租户不支持必要功能或提示付费，保持入口关闭。工作台启动器不自动开启公网服务。

## 先配置身份，再连接主机

1. [开通 Zero Trust](https://developers.cloudflare.com/cloudflare-one/setup/) 时，即使选择 Free 也需要提供付款资料。请账户所有者先核对超额扣费条款并自行决定是否激活。激活后，确认当前账户有 Workers、Access、Tunnel 与 Connectivity Directory Admin 权限。选定个人 workers.dev 子域和全新专用 Worker 名称。先创建无任何绑定、仅拒绝请求的 Worker。可在控制台编辑器使用下方内容。关闭预览和版本 URL，保持无自定义路由，关闭请求体及标头日志。
2. 在 Workers & Pages 选中该 Worker，进入 Access，选择 Protect this Worker behind Access 和 **All traffic**。用专属策略，仅一个 Allow，Include 仅选 Emails，逐一输入受邀的完整邮箱。删除自动生成的宽泛许可，不使用邮箱后缀、Everyone、账户成员、Bypass、Service Auth 或额外 Allow。检查无优先级更高的同主机或路径应用。详见 [Worker 访问保护](https://developers.cloudflare.com/workers/configuration/cloudflare-access/) 和 [规则合并方式](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/)。
3. 初始仅一个所有者邮箱。应用和专属策略选择 One-time PIN 邮箱验证、72h 会话、关闭独立 MFA。保持管理账号、App Launcher 和组织级设置不变。正式工作台不使用验证器登记链接。记录团队短名及应用 AUD，不要误用应用 UUID。
4. 在 Networking > Tunnels 建立一条新的远程管理 Cloudflared 隧道。不要创建公开域名路由、网段路由、Quick Tunnel 或 Windows 自启动服务。记下 Tunnel ID。正式连接请使用上面的临时窗口。不要将令牌放入仓库、命令行参数、聊天、截图或普通配置。
5. 在 Connectivity Directory 新建 **HTTP VPC Service**，选定刚创建的隧道，仅绑定 IPv4 `127.0.0.1` 的 HTTP `18765`，记录单独的 Service ID。禁止 VPC Network、直接绑定任意网段、绑定桌面端口 8765 或新增其他上游。[VPC 实际连接目标由服务配置决定](https://developers.cloudflare.com/workers-vpc/api/)，所以必须在控制台回读确认。若控制台要求先连接隧道，保持无路由且网关关闭，使用下方连接器命令，核验后再继续。

```js
export default { fetch() { return new Response(null, { status: 403 }); } };
```

## 私有配置和离线校验

在仓库外创建只允许当前操作者读取的目录，例如 `$env:LOCALAPPDATA\Local01-Invited`。将以下字段写入其中的 `gateway.json`，替换全部示例值，使用 UTF-8 编码和小写邮箱。示例不含真实地址或凭据。

```json
{
  "hostname": "sample.personal-test.workers.dev",
  "team_name": "your-team-slug",
  "audience": "<64 lowercase hexadecimal characters>",
  "emails": ["invited@example.org"],
  "tunnel_id": "<dedicated tunnel UUID>"
}
```

在仓库根目录使用 PowerShell 和 Node.js 22 以上版本。每次生成均使用新目录。`build` 只生成 Worker 和 Wrangler 配置，`check` 只核对本地内容。不要把哈希名单或部署包放入版本控制。

```powershell
$private = Join-Path $env:LOCALAPPDATA 'Local01-Invited'
$config = Join-Path $private 'gateway.json'
$bundle = Join-Path $private 'bundle-01'
$serviceId = Read-Host 'VPC Service ID'
node --test workbench/cloudflare/worker.test.mjs workbench/cloudflare/configure.test.mjs
node workbench/cloudflare/configure.mjs build $config $serviceId $bundle
node workbench/cloudflare/configure.mjs check $config $serviceId $bundle
```

生成后核对 `wrangler.json` 中的 Worker 名称、生产主机、Access AUD、预览关闭及唯一的 `LOCAL01` 服务绑定。仅在已有官方 Wrangler 登录且目标账户正确时，从部署包目录执行 `wrangler deploy --config wrangler.json`。也可在控制台把生成的 `vars` 作为文本变量，绑定对应的 VPC Service 并上传 `worker.mjs`。部署后回读 Access 的 All traffic、邮箱和会话规则再继续。部署包不会修改、读取或证明远端策略。Worker 每次请求核对 Access 身份和邮箱哈希，并把原始签名交给本机网关[独立校验](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/)。

## 启动、验收和撤回

首次安装时，在仓库根目录准备专用 Python 3.12 环境。

~~~powershell
py -3.12 -m venv runtime\venv
.\runtime\venv\Scripts\python.exe -B -m pip install --only-binary=:all: -r workbench/requirements-invited.txt
~~~

将来源和摘要均已核验的 Windows 连接器置于上表指定路径，文件摘要须匹配 `workbench/owner_access.py` 中的 `TOOL_HASH`。如需验证，使用该环境的 Python 运行 `-B -m unittest workbench.remote_runtime_tests workbench.invited_tests workbench.shared_tests workbench.owner_access_tests workbench.invitations_tests workbench.invitation_page_tests workbench.invitation_sync_tests`。集成测试使用临时工作区和测试身份。

### 仅用于隔离验收的独立入口

以下方式只启动隔离服务，不能同时运行正式网关。

```powershell
.\runtime\venv\Scripts\python.exe -B -m workbench.invited --config "$env:LOCALAPPDATA\Local01-Invited\gateway.json"
```

隔离连接器应在受控测试窗口内临时运行，保持与正式工作台分离。

- 从外部网络使用 Edge 的独立 InPrivate 窗口访问专用验收 HTTPS 地址。未登录和未受邀账户访问首页、脚本、API 均不能看到工作台。未获授权的邮箱不能进入工作台。公开隧道主机和预览 URL 必须不存在。
- 用受邀账户完成邮箱验证，核对页面显示“隔离验收区”和纸船谜题样例。新建一个虚构项目，重新扫描并打开。确认无正式项目或本机登录按钮。正常退出网关后临时目录会清除，重启只保留重新生成的样例。记录结果和时间，避免保存令牌、请求正文或项目内容。
- 如未通过任一检查，立即停止连接器及网关。不要放宽 Host、Origin、JWT、邮箱限制 或配对要求。网络恢复后再重新验证。
- 撤回时先在两个窗口分别按 Ctrl+C。在 Cloudflare 撤销相应 Access 会话并更新精确邮箱策略，确认本机记录同时失效。若已无人受邀，保持停止并禁用 Worker 路由。若令牌可能泄漏，轮换隧道令牌。已经查看或下载的资料无法收回。

## 受邀登录排查

先在原浏览器直接打开邀请管理页复制的 HTTPS 工作台首页，不带任何参数。确认本机页面显示已同步，核对 Access 登录记录中的时间和决定。已有登录成功且能正常进入时无需删除再邀请。不要提交验证码、跳转链接、会话或令牌。

包含排查编号的 Worker 版本会在拒绝时给出以下信息。旧版本仅显示 invitation_required，不能据此确定原因。

- R1 表示请求格式或来源不符合入口要求，R2 表示缺少有效格式的签名断言，R3 表示 Access 受众或配置有误。
- G1 或 G2 表示无法读取身份或邮箱。G3 表示到网关的请求异常，G4 表示网关拒绝签名或访客资格，G7 表示网关返回了意外状态。
- G5 表示网关未返回符合格式的批准摘要，G6 表示邮箱摘要不一致。请检查目标实例和部署版本，不要放宽名单。

## Local 01 独立域名

原 Worker 域名仍是 gateway.json、邀请名单和部署生成器使用的主机标识。保留原值。
域名激活后，在原 Access 应用中加入精确主机 gdd.example.invalid，核实受众、邀请策略和会话时间未变。
检查新版 Worker 和本机网关均已加载，再在同一 Worker 上绑定此自定义域名。保持原 workers.dev 入口。
新旧地址各自登录配对，沿用同一共享截止时间。切换时只需恢复原时限，勿延长或为隧道新增公开路由。
验证未登录访问受限、已邀请用户可以从两个地址分别进入。回退时先解除新增 Worker 域名绑定，再移除该主机的 Access 配置。
