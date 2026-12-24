# ADR-0055 工作版本和修订
Accepted · 用户确认的 Local 01 增量，基线 d8e5969。
项目级选材会让另一会话误用交付稿。采用 [AD-V1 至 V4](../../_bmad-output/initiative-editions/arch-spine-editions/arch-spine-editions.md)，同项目主线程身份不变，版本内追加不可变修订。取消跨版替换。新建或复制不得复制核验、历史签认及执行状态。回滚限最近十个历史保存点，写入前再次核实当前头和 Brief 锁。保留旧数据的读取与签认回放，禁止推测归属。沿用 ADR-0031、0035、0052 的来源验证及隔离。
