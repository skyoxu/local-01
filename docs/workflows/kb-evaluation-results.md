# 100 份 A2Z GDD 整源隔离回归测试

2026-12-19 · 当前代码 e2369a5 · Local 01 · E15.2 · T08 · ADR-0047、ADR-0053

**建议保留主动查阅，维持现有首提和默认算法。** 100 份原稿中，只有 3 份能在不修补旧答复的条件下进入检索复核。它们产生了 2,305 次候选展示，新增约 26.95 秒的机器复核耗时，没有证据表明检索增加了正确项、纠正了规则或发现了遗漏。其余 97 份保留各自在检索前失败的原因。这个结果只支持判断旧稿回放的成本与瓶颈。

## 同一份首提的两条路径

从 [隔离与复验命令](kb-evaluation.md) 复跑。数据修订 `74343b5`，历史提示 `d6a0255`，模型 gpt-6.2-sol、high，输入上限 128 KiB。A 用当前已下发片段索引限制与整稿投影，B 在相同核验后按全部明确引文所在行查询四源评测视图，并回查原句。初次提取不查库。原模型每份最多派工一次，回放新增调用和新计费均为零。已用过的历史样本只作回归。

| 规模 | 总稿 | 历史已答 | 超限未发 | 缺件 | A、B 均拒绝 | 有效配对 | 规则出处行覆盖 / 全部规则 |
|---|---:|---:|---:|---:|---:|---:|---:|
| small | 50 | 50 | 0 | 0 | 49 | 1 | 15 / 869 |
| big | 50 | 36 | 14 | 0 | 34 | 2 | 40 / 1,860 |
| 合计 | 100 | 86 | 14 | 0 | 83 | 3 | 55 / 2,729 |

A 和 B 的整稿核验均有 83/86 份被拒。3 份有效稿的 55 条公开规则所在行在两臂均有明确引用，其余 2,674 条随无有效投影的稿件保留为不可评价。出处行吻合只说明引用位置，无法推出事实正确、作用域完整或规则等义。未获得独立语义标注，准确率、召回率、F1、错误拆分和合并、误报率、真实创新误判率与人工阅读成本均未知。

| 有效稿 | 明确 / 未决 | 复核行 | 分句查询 | 单项 / 并列 / 零命中 | 可见候选 | B 复核秒 | 走到的步骤 / 建模步骤 |
|---|---:|---:|---:|---:|---:|---:|---:|
| greedy_die | 268 / 2 | 207 | 572 | 34 / 97 / 441 | 443 | 7.832 | 28 / 53 |
| anomaly_factory | 424 / 15 | 461 | 754 | 46 / 191 / 517 | 904 | 11.169 | 3 / 17 |
| turning_keep | 381 / 13 | 390 | 684 | 51 / 207 / 426 | 958 | 7.945 | 26 / 28 |
| 合计 | 1,073 / 30 | 1,058 | 2,010 | 131 / 495 / 1,384 | 2,305 | 25.606 | 57 / 98 |

共 99 组机制、1,103 项明细，30 个未决均保留，B 额外查询 67 批，无跳过行。337 个并列查询截断至 5 个候选。两组的 3 个状态模型均为 partial，57/98 表示在现有模型中走到的步骤，实际游戏可验证转移数未知。B1 三稿均 observed，B2、B3、B5、B6 三稿均 warning。B4 仅 turning_keep 为 observed，其余两稿为 warning。外部材料不能补齐这些模型缺口。

## 来源与噪声

隔离视图排除了 A2Z 及其派生，共 701 项。允许的 2,183 项以下分母为检索视图记录。每项查询可以命中多个来源，查询数不可直接相加。展示按次数计算，同一来源和 key 另去重。

| 来源 | 视图条数 | 出现的查询 | small 展示 | big 展示 | 合计 | 去重键 | 相关 / 证据不足 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Game Design Index | 1,750 | 408 | 148 | 1,184 | 1,332 | 501 | 358 / 974 |
| Open Game Mechanics | 225 | 169 | 57 | 213 | 270 | 127 | 63 / 207 |
| GameGenres | 135 | 89 | 34 | 119 | 153 | 41 | 18 / 135 |
| GameLogicBench | 73 | 261 | 204 | 346 | 550 | 71 | 54 / 496 |
| 合计 | 2,183 | 有命中 626 | 443 | 1,862 | 2,305 | 740 | 493 / 1,812 |

- 2,305 次展示均为 related 或 insufficient。来源可证实的新增正确项、纠错、遗漏提示、外部触发的访谈追问、本地边界检查产生的冲突及追问均为 0。建议未自动写入，故自动引入的新增规则为 0。不能据此断言实际没有遗漏或语义错误。
- 对照可见噪声，18 个纯数字分句触发了 90 次展示。anomaly_factory 第 27 行的编号 1 命中探索揭示条目，第 33 行的编号 2 命中一张游戏地图。greedy_die 第 174 行的鼠标中键片段因 middle 命中中土相关地图。没有充分依据据此判定机制等义。1,812 次 insufficient 是读取器标签，不能直接算成错误数。
- GameLogicBench 的任务说明可以启发状态、动作与反馈检查。这里未执行其任务、逐 tick 断言或评分，不把 550 次展示计入游戏推理成绩。
- 定向合成卡牌中的格挡时效未说明时提供问题，明确跨回合时保留原意。非卡牌的背包拒收不推断销毁，原创词零命中继续，截断否定词可提示。以上是受控核对，单独保存在 preflight.json。真实卡牌稿 siege_deck_2d 历史超限，未进入复核。未对真实创作者材料做试验。

## 首提拒绝与定位

| 首个拒绝原因 | small | big | 合计 |
|---|---:|---:|---:|
| 引用键不符 KeyError | 32 | 8 | 40 |
| 行号或引用格式无效 | 7 | 3 | 10 |
| 无法原文唯一匹配 | 1 | 9 | 10 |
| JSON 解码失败 | 7 | 2 | 9 |
| JSON 字段重复 | 1 | 2 | 3 |
| 依赖循环 | 1 | 3 | 4 |
| 事实超量 / 项数无效 / 结果过大 | 0 | 7 | 7 |
| 合计 | 49 | 34 | 83 |

逐稿复建历史请求，86 份均与原始 .sent 的 body_sha 及记录匹配。已下发的片段表逐行复算并核对键和区间。两次运行的 40 个 KeyError 都来自旧答复的原始引用，未见回放构造或运行环境导致的错配。按每稿首个异常分类如下。

- 38 份在 `mechanics_fragments.py:60` 的 ref 查询处失败。原始 ref 未在下发索引中出现 30 份，片段 part 不合法 5 份，原请求没有片段索引却用了短引用 2 份，行号不匹配 1 份。当前 restrict 将这些未获准引用统一标为 index_not_supplied。示例包括 beat_bistro 第 68 行、bin_bit 第 365 行、key_under_cups 第 15 行和 todays_best_spot 第 830 行。
- 另 2 份在 `design_projection.py:180` 的 source_id 处失败，分别是 pancake_prefix 第 238 行和 abyssal_chain 第 247 行。
- 只在这 40 份中扫描原始引文，按引用次数统计为索引内无该键 581、未发索引 369、part 不合法 27、行号不符 4、来源错配 2。仅诊断，不从被拒的整稿挽回局部成绩。

## 耗时、费用与复验

| 规模 | 历史输入 / 输出 token | 历史秒 | A 核验秒 | B 核验秒 | B 额外复核秒 | 回放合计秒 |
|---|---:|---:|---:|---:|---:|---:|
| small | 1,701,000 / 1,653,273 | 18,618.80 | 0.877 | 0.835 | 7.832 | 20.557 |
| big | 1,354,931 / 1,879,491 | 20,817.55 | 0.834 | 0.810 | 19.114 | 28.278 |
| 合计 | 3,055,931 / 3,532,764 | 39,436.35 | 1.711 | 1.644 | 26.945 | 48.834 |

历史 6,588,695 token 只计一次，原支付金额未知。时间按任务累加。回放合计包括每稿进程和管道开销，不含准备、预检及独立评分。未请求新生成。

[隔离运行记录](kb-evaluation.md) 保留两次十稿预跑及首轮评分中止原因。第二轮使用 `103cd70` 的代码，证据目录为 `logs/local01/mechanics-evaluation/kb-a2z/a2z-e15-v2/`。100 个冻结件逐一核对两版各自清单，排除运行锁、耗时、新增诊断后，100/100 的输入、判定、A/B 内容、候选和出处均相等。第二轮保留更完整的失败证据和多行检查。在交付提交 103cd70 上再次运行 full，100/100 均为 resume，再次独立评分的冻结和评分摘要与首次数值完全一致。

| 证据 | SHA-256 |
|---|---|
| full.json | 165434ba38e01d1a4e2efdf98f2b4837ea9db1d9e67a346e1eb03da2b64d8898 |
| score-full.json | 5dc8b566ba134320d0cb60ffef0b4dccf12c0349e7246cb181e766d54f18a2b2 |
| 两版一致的规范化逐稿摘要表 | fe32f895948bc74a0ebc665a7054c48a49d166549c69aaa4dc12a504776f44b0 |

## 最终代码与独立任务核对

上表为第二轮历史证据。本文计时已更新到第四轮 `a2z-e15-v4`。见[第四轮运行和完整摘要](kb-evaluation.md#审核后的复验)。共 100 份，逐稿判定和评分分母与第二轮一致。冻结摘要 `4aae7f731d128f806e9218516a26df3f40da3a24b3e6c997ad8b7d361f5252a0`，评分摘要 `9a5e53b724ca742a6dd711c41088a695e7b1bd1e8ab930f519726726d8c708ab`。

独立于 A2Z，在第二轮冻结后使用固定评分包的 CLI 按键只读核对 GameLogicBench，共 224 项入口和结构文件。仅检查场景、判定函数与状态接口是否存在，未执行来源代码。逐任务结果和复核脚本存于本机 `logs/local01/verification/kb-review-5d226c1/glb-assessment.json`、`glb_assess.py`。评分信息不进入被测进程。

|任务类型|场景和判定入口|帧回调|状态核心|初始化函数 make_state|独立断言模块|
|---|---:|---:|---:|---:|---:|
|atom|21|21|21|17|12|
|combo|28|28|28|26|15|
|repo|23|15|3|3|1|

前两类适合继续按单一动作或组合动作核对逐帧变化。repo 类多数依赖工程运行环境，不能假设都有独立的单步接口。缺少独立模块不等于没有断言。这里没有运行推理任务，没有给任务打分。没有证据据此新增 Capability。

## 逐稿核对

每份对应目录下的 `<规模>-<稿件>.json`。未发和拒绝稿均无 B 查询。单稿引用失败显示首个字段分类，完整脱敏统计在 diagnostic。付费金额不作估算。

| 规模 | 稿件 | 两臂判定或首个失败 | 公开规则 | 历史 token | B 查询 | 候选 |
|---|---|---|---:|---:|---:|---:|
| small | beat_bistro | unknown_ref | 5 | 50090 | 0 | 0 |
| small | bin_bit | wrong_part | 10 | 56060 | 0 | 0 |
| small | blackout_dispatch | unknown_ref | 26 | 55389 | 0 | 0 |
| small | blink_count | unknown_ref | 10 | 50638 | 0 | 0 |
| small | bloom_or_weed | unknown_ref | 10 | 57820 | 0 | 0 |
| small | centerline | unknown_ref | 13 | 62353 | 0 | 0 |
| small | chalk_escape | unknown_ref | 31 | 67015 | 0 | 0 |
| small | chord_snap | unknown_ref | 29 | 78875 | 0 | 0 |
| small | clue_lock | Invalid GDS source line or quotation. | 21 | 82265 | 0 | 0 |
| small | color_flood | Invalid GDS source line or quotation. | 19 | 76891 | 0 | 0 |
| small | crate_corner | Duplicate JSON field. | 5 | 56772 | 0 | 0 |
| small | cursor_pursuit | dependency_cycle | 29 | 91733 | 0 | 0 |
| small | echo_three | unknown_ref | 12 | 69272 | 0 | 0 |
| small | equal_slice | Invalid GDS source line or quotation. | 27 | 86541 | 0 | 0 |
| small | greedy_die | valid | 15 | 79513 | 572 | 443 |
| small | half_beat_bell | Invalid GDS source line or quotation. | 26 | 70529 | 0 | 0 |
| small | hidden_spot | unknown_ref | 14 | 75747 | 0 | 0 |
| small | key_under_cups | index_absent | 34 | 78648 | 0 | 0 |
| small | last_match | unknown_ref | 8 | 60099 | 0 | 0 |
| small | lighthouse_mirrors | unknown_ref | 5 | 51561 | 0 | 0 |
| small | magnet_dock | JSONDecodeError | 27 | 63175 | 0 | 0 |
| small | mini_nonogram | unknown_ref | 20 | 76703 | 0 | 0 |
| small | mobile_balance | unknown_ref | 16 | 76090 | 0 | 0 |
| small | no_response_test | unknown_ref | 20 | 60689 | 0 | 0 |
| small | odd_even_flash | JSONDecodeError | 12 | 61012 | 0 | 0 |
| small | odd_patch | unknown_ref | 9 | 62917 | 0 | 0 |
| small | one_fold_letter | unknown_ref | 8 | 64705 | 0 | 0 |
| small | one_segment_equation | Invalid GDS source line or quotation. | 17 | 80979 | 0 | 0 |
| small | ooga_ooga_tower | JSONDecodeError | 5 | 46700 | 0 | 0 |
| small | orbit | unknown_ref | 11 | 63666 | 0 | 0 |
| small | ozone_dash | unknown_ref | 24 | 64175 | 0 | 0 |
| small | pancake_prefix | source_id | 11 | 69369 | 0 | 0 |
| small | peg_garden | JSONDecodeError | 16 | 77889 | 0 | 0 |
| small | pocket_curling | unknown_ref | 12 | 45904 | 0 | 0 |
| small | reaction_test | wrong_part | 6 | 54701 | 0 | 0 |
| small | rooftop_rumble | unknown_ref | 18 | 51899 | 0 | 0 |
| small | safe_dial | wrong_part | 19 | 78275 | 0 | 0 |
| small | same_or_shift | The GDS source must contain an exact, unambiguous quotation. | 20 | 64480 | 0 | 0 |
| small | shadow_pair | wrong_part | 20 | 86018 | 0 | 0 |
| small | stamp_register | JSONDecodeError | 32 | 84378 | 0 | 0 |
| small | still_cursor | unknown_ref | 15 | 62738 | 0 | 0 |
| small | three_letter_delivery | unknown_ref | 6 | 44232 | 0 | 0 |
| small | three_switches | Invalid GDS source line or quotation. | 20 | 80417 | 0 | 0 |
| small | tile_merge | unknown_ref | 24 | 78739 | 0 | 0 |
| small | tiny_moving_van | unknown_ref | 6 | 53687 | 0 | 0 |
| small | traces_left | unknown_ref | 14 | 61265 | 0 | 0 |
| small | untangled_cords | JSONDecodeError | 35 | 71446 | 0 | 0 |
| small | warm_ascent | unknown_ref | 16 | 49779 | 0 | 0 |
| small | wheel_steps | Invalid GDS source line or quotation. | 44 | 84617 | 0 | 0 |
| small | whisper_compass | JSONDecodeError | 17 | 75818 | 0 | 0 |
| big | abyssal_chain | source_id | 25 | 100743 | 0 | 0 |
| big | afterglow | over_limit | 43 | 0 | 0 | 0 |
| big | afterglow_network | over_limit | 54 | 0 | 0 | 0 |
| big | alias_alchemy_shop | unknown_ref | 21 | 69657 | 0 | 0 |
| big | anomaly_factory | valid | 34 | 102872 | 754 | 904 |
| big | ashen_citadel | Invalid mechanics result size. | 28 | 96397 | 0 | 0 |
| big | backwalker_camp | unknown_ref | 17 | 78934 | 0 | 0 |
| big | beat_reroute | Invalid GDS source line or quotation. | 22 | 77770 | 0 | 0 |
| big | beatstorm | unknown_ref | 15 | 84847 | 0 | 0 |
| big | borrowed_faces_2d | over_limit | 55 | 0 | 0 | 0 |
| big | chameleon_slide | Duplicate JSON field. | 10 | 98693 | 0 | 0 |
| big | chroma_bastion | Invalid GDS source line or quotation. | 38 | 95403 | 0 | 0 |
| big | chromashade | The GDS source must contain an exact, unambiguous quotation. | 12 | 97900 | 0 | 0 |
| big | cloud_cast | The GDS source must contain an exact, unambiguous quotation. | 35 | 102859 | 0 | 0 |
| big | cold_case_archive | Duplicate JSON field. | 29 | 89791 | 0 | 0 |
| big | dh001_echo_gate_guild | The GDS source must contain an exact, unambiguous quotation. | 43 | 99198 | 0 | 0 |
| big | fable_knot | index_absent | 3 | 90254 | 0 | 0 |
| big | fogfall_delivery | dependency_cycle | 23 | 93512 | 0 | 0 |
| big | four_of_the_depths | Too many facts. | 162 | 89219 | 0 | 0 |
| big | gateline_2d | over_limit | 60 | 0 | 0 | 0 |
| big | golem_workshop | The GDS source must contain an exact, unambiguous quotation. | 23 | 91645 | 0 | 0 |
| big | grand_atelier_2d | over_limit | 42 | 0 | 0 | 0 |
| big | harukaze_student_council_casebook | over_limit | 42 | 0 | 0 | 0 |
| big | hell_casino | dependency_cycle | 52 | 96391 | 0 | 0 |
| big | last_announcement | over_limit | 51 | 0 | 0 | 0 |
| big | last_catch | Too many facts. | 62 | 75154 | 0 | 0 |
| big | linkbound | over_limit | 34 | 0 | 0 | 0 |
| big | magma_arc | over_limit | 21 | 0 | 0 | 0 |
| big | neon_spray | The GDS source must contain an exact, unambiguous quotation. | 12 | 84050 | 0 | 0 |
| big | night_shift_rx | The GDS source must contain an exact, unambiguous quotation. | 36 | 82633 | 0 | 0 |
| big | pixel_pennant | Too many facts. | 89 | 91059 | 0 | 0 |
| big | rainbow_hoof | over_limit | 74 | 0 | 0 | 0 |
| big | rainwright | over_limit | 71 | 0 | 0 | 0 |
| big | reef_bistro | over_limit | 44 | 0 | 0 | 0 |
| big | rhythm_of_response | wrong_part | 11 | 75818 | 0 | 0 |
| big | seamline | The GDS source must contain an exact, unambiguous quotation. | 43 | 98968 | 0 | 0 |
| big | siege_deck_2d | over_limit | 44 | 0 | 0 | 0 |
| big | snowfall_draw | unknown_ref | 15 | 84959 | 0 | 0 |
| big | ssitgim | Invalid mechanics result size. | 45 | 104853 | 0 | 0 |
| big | strata_keepers | The GDS source must contain an exact, unambiguous quotation. | 36 | 90288 | 0 | 0 |
| big | the_librarians_hook | Invalid mechanics result item count. | 12 | 71390 | 0 | 0 |
| big | todays_best_spot | wrong_line | 38 | 95941 | 0 | 0 |
| big | toybox_rider | Too many facts. | 26 | 94294 | 0 | 0 |
| big | turning_keep | valid | 6 | 88153 | 684 | 958 |
| big | u001_toyfit | JSONDecodeError | 17 | 76052 | 0 | 0 |
| big | u003_acting_human_again | JSONDecodeError | 15 | 89003 | 0 | 0 |
| big | wham_bam_logistics | Invalid GDS source line or quotation. | 68 | 90136 | 0 | 0 |
| big | whispers_of_the_wild | dependency_cycle | 24 | 95414 | 0 | 0 |
| big | wind_winter_camp | over_limit | 2 | 0 | 0 | 0 |
| big | xl001_edens_debt | The GDS source must contain an exact, unambiguous quotation. | 76 | 90172 | 0 | 0 |
