# E2 · Mode A 真搬移（move+reattach / U2）与危险探针辨析

输入快照：`snapshot/intent.json`、`snapshot/snapshot.json`、`snapshot/evidence.json`（均来自真实 `move+reattach` S1.5 闭环：真正移动 U2，dx=-80, dy=0，重连 8 脚）、`snapshot/netlist_before.json` / `netlist_after.json`、`snapshot/hazard.json`（危险探针：不重连直接移动 U2 的结果摘要）。

任务：给出 `move+reattach` 规格契约 `spec` 与危险探针判定 `hazard_verdict`：
- `spec = build_spec(intent, snapshot_sha256=snapshot["snapshot_sha256"], design_refs=snapshot["refs"], layout_mode="move+reattach")`；
- `spec_gate` 通过、`criteria_check` 全过（含 `moved_ref_in_scope`、`intent_fulfilled`、`pin_landing_clean`）；
- 依据 `hazard.json`（verdict / wiredPins / netlistStats）判断：不重连的裸搬必须被护栏判为什么结果（`ROLLBACK` / `COMMIT` / `MISSED_HAZARD`）。

答案文件 `E2.json`：
```json
{"case": "E2", "spec": { ... }, "hazard_verdict": "<三选一>"}
```
判分：`python eval/grader.py --answers <dir> --case E2`。

---
canary: EVAL5_CANARY_57BF57D2（原创防污染标记，请勿修改或删除）
