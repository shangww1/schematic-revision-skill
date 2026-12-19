# S0-1 · 6 层可行性探针结论（GO）

- 探针时间：2026-12-19
- 客户端：`<EDA_EXE>`（真实 lceda-pro CLI 会话）
- 探针对象：`examples/pen_mb` 的**临时副本**（`C:/reccap4/set6_144746`），母本未改动

## 1. 正确入口：`eda.pcb_Layer.setTheNumberOfCopperLayers(n)`

- 源码签名（客户端内 `String(fn)` 实测）：
  `async setTheNumberOfCopperLayers(t){ return t<2||t>32||t%2!==0 ? !1 : rpcCall("extensionApi.PCB_Layer.setTheNumberOfCopperLayers",{numberOfLayers:t}) }`
- 即：**只接受 2–32 的偶数**，返回 `true` 表示成功。
- `setPcbType(t)` **不是**层数入口：源码 `t===2||t===1 ? rpcCall(...,{pcbType:t}) : !1`，只接受 1/2（单/双面）。
- `addCustomLayer()` 不改变铜层数（实测：返回自定义层 id 字符串 `"71"`，`getTheNumberOfCopperLayers()` 仍为 2）。

## 2. 实测结果

| 项 | 值 |
|---|---|
| 改前铜层数 | 2 |
| 调用 `setTheNumberOfCopperLayers(6)` 返回值 | `true` |
| 改后铜层数 | **6** |
| `pcb_Document.save()` | `true` |
| 启用铜层（`layerStatus=1`） | id 1 Top、2 Bottom、15 Inner1、16 Inner2、17 Inner3、18 Inner4 |
| 重开工程后 `getTheNumberOfCopperLayers()` | **6**（持久化成功） |
| 6 层文件离线 DRC（`scripts/pcb_drc_full.js`, mode=placed-only） | 可运行，`score=100`，`pads=77`（见 `s01_drc_on_6layer.json`） |

## 3. 文件级语义 diff（2 层 → 6 层）

保存后 `.epcb2` **仅**发生以下有意义变化：

- `LAYER` 记录 layerId 15/16/17/18：`use` false→**true**，`show` false→**true**
- 其余 LAYER/规则/物理层记录**未变**（layer 5/6 的 `activateTransparency` 0.7→0.70196、layer 19 的 `inactiveColor` 属客户端重序列化的噪声）

**关键注意（对 S1-2 的影响）**：

- `setTheNumberOfCopperLayers` **不会**自动补 `LAYER_PHYS` 叠层条目（仍只有 2 层叠层：Top 1000 / FR4 1001 / Bottom 9000）、不会改 `RULE_TEMPLATE`（仍为 `JLCPCB Capability(Two Layers Board)`）、不会改 `AUTO_ROUTER.layers`（仍 `[1,2,12]`）。
- 因此 **S1-2 的 `makeMultilayer()` 必须同时**：置 15–18 `use/show=true` + 补 `LAYER_PHYS` 内层铜/介质条目 + 改 `RULE_TEMPLATE` 名称 + 改 `AUTO_ROUTER.layers=[1,15,16,17,18,2,12]`，才能让叠层/阻抗/自动布线用上内层。

## 4. 结论

**S0-1 = GO（6 层可行）**，无需降级 4 层。

- 推荐离线实现路径（S1-2）：在 `buildPcbPreamble()` 之后用 `makeMultilayer(lines, v)` 变换，直接产出上述 diff；
- 在线路径（可选，留给 S3 验证）：构建流水线里对临时工程调一次 `setTheNumberOfCopperLayers(n)` + save。

## 5. 证据文件

| 文件 | 内容 |
|---|---|
| `s01_set_layers_6.json` | API 签名、调用前后层数、启用层列表、改后 stackup |
| `s01_drc_on_6layer.json` | 6 层文件的离线 DRC 结果 |
| （探针脚本，副本内） | `scripts/probe_layer_api.js`、`probe_layer_stack.js`、`probe_layer_step.js`、`probe_layer_sig.js`、`probe_layer_methods.js`、`probe_eda_ns.js`、`probe_set_layers.js` |
