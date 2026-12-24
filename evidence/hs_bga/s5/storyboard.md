# hs_bga B15–B21 分镜稿（阶段 4 工具样片）

> 由 `scripts/s5_build_pages.py` 从 `facts.json` 生成；数字自动渲染，不手写。
> 话题标签：`#嘉立创EDA AI生态热身赛`；画面带字幕条、无配音；静态证据页 + Chrome kiosk 抓帧，数字读自真实闭环证据，存 `录制素材/hs_bga/`（非实时操作录屏）。
> 口播/字幕文案可在 `s5/copy.json` 审定修改，改后重跑本脚本即可，无需改 `scripts/`。

| 段 | 标题 | 时长 | 画面文件 | 必开证据 |
|---|---|---|---|---|
| B15 | 设计规模与设计事实 | 24s | `s5/pages/B15.html` | `facts.json#design`、`facts.json#netlist`、`s1/stm32f446_ufbga144_pinout.json` |
| B16 | 原理图闭环与 ERC | 32s | `s5/pages/B16.html` | `schematic/loop_report.json`、`schematic/erc_report.json`、`schematic/views/POWER_USB.png`、`schematic/views/MCU_CLK.png`、`schematic/views/IO_MECH.png` |
| B17 | PCB 布线 COMMIT | 26s | `s5/pages/B17.html` | `pcb/commit/pcb_run_report.json`、`pcb/commit/route_rate_after.json`、`pcb/commit/drc_after_full.json`、`pcb/commit/dfm_after.json` |
| B18 | 强制回滚 ROLLBACK | 22s | `s5/pages/B18.html` | `pcb/rollback/pcb_run_report.json`、`pcb/rollback/rollback.json` |
| B19 | 制造一致性 M5 | 24s | `s5/pages/B19.html` | `pcb/m5/pcb_mfg_report.json`、`pcb/m5/manufacture_consistency.json`、`pcb/m5/negative_control.json` |
| B20 | 客户端 DRC 与诚实边界 | 28s | `s5/pages/B20.html` | `pcb/client_drc.json`、`schematic/erc_report.json`、`facts.json#highspeed`、`s2/summary.json`、`pcb/extra_checks.json` |
| B21 | 证据索引与校验 | 22s | `s5/pages/B21.html` | `facts.json`、`MANIFEST.sha256.json`、`README.md`、`s4/s4_report.md`、`s5/storyboard.md` |

总时长约 178s（含每段 3s 预热；7 段合计约 3.0 分钟）

## B15 · 设计规模与设计事实（24s）

- **画面**：`s5/pages/B15.html`（静态证据页，步骤滚动高亮 + 底部字幕条）
- **口播**：这一板是高阶示例 hs_bga：81 元件、45 网、328 引脚、6 铜层，主控 U4 是 144 球的 UFBGA144，三页原理图加 20 对去耦。
- **字幕条**：设计规模与设计事实
- **步骤字幕**：板级规模：81 元件 / 45 网 / 328 引脚 / 6 铜层 / 主控 U4：STM32F446ZEJ6 UFBGA144，144 球 / 三页原理图 + 20 对去耦电容，板框 2800×2200 mil
- **必开证据**：`facts.json#design`、`facts.json#netlist`、`s1/stm32f446_ufbga144_pinout.json`

## B16 · 原理图闭环与 ERC（32s）

- **画面**：`s5/pages/B16.html`（静态证据页，步骤滚动高亮 + 底部字幕条）
- **口播**：真实客户端打开副本，导出、保存、读回，前后网表哈希相等、结构零错零警；三页 ERC 零错误零告警，这是可核验的原理图闭环。
- **字幕条**：原理图闭环与 ERC
- **步骤字幕**：真实 lceda-pro 打开 hs_bga 副本 → 导出 → 保存 → 读回 / before 与 readback 网表哈希相等，结构 0 错 0 警 / 三页 ERC：0 fatalError / 0 error / 0 warn，布尔门禁全通过 / 三页视图：POWER_USB / MCU_CLK / IO_MECH
- **必开证据**：`schematic/loop_report.json`、`schematic/erc_report.json`、`schematic/views/POWER_USB.png`、`schematic/views/MCU_CLK.png`、`schematic/views/IO_MECH.png`

## B17 · PCB 布线 COMMIT（26s）

- **画面**：`s5/pages/B17.html`（静态证据页，步骤滚动高亮 + 底部字幕条）
- **口播**：真实自动布线提交：关键网布通 11/14 = 78.57%，P5 通过；DRC 46→38，DFM error 2→1、违规 148→0，落盘已证实。
- **字幕条**：PCB 布线 COMMIT
- **步骤字幕**：关键网布通率 11/14 = 78.57%（P5 通过） / P6 网表 digest 相等；DRC 46→38（D004 45→37、D006 1→1） / P10 DFM error 2→1、违规 148→0；落盘 persisted=true
- **必开证据**：`pcb/commit/pcb_run_report.json`、`pcb/commit/route_rate_after.json`、`pcb/commit/drc_after_full.json`、`pcb/commit/dfm_after.json`

## B18 · 强制回滚 ROLLBACK（22s）

- **画面**：`s5/pages/B18.html`（静态证据页，步骤滚动高亮 + 底部字幕条）
- **口播**：强制回滚触发 ROLLBACK，P7 通过：字节哈希、语义指纹与叠层摘要都回到 before，提交是可撤销的。
- **字幕条**：强制回滚 ROLLBACK
- **步骤字幕**：强制回滚触发 ROLLBACK / P7 通过：字节 sha256 / 语义指纹 / 叠层摘要均回到 before / 证明提交可撤销、不是不可逆写入
- **必开证据**：`pcb/rollback/pcb_run_report.json`、`pcb/rollback/rollback.json`

## B19 · 制造一致性 M5（24s）

- **画面**：`s5/pages/B19.html`（静态证据页，步骤滚动高亮 + 底部字幕条）
- **口播**：制造一致性 M5：L1 到 L4 全部 PASS，6 层，内层有 Gerber 且非空；17 例负对照全部拦截。
- **字幕条**：制造一致性 M5
- **步骤字幕**：L1–L4 全部 PASS，layerCount=6，内层 15–18 有 Gerber 且非空 / 17 例负对照全部拦截（17/17） / BOM / PNP / 过孔 / 层表导出齐全
- **必开证据**：`pcb/m5/pcb_mfg_report.json`、`pcb/m5/manufacture_consistency.json`、`pcb/m5/negative_control.json`

## B20 · 客户端 DRC 与诚实边界（28s）

- **画面**：`s5/pages/B20.html`（静态证据页，步骤滚动高亮 + 底部字幕条）
- **口播**：客户端 DRC 如实呈现：未铺铜带来 328 条 No Connection，另有 1 条 Import Changes 提示，其余分组全零；边界是未铺铜、非全板布通、未打板，高速 12 阻抗/2 差分对/3 等长组/2 参考平面/0 串扰对仅是 declared only。
- **字幕条**：客户端 DRC 与诚实边界
- **步骤字幕**：原理图三页 0/0/0；PCB placement-only：328 No Connection + 1 Netlist Error(Import Changes) / 间距 / 物理 / 差分 / 面板 / 爬电分组全 0；其余分组 0 / 诚实边界：无铺铜、非全板布通、未打板；高速 12 阻抗/2 差分/3 等长/2 参考/0 串扰为 declared only
- **必开证据**：`pcb/client_drc.json`、`schematic/erc_report.json`、`facts.json#highspeed`、`s2/summary.json`、`pcb/extra_checks.json`

## B21 · 证据索引与校验（22s）

- **画面**：`s5/pages/B21.html`（静态证据页，步骤滚动高亮 + 底部字幕条）
- **口播**：facts.json 是口径 B 唯一数字源，证据全树 MANIFEST 校验、规则哈希基线 match，运行 --verify 即可复核。
- **字幕条**：证据索引与校验
- **步骤字幕**：facts.json 为口径 B 唯一数字源；证据目录全树 MANIFEST 校验 / 规则哈希基线 match，禁用类别为空；附加几何检查 warn-only / python scripts/hs_bga_evidence_manifest.py --verify 通过
- **必开证据**：`facts.json`、`MANIFEST.sha256.json`、`README.md`、`s4/s4_report.md`、`s5/storyboard.md`
