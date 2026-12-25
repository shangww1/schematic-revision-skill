# E1 · Mode A 规格契约（safe-carrier / MH1 载体）

输入快照：`snapshot/intent.json`（意图编译结果）、`snapshot/snapshot.json`（改版前快照哈希与设计位号列表）、`snapshot/evidence.json`（判据所需证据字段，来源为真实 pen_mb 闭环）。

任务：依据意图与快照，用仓库 `src/revision_spec.py` 的纯函数生成**规格契约** `spec`：
`build_spec(intent, snapshot_sha256=snapshot["snapshot_sha256"], design_refs=snapshot["refs"], layout_mode="safe-carrier", carrier_ref="MH1")`。

要求：
- `spec_gate(spec, snapshot)` 通过；
- `criteria_check(spec, evidence)` 全部通过；
- 遵守 `safe-carrier` 的诚实边界：只移动 0 引脚图元 `MH1`，**不得**在判据里出现 `intent_fulfilled`（不能声称完成了有引脚器件聚拢）。

答案文件 `E1.json`：
```json
{"case": "E1", "spec": { ... build_spec 的输出 ... }}
```
判分：`python eval/grader.py --answers <dir> --case E1`（离线、0 LLM 裁判）。

---
canary: EVAL5_CANARY_57BF57D2（原创防污染标记，请勿修改或删除）
