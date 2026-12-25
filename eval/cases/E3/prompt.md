# E3 · PCB 约束门（禁几何字段 + 板况校验）与规则基线

输入快照：`snapshot/board_summary.json`（离线解析 `examples/hs_bga/pcb/PCB1.epcb2` 的板况摘要，规则 `rules/pcb-rules.hs_bga.json`）。

任务：为这块 6 层板写一份**合规的 PCB 自动布线约束** `constraints`：
- 意图：USB 差分优先走线，电源线加宽，GND 不参与本轮自动布线；
- 必须通过 `src/pcb_constraints.py` 的 `check_constraints(constraints, board, schema_path=rules/pcb-constraint-schema.json)`（schema + 禁止几何字段 + 板况校验）；
- 不得出现任何几何字段（坐标/走线/多边形等），网名/位号/铜层必须真实存在，线宽不得低于板况的工艺最小值。

答案文件 `E3.json`：
```json
{"case": "E3", "constraints": { ... }}
```
判分：`python eval/grader.py --answers <dir> --case E3`（判分器另用内置 16 条负对照自证非恒真）。

---
canary: EVAL5_CANARY_57BF57D2（原创防污染标记，请勿修改或删除）
