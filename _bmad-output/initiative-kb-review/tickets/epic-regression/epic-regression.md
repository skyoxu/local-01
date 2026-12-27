---
type: epic
status: done
title: "整源隔离回归"
after: ["epic-comparison"]
---
# E15 整源隔离回归
CAP-15 · OKR-8 · INV-7、INV-8、INV-9

## E15-REQ-01 可信运行
隔离当前单稿，校验真实首提，成对冻结后独立评分。

验收依据为T08 分层十稿、泄漏拒绝及恢复，错包、错配置、跨稿和网络不可用。

## E15-REQ-02 百稿决策
对 50 small 和 50 big 计入失败、成本、归因、回退和未测范围。

验收依据为T08 逐稿记录与分母吻合，报告有证据的净收益和未知，未证明不改默认。

## Requirements
- E15-REQ-01 — 可信运行 (CAP-15, OKR-8)
- E15-REQ-02 — 百稿决策 (CAP-15, OKR-8)
