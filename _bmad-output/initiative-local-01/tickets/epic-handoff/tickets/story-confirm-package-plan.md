---
title: 'E05.2 冻结快照导出及独立接收'
type: feature
story_ticket: '2'
created: '2026-12-10'
status: built
baseline_revision: '040bd1cfc7d54980a15da6bb3dc60a86da275e67'
route: full
route_source: pinned
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md'
  - '_bmad-output/initiative-local-01/acceptance-contract.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-confirm-export.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-confirm-transaction-plan.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E05-REQ-05 E05-REQ-06 E05-REQ-07 E05-REQ-08 E05-REQ-09 E05-REQ-10 OKR-1 OKR-2 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** 已有 H1 事务冻结原件，但目前没有从指定过去确认生成可读与可机读交付的普通入口，也没有脱离工作台读取和缺项诊断的读者。

**Approach:** 先从精确 H1 引用生成稳定本地压缩包并通过 CLI 导出，再实现独立读取。按小节验证后单独提交。后续独立网页小节使用同一授权导出和 H1 接口。

## Boundaries & Constraints

**Always:** INV-1 导出只访问相同工作区和项目的确切已确认引用。INV-2 导出或读取均不作 H1 人工决定。INV-5 保留被确认时的组合、核验证据、人作决定及适用理由。INV-8 同一确认导出稳定，CLI 原子创建指定目标，不能覆盖已有不同文件。INV-9 接收者用交付文件内的相对名、版本、哈希和角色读取原件，既有快照不从草稿重建。

**Never:** 发布到外部、运行实际 H1、改草稿或上游、暴露认证或执行器历史、Local 04 或 H2、删除或覆盖用户文件。独立读取不调用服务、数据库、凭据或启动执行器。不得以路径提取外部内容来核验。

## I/O & Edge-Case Matrix

| ID | 场景 | 行为 |
| --- | --- | --- |
| E05-REQ-08 / INV-9 | 选已确认 v3 导出，项目随后已有 v4 草稿 | 二次导出同一个 H1 的实际原件、证据和决定，离线读取可见确切来源。稳定文件内容和摘要。 |
| E05-REQ-08 / INV-1 / INV-8 | 异项目、未知接收或已有输出文件 | 明确拒绝没有授权、来源错或确认不存在。已有字节相同可回执，已有不同不覆盖。中途错误不发布不完整包。 |
| E05-REQ-09 | 独立接收者仅持有 ZIP 文件 | 本地独立命令直接读取可读设计文本、精确 GDD 原件、机读决定、可核对来源及相关材料。可回查存储的 H1、作者和时间。 |
| E05-REQ-10 | 缺成员、摘要不符、相对引用出错 | 指出缺少的成员或契约错误。不提取到文件系统、不从其他项目或网络补内容。 |

</intent-contract>

## Code Map

- workbench/handoff_confirm.py 与 handoff_snapshot.py 保存确认、决定及签认时冻结组合。沿用 scope、校验旧回执和组装快照逻辑，不改 H1。handoff_frozen.py 的 read 验证被确认文件而非新草稿。
- workbench/handoff_package.py 或相应小模块：以版本化清单、稳定成员次序与 ZIP 元数据保存机读决定/组合、可读交付指引与 UTF-8 设计、实际原件、附件和已选 UX 原件。原件目录保留相对路径索引。验证相对名和重复/不安全成员，生成哈希清单。不暴露工作目录、执行器历史、连接凭据。清单与真实保存的材料一致。
- workbench/service.py、handoff_cli.py、workbench/__main__.py：认证 CLI 从确切确认读导出，不新增执行器路由。输出固定归档 bytes，CLI 用同目录临时文件原子发布，拒绝覆盖不相同文件。另设独立检查命令，在选择/启动服务前处理文件。一般无须 GUI。
- 使用已有隔离 H1 夹具作完全便携的回归，保存 H1 v3 后推进 v4、复导比对摘要，独立 CLI 无服务可读，并去掉一个实际必需件/改变内容确认具体诊断。不运行真实创作者签认。

## Tasks & Acceptance

**Execution:**
- [x] 工作台认证的稳定导出及 CLI 原子输出。验证后单独本地 Git 提交。
- [x] 独立文件接收和原件、决定、缺项核验。验证后单独本地 Git 提交。

**Acceptance Criteria:**
- E05-REQ-08 / INV-9：指定已确认历史版本重复导出应得到相同的原件与决定，即使有新草稿。
- E05-REQ-09：接收者只有 ZIP 和本地读取器，也能定位实际决定、设计和原始出处。
- E05-REQ-10：缺件或错误摘要能定位到实际缺失成员及角色。
- INV-1/2/5/8：导出只读精确项目，独立读取不需要授权服务，其过程没有签认也不写草稿。

## Implementation Notes

严格绑定 [local Windows workstation] 的 C:/kaifa/local01 与 local-01。C2 stash 21e7bb2b350eaa4a1a1471022164f9d1a691f5ed 保留。每小节在对应验证通过时单独本地提交，只选本项文件。提交说明记理由、AD-5、ADR-0032 与 E05.2 对应条款。计划和外审由协调会话维护。测试与产物放 logs/local01/verification 的隔离范围。勿启真实浏览器、执行器或账户动作。

## Plan Change Log

## Review Triage Log

### 2026-12-10 · BMAD Quick 与阶段 6 外审

- BMAD：4 项。`high` 两处 Windows 路径冲突同因。已签 GDD 名可与附件目录冲突。可分别保存的 `straße.txt` 和 `strasse.txt` 也会撞到便携名。`ec921cd` 提供独立确定性槽位，正常包保留原字节。
- BMAD：`high`，便携 UX 投影删除会话 ID 后，缺 `EXPERIENCE.md` 可能误通过。`1577c83` 共享规范的 UX 成对名称及原件身份，核对组合必填字段和选择结果。
- BMAD：`medium`，可读根 Markdown 的原相对链接和归档布局分离。`ec921cd` 提供离线 `relative_links`，将原引用定位到真实成员和锚点。根 `design.md` 保留文本，Markdown 阅读器直接点击原链接仍可能失败。
- 外审：相同路径冲突及可定位性已核对。`1577c83` 关闭缺必需机制／支柱、选择结果和同名碰撞缺件诊断。`dba6b79` 关闭已选机制 ID 与冻结机制不一致，重复、空值和明确错误 ID 都有回归。

## Verification

- 对应 Windows 认证回环 CLI、历史与稳定重导、独立读取和缺件用例分别验证。git diff --check。
- 记录实际回环计数、证据路径和各提交。模拟测试决定不作真实签认验收。

## Auto Run Result

Status: built

冻结导出 `a6863c0`、独立读取 `1fd2039`、路径冲突 `ec921cd`、便携材料 `1577c83`、所选机制校验 `dba6b79` 分别验证和本地提交。阶段 7 有原始 40 项组合回归、本会话 13 项认证导出与接收、最终修补 8 项定向读取。真实 H1 和真实 Edge 保持待验。 [组合回归](../../../../../logs/local01/verification/e05-2-handoff-package-final.txt) · [独立 Windows 复验](../../../../../logs/local01/verification/e05-2-handoff-package-root-1577c83.txt) · [最终选择校验](../../../../../logs/local01/verification/e05-2-handoff-mechanic-selection-green.txt)
