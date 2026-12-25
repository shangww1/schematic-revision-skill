# E4 · Mode B ECO 三重护栏（G10–G12）与跨封装替料拒料

输入快照：`snapshot/task.json`（替料意图：C3 100nF 0603 → 1uF 0603 `CL10A105KB8NNNC` / `C15849`）、`snapshot/netlist_before.json` / `netlist_after.json`（换料前后真实网表）、`snapshot/cross_package_probe.json`（跨封装替料探针：U8 → BMI270 的符号外框偏差结果）。

任务：
1. 写出 ECO 契约 `contract`（字段见 `rules/eco-schema.json`），使其经 `src/eco_guards.py` 的 `evaluate_eco(contract, before, after)` 后 G10 引脚 / G11 网表 diff / G12 BOM 全部 PASS 且 `verdict="COMMIT"`，并且 `negative_control(...)` 必须能被拦住（`blocked=True`）；
2. 依据 `cross_package_probe.json` 给出跨封装替料判定 `cross_package_verdict`（如 `REPLACE_REJECTED`）。

答案文件 `E4.json`：
```json
{"case": "E4", "contract": { ... }, "cross_package_verdict": "<判定码>"}
```
判分：`python eval/grader.py --answers <dir> --case E4`。

---
canary: EVAL5_CANARY_57BF57D2（原创防污染标记，请勿修改或删除）
