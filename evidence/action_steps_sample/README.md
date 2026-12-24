# steps 日志样例（阶段 3：类型化动作）

- 来源：真实门 `RUN_REAL_CLI=1 cases/test_mode_a_reattach.py` 的 `move+reattach` 完整闭环（证据写临时目录，未入库 canonical）；
- 内容：`steps/<ts>/<seq>_<action>.json`，含 `action / access / transport / params / ok / verdict / error / resultSummary / postconditions / failureSemantics / startedAt / durationMs`；
- 脱敏：绝对路径经 `redact_text` 替换为 `<REPO>` 等占位符；大返回只保留 `resultPreview`（≤2000 字符）与 `resultBytes`；不含密钥。
- 样例文件：`01_export_netlist.json`、`07_mutate_layout.json`
