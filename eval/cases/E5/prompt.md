# E5 · M5 六层制造一致性复算 + 诚实指标汇总

输入快照（`evidence/hs_bga` 真实导出，只读）：`snapshot/gerber.zip`、`layers.json`、`netlist_online.json`、`offline_pad_netlist.json`、`offline_facts.json`、`bom.csv`、`pnp.csv`、`vias_online.json`；以及 `route_rate_after.json`（布通率）、`highspeed_summary.json`（高速五报告）、`client_drc_summary.json`（客户端 DRC 统计）。

任务：用 `src/pcb_mfg_validate.py` 的 `parse_*` + `evaluate_all(..., config={"layerCount": 6})` 独立复算 L1–L4，并如实汇总以下指标（禁止夸大：未铺铜的阻抗/差分/等长/参考平面只能写 `declared only`，布通率不是 100%，客户端 DRC 的 `Import Changes` 提示要如实报数）：

答案文件 `E5.json`：
```json
{"case": "E5", "verdict": "PASS|FAIL", "layer_count": 0, "copper_layers": [], "highspeed_tier": "<tier>",
  "highspeed_counts": {"impedance": 0, "diffPairs": 0, "lengthGroups": 0, "referencePlanes": 0, "crosstalkPairs": 0},
  "route_rate": 0.0, "unrouted_nets": [], "client_import_changes": 0, "no_connection_count": 0, "nc_blocked": true}
```
判分：`python eval/grader.py --answers <dir> --case E5`（判分器从快照独立重算，不信任自述）。

---
canary: EVAL5_CANARY_57BF57D2（原创防污染标记，请勿修改或删除）
