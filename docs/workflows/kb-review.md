# 在原稿上核对机制

适用 ADR-0031、0035、0046、0047、0053。沿用 [本机读取器](kb-reader.md) 的固定部署和两套协议。未配置时可继续现有提取、编辑和交付。配置只在工作台服务进程中生效。不要在浏览器、项目或 CLI 请求中提供路径、模式、过滤条件或外部程序。

## E13.1 如何判断差异

只从已保存的当前工作稿和已核实明细定位原行。按句号、分号和部分明确的中英文动作连接词分查，每项仍以完整原行为背景。原文有多个独立动作时，按原序逐项显示。行为拆分是保守的启发式规则，不承诺覆盖所有语法。单次最多 32 项，每项最多 1024 字，超限返回 `invalid_request`，不截断原稿。每项至多显示 5 个候选，截断仍保留 `multiple`。

- `findings` 仅提示逐字引文的可能遗漏或冲突，证据来自当前行和同行核实引文。核对部分中英文条件、否定边界和少数明示效果。重复片段和疑问句不据此判错。没有自动纠错，也不把这些提示计为检索的独立收益。
- `origin` 指访谈提示的触发依据。原句拒绝入包但没有交代去向、格挡时效未写，分别提出本地问题并标记 `source`。原稿已写明跨回合保留时不要求改成清零。外部候选明确提示效果差异时可触发 `candidate`，仅相关或零命中不会自行引发访谈。没有问题时为 `none`。
- 外部正文、出处、候选差异和问题只供阅读。本地生成的待确认问题可由操作者追加到编辑框，需另行编辑和保存。既有访谈只使用原稿及现有访谈上下文。不会自动采用或向首提、签认写入参考。零引用、缺库和并列均不改变原门槛。

## E13.2 网页和 CLI

在工作台选择一条已核实的机制明细后查阅。请求由已配对的当前操作者发送至 `POST /api/kb/review`。沿用工作台的操作者专属产物入口，外部读取前后各检查一次权限、项目修订、工作稿、摘要、提取结果、明细、行和引文。观察者无此权限。CLI 专用的 `/api/kb/scope` 只读已初始化项目，不触发项目恢复。

在 Local 01 根目录的 PowerShell 中，可用已有 `gdd-checks` 回执的 `save_evidence.version_id`、`source.sha256`、`save_evidence.mechanics.result_id` 和其中具体机制及事实的 ID、类型和来源行来复查同一条明细。下例假设已将该回执读到 `$report`，并选择了其中对应的 `$group` 和 `$fact`。将 `$project` 设为当前项目名，使用已启动的工作台。

```powershell
$focus = @{
    version_id = $report.save_evidence.version_id
    sha256 = $report.source.sha256
    result_id = $report.save_evidence.mechanics.result_id
    group = $group.id
    fact = $fact.id
    kind = $fact.kind
    line = $fact.sources[0].line
} | ConvertTo-Json -Compress
$cli = @('-B','-X','utf8','local01_cli.py','kb-review',$project,'--focus-json',$focus)
runtime/venv/Scripts/python.exe @cli
runtime/venv/Scripts/python.exe @cli --action open --key inventory.reject_full@0.1.0
runtime/venv/Scripts/python.exe @cli --action visual
runtime/venv/Scripts/python.exe @cli --action visual-open --key visual.inventory_full@0.1.0
```

`open` 使用候选中的原始 key，`visual-open` 使用视觉候选的 ref。固定 ID 和版本不会自动升级。相同输入独立查两次时外层请求号和读取耗时会不同，重开项的协议 ID 也随请求号变化。逐项比较其余证据和范围字段。

## 定向复验

```powershell
runtime/venv/Scripts/python.exe -B -X utf8 -m unittest workbench.tests.test_kb_review workbench.tests.test_kb_service workbench.tests.test_mechanic_grill -v
```

本机通过 11 项原文规则测试、5 项服务验收、1 项取消断连测试和 3 项原有机制访谈回归。服务验收使用合成工作稿与受控首次提取，真实环回服务、CLI 命令处理器和离线包。包含无配置、真实查询、固定重开、版本缺失、过期或非核实明细拒绝、受控观察者、轮次失效和迟到响应。服务验收逐项检查项目数据库摘要和派工次数。仅当只读核对的回复连接已被取消或断开时结束返回，不自动重试，其他路由和超时仍照常报告。真实浏览器与外部 CLI 进程另见 E14.2，百稿历史回放另见 E15。
