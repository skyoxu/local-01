# ADR-0046 · 原型规则核验与交付入口

已采纳。补充 ADR-0031、0032、0035、0045。依据创作者确认的六类检查和核验内修订入口。

机制提取可同时提供有限状态模型。显式原文条目标识绑定初态、转移、目标与恢复出口。检查在当前版本执行，规则依赖图只用于溯源，不能把引用环直接判为死循环。模型不完整、旧稿无模型、超出 2048 状态或 16384 次转移检查的情况保留待验证，禁止报告为证明通过。未声明的终点不强加要求。判定仅针对所建模型，不替代试玩。

部分模型按当前已核实事实逐条计算。资源在有依据的初态或转移处赋值，未知值不得默认为零。整数支持变量与单次加减，同一步更新读取更新前的值。缺失变量、无效转移或超限时保留已走通的路径，有序分支不得因前项未知而进入兜底。实际观察到的启动、目标路径单列「已观察」，不推断所有路径均通过。未遍历区域不作不可达、软锁或无解证明。

旧版遗漏状态图时，只在当前已发布整稿对应的项目、任务、原稿与修订完全匹配时读取该任务的修补上下文。仅对现行可核实明细重算，始终按部分模型处理，不补写原回执或改变已签快照。

网页交付要求当前版本已核验，文档与引用通过，适用规则完成判定或有据排除。未决设计与非阻塞的不确定性进入同版交付证据，不冒充已确认的规则。明确冲突、必要路径阻塞、缺少基本操作或效果、损坏或过期的证据、创作者退回仍然阻止交付。保留明确签认和历史快照。核验内修订另存新版本，主动请求 AI 才能生成建议。

同一状态、同一事件的有序分支只执行第一条满足条件的规则。随机和玩家选择分支分别标识，检查全部可能结果。确定性规则出现互斥结果时报告冲突。缺乏分支语义的旧记录或同组语义矛盾时，只能提示待验证。

同版仅按可用的完整机制提取结果数匹配。唯一可用时自动采用并提示，受阻项保留原因但不可选。多份可用时须有该项目、该版、该候选的显式选择回执，取消后失效。无可用结果时保持阻塞或待核验。局部提取不参与比较。切换依据时仅匹配新依据对应的支柱评审。只读查询不写入选择，已签快照不重新选材。

原文修订优先使用本版核验回执直接给出的行号，否则按证据顺序保留各关联明细的全部去重引文。只有同机制的间接出处时明确标注，不能冒充精确定位。

条件不成立的未知分支不影响判定。对声明完整的模型，按确定可达和可能可达分别追踪。独立的确定路径可以证明冲突与卡死，仅经未知分支抵达的异常只提示待验证。认定无出口循环还需在纳入所有可能边后仍找不到恢复路径。整体不完整、超限的模型继续保留待验证。

已选的机制依据受阻且本版仍有可用候选时，在「查看核验」提供重新选择入口。仅展开候选或返回目录不改选。用户确认后，在同一次选材事务中解除与旧机制绑定的支柱评审，只匹配新机制已有的有效评审，缺失时继续阻止预审。其他选材、历史证据与快照保留，不自动派工或提交预审。

G2–G4 缺少规则表且没有定位行时，允许在当前版本按核验项请求补充预览。行号 0 仅用于待判定、适用性未知且没有核验条目的指定阶段。服务端复核项目、版本、原稿哈希与该项状态。仅返回本项表格、不适用说明或澄清问题。用户采纳后追加到编辑框，明确保存新版后才重新核验。已有定位行继续使用单行修订，预览不能改变核验结论、启动预审或签认。

## Shared trigger citations

Mechanisms may share overlapping trigger spans on the same source line when each has
explicit, separately cited results. Preserve trigger identities and dependencies. Reject
duplicate result evidence, competing quantities and invalid prerequisite cycles as before.
Retain compatible completed bindings and offer an explicit local recheck of rejected
receipts against the original document. Subsequent pillar review still requires confirmation.

## Inspection suggestion preview

Run the same G1–G4 evaluation on the pinned document and the proposed text in memory before
offering adoption. Return layer status and affected lines with the suggestion, without creating
a check receipt, dispatching another task or publishing a revision. Unrelated outstanding
checks remain visible. A failed target or regression disables adoption of that suggestion only.
Manual editing and saving remain available. The saved version is checked independently.

## Numeric parameter IDs and provenance

Use the existing DBT ID and scope columns for identity. Keep row-specific references in
the separate 出处 column. The five-column format remains readable. Do not silently normalize
or merge older identifiers. An explicit local preview can propose a six-column replacement
for an isolated legacy pair, preserving both original labels and requiring a fresh G2 match.
The preview does not dispatch a model, change an artifact or publish a receipt.

## Bounded correction of inspection suggestions

An explicit optimization may request up to five model attempts including the initial response.
Each follow-up uses a distinct idempotent task and a verified sequence of failed prechecks for
the same operator, project revision, artifact, line and issue. Only stored results supply the
previous proposal and errors. Questions, passing checks, unconfirmed outcomes and local pair
previews do not authorize a further model call. Adoption and saving remain separate user actions.
