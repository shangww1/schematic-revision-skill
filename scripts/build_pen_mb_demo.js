#!/usr/bin/env node
'use strict';
/**
 * build_pen_mb_demo.js — 生成「书写诊断笔主控板 pen_mb」演示工程（原创母本）。
 *
 * 用法：
 *   node scripts/build_pen_mb_demo.js --out <dir> [--force]
 *
 * 板内容（模块载板式主控板，双 IMU 冗余）：
 *   电源 ：J1 5V 输入排针 → U1 AMS1117-3.3（SOT-223，3.3V LDO）+ C1 10uF / C2 10uF / C3 100nF
 *   主控 ：U3 ESP32-S3 主控模块插座（2×8 排针，16 脚；3V3/GND/SDA/SCL/INT1/INT2/
 *          BTN_A/BTN_B/LED/EN/TXD/RXD/VBUS_DET） + C4 1uF 去耦 + R4 10k EN 上拉
 *          + SW1 EN 复位键 + SW2 用户键 + R8/R9 100k VBUS 分压
 *   感知 ：U2 MPU-6050 模块 #1（8 脚排针，AD0 接地 → 0x68）与 U7 MPU-6050 模块 #2
 *          （AD0 接 3V3 → 0x69）双 IMU 冗余；I2C 上拉 R1/R2 4.7k；C5/C6 100nF 去耦
 *   交互 ：D1 指示灯 + R3 1k；J2 I2C 调试排针（3V3/SDA/SCL/GND）；J3 UART 排针
 *   机械 ：MH1 安装孔（0 电气引脚，raw 符号矩形 + 空焊盘）—— Mode A 安全布局载波
 *
 * 管脚来源 / 说明：
 *   - 模块插座引脚按**本板互连定义**（符号用功能名、引脚号即插座脚号），非芯片封装引脚；
 *     MPU-6050 采用常见 8 脚模块排针顺序 VCC/GND/SCL/SDA/XDA/XCL/AD0/INT；
 *   - AMS1117-3.3 SOT-223：1=GND、2=VOUT、3=VIN、4=VOUT(tab)；
 *   - 封装焊盘坐标为本板自绘 inline spec（非官方封装库），仅用于演示板几何与审查；
 *   - 本工程由本仓库自己的生成器脚本产出，不含任何第三方示例工程文件。
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  if (i < 0) return dflt;
  const v = process.argv[i + 1];
  if (v === undefined || v.startsWith('--')) return true;
  return v;
}

const outDir = arg('out', '');
if (!outDir) {
  console.error('usage: node scripts/build_pen_mb_demo.js --out <dir> [--force]');
  process.exit(2);
}
const force = Boolean(arg('force', false));
const keepDesign = arg('keep-design', '');
const printDesign = Boolean(arg('print-design', false));

/* ---------- 内联封装（mil） ---------- */
function hdr(name, n) {
  const pads = [];
  const x0 = -((n - 1) * 50);
  for (let i = 0; i < n; i++) pads.push([i + 1, x0 + i * 100, 0, 60, 60, 40]);
  return { name, designator: 'J', pads, outline: [x0 - 55, -50, x0 + (n - 1) * 100 + 55, 50] };
}
function hdr2x8(name) {
  // 2x8 排针（ESP32-S3 模块插座）：奇数在左（上→下），偶数在右（上→下）
  const pads = [];
  for (let i = 0; i < 8; i++) {
    const y = 350 - i * 100;
    pads.push([2 * i + 1, -150, y, 60, 60, 40]);
    pads.push([2 * i + 2, 150, y, 60, 60, 40]);
  }
  return { name, designator: 'U', pads, outline: [-200, -400, 200, 400] };
}
function sot223(name) {
  return {
    name, designator: 'U',
    // 1=GND 左、2=VOUT 中、3=VIN 右，4=VOUT tab（上）
    pads: [
      [1, -65, -70, 30, 60], [2, 0, -70, 30, 60], [3, 65, -70, 30, 60],
      [4, 0, 70, 180, 80]
    ],
    outline: [-110, -110, 110, 120]
  };
}
function sw2(name) {
  return {
    name, designator: 'SW',
    pads: [[1, -120, 0, 60, 80], [2, 120, 0, 60, 80]],
    outline: [-180, -120, 180, 120]
  };
}
function mh(name) {
  // 安装孔：纯机械图元，无焊盘
  return { name, designator: 'MH', pads: [], outline: [-120, -120, 120, 120] };
}

function capSym() {
  // 电容符号：外框 21 x 17，与立创官方 0603 电容符号（body -10.5..10.5 / -8.5..8.5）一致，
  // 使 Mode B 同封装替料（replace 容差：符号宽/高偏差 ≤5%）可在本板上走通。
  return {
    name: 'CAP_PM', designator: 'C', title: 'CAP_PM', raw: true,
    pins: [
      { num: '1', name: '1', x: -20, y: 0, rotation: 0, length: 10 },
      { num: '2', name: '2', x: 20, y: 0, rotation: 180, length: 10 }
    ],
    graphics: [
      { type: 'RECT', body: { dotX1: -10.5, dotY1: -8.5, dotX2: 10.5, dotY2: 8.5 } },
      { type: 'POLY', body: { points: [{ x: -2, y: 8.5 }, { x: -2, y: -8.5 }], closed: false } },
      { type: 'POLY', body: { points: [{ x: 2, y: 8.5 }, { x: 2, y: -8.5 }], closed: false } }
    ]
  };
}

/* ---------- 器件定义 ---------- */
const MPU_PINS = ['1:VCC', '2:GND', '3:SCL', '4:SDA', '5:XDA', '6:XCL', '7:AD0', '8:INT'];

const parts = [
  // ---- POWER ----
  {
    id: 'J1', symbol: { name: 'HDR_2P_5V_IN', designator: 'J', pins: ['1:VBUS', '2:GND'] },
    footprint: hdr('HDR_2P', 2), value: '5V_IN', pins: { 1: 'VBUS_5V', 2: 'GND' }
  },
  {
    id: 'U1', symbol: { name: 'LDO_AMS1117_3V3', designator: 'U', pins: ['1:GND', '2:VOUT', '3:VIN', '4:VOUT'] },
    footprint: sot223('SOT-223_AMS1117'), value: 'AMS1117-3.3',
    pins: { 1: 'GND', 2: '3V3', 3: 'VBUS_5V', 4: '3V3' },
    pinoutSource: 'AMS1117 SOT-223: 1=GND, 2=VOUT, 3=VIN, 4=VOUT(tab)'
  },
  { id: 'C1', symbol: capSym(), footprint: 'C0603', value: '10uF', pins: { 1: 'VBUS_5V', 2: 'GND' } },
  { id: 'C2', symbol: capSym(), footprint: 'C0603', value: '10uF', pins: { 1: '3V3', 2: 'GND' } },
  { id: 'C3', symbol: capSym(), footprint: 'C0603', value: '100nF', pins: { 1: '3V3', 2: 'GND' } },
  // ---- MCU ----
  {
    id: 'U3',
    symbol: {
      name: 'ESP32_S3_MODULE', designator: 'U',
      pins: ['1:3V3', '2:GND', '3:3V3', '4:GND', '5:SDA', '6:SCL', '7:INT1', '8:INT2',
        '9:BTN_A', '10:BTN_B', '11:LED', '12:EN', '13:TXD0', '14:RXD0', '15:VBUS_DET', '16:GND']
    },
    footprint: hdr2x8('HDR_2X8_MCU_SOCKET'), value: 'ESP32-S3-MODULE', autoNC: true,
    pins: {
      1: '3V3', 2: 'GND', 3: '3V3', 4: 'GND', 5: 'I2C_SDA', 6: 'I2C_SCL',
      7: 'IMU1_INT', 8: 'IMU2_INT', 9: 'BTN_A', 10: 'BTN_B', 11: 'LED_A',
      12: 'EN_RESET', 13: 'UART_TX', 14: 'UART_RX', 15: 'VBUS_SENSE', 16: 'GND'
    },
    pinoutSource: '本板 ESP32-S3 主控模块插座互连定义（模块载板，非芯片封装引脚）'
  },
  { id: 'C4', symbol: capSym(), footprint: 'C0603', value: '1uF', pins: { 1: '3V3', 2: 'GND' } },
  { id: 'R4', symbol: 'RES', footprint: 'R0603', value: '10k', pins: { 1: '3V3', 2: 'EN_RESET' } },
  { id: 'R8', symbol: 'RES', footprint: 'R0603', value: '100k', pins: { 1: 'VBUS_5V', 2: 'VBUS_SENSE' } },
  { id: 'R9', symbol: 'RES', footprint: 'R0603', value: '100k', pins: { 1: 'VBUS_SENSE', 2: 'GND' } },
  {
    id: 'SW1', symbol: { name: 'TACT_SW', designator: 'SW', pins: ['1:A', '2:B'] },
    footprint: sw2('SW_6X6_SMD'), value: 'RESET', pins: { 1: 'EN_RESET', 2: 'GND' }
  },
  {
    id: 'SW2', symbol: { name: 'TACT_SW', designator: 'SW', pins: ['1:A', '2:B'] },
    footprint: sw2('SW_6X6_SMD'), value: 'KEY_A', pins: { 1: 'BTN_A', 2: 'GND' }
  },
  {
    id: 'SW3', symbol: { name: 'TACT_SW', designator: 'SW', pins: ['1:A', '2:B'] },
    footprint: sw2('SW_6X6_SMD'), value: 'BOOT', pins: { 1: 'BTN_B', 2: 'GND' }
  },
  // ---- IMU（双 MPU-6050 冗余） ----
  {
    id: 'U2', symbol: { name: 'MPU6050_MODULE', designator: 'U', pins: MPU_PINS },
    footprint: hdr('HDR_8P_MPU', 8), value: 'MPU-6050', autoNC: true,
    pins: { 1: '3V3', 2: 'GND', 3: 'I2C_SCL', 4: 'I2C_SDA', 7: 'GND', 8: 'IMU1_INT' },
    pinoutSource: 'MPU-6050 8 脚模块排针：1 VCC 2 GND 3 SCL 4 SDA 5 XDA 6 XCL 7 AD0 8 INT；AD0=GND→0x68'
  },
  {
    id: 'U7', symbol: { name: 'MPU6050_MODULE', designator: 'U', pins: MPU_PINS },
    footprint: hdr('HDR_8P_MPU', 8), value: 'MPU-6050', autoNC: true,
    pins: { 1: '3V3', 2: 'GND', 3: 'I2C_SCL', 4: 'I2C_SDA', 7: '3V3', 8: 'IMU2_INT' },
    pinoutSource: 'MPU-6050 8 脚模块排针：1 VCC 2 GND 3 SCL 4 SDA 5 XDA 6 XCL 7 AD0 8 INT；AD0=3V3→0x69'
  },
  { id: 'C5', symbol: capSym(), footprint: 'C0603', value: '100nF', pins: { 1: '3V3', 2: 'GND' } },
  { id: 'C6', symbol: capSym(), footprint: 'C0603', value: '100nF', pins: { 1: '3V3', 2: 'GND' } },
  { id: 'R1', symbol: 'RES', footprint: 'R0603', value: '4.7k', pins: { 1: '3V3', 2: 'I2C_SDA' } },
  { id: 'R2', symbol: 'RES', footprint: 'R0603', value: '4.7k', pins: { 1: '3V3', 2: 'I2C_SCL' } },
  // ---- INTERFACE ----
  { id: 'R3', symbol: 'RES', footprint: 'R0603', value: '1k', pins: { 1: 'LED_A', 2: 'LED_DRV' } },
  {
    id: 'D1', symbol: 'LED', footprint: 'LED0603', polarity: { 1: '+', 2: '-' },
    value: 'STATUS', pins: { 1: 'LED_DRV', 2: 'GND' }
  },
  {
    id: 'J2', symbol: { name: 'HDR_4P_I2C_DBG', designator: 'J', pins: ['1:3V3', '2:SDA', '3:SCL', '4:GND'] },
    footprint: hdr('HDR_4P', 4), value: 'I2C_DBG', pins: { 1: '3V3', 2: 'I2C_SDA', 3: 'I2C_SCL', 4: 'GND' }
  },
  {
    id: 'J3', symbol: { name: 'HDR_3P_UART', designator: 'J', pins: ['1:TXD', '2:RXD', '3:GND'] },
    footprint: hdr('HDR_3P', 3), value: 'UART', pins: { 1: 'UART_TX', 2: 'UART_RX', 3: 'GND' }
  },
  // ---- MECH：0 电气引脚图元（Mode A 安全布局载波） ----
  {
    id: 'MH1',
    symbol: {
      name: 'MH_HOLE', designator: 'MH', raw: true, title: 'MH_HOLE',
      pins: [],
      graphics: [{ type: 'RECT', body: { dotX1: -100, dotY1: -100, dotX2: 100, dotY2: 100 } }]
    },
    footprint: mh('MH_3MM'), value: 'M3_HOLE', pins: {}
  }
];

/* ---------- PCB 摆放（mil，Y 向上） ---------- */
const place = {
  // 电源区（上排）
  J1: [400, 2050, 0], C1: [700, 2050, 0], U1: [1000, 2050, 0], C2: [1300, 2050, 0], C3: [1550, 2050, 0],
  // 主控区（中排）
  U3: [1250, 1300, 0], C4: [850, 1620, 0], R4: [1700, 1720, 0],
  SW1: [2080, 1780, 0], SW2: [2080, 1420, 0], SW3: [2080, 1060, 0],
  R8: [1760, 1460, 0], R9: [1760, 1260, 0],
  // 感知区（下排）
  U2: [500, 550, 0], C5: [500, 870, 0],
  U7: [1400, 550, 0], C6: [1400, 870, 0],
  R1: [240, 870, 0], R2: [720, 870, 0],
  // 交互与接口
  R3: [2000, 640, 0], D1: [2230, 640, 0],
  J2: [2320, 330, 0], J3: [2720, 330, 0],
  // 机械
  MH1: [2930, 1900, 0]
};

const design = {
  name: 'pen_mb',
  board: { width: 3250, height: 2350 },
  sheet: { schematic: 'Schematic1', name: 'P1' },
  powers: { VBUS_5V: 'up', '3V3': 'up', GND: 'down' },
  blocks: [
    { title: 'POWER', parts: ['J1', 'C1', 'U1', 'C2', 'C3'] },
    { title: 'MCU', parts: ['U3', 'C4', 'R4', 'R8', 'R9', 'SW1', 'SW2', 'SW3'] },
    { title: 'IMU DUAL', parts: ['U2', 'U7', 'C5', 'C6', 'R1', 'R2'] },
    { title: 'INTERFACE', parts: ['R3', 'D1', 'J2', 'J3'] },
    { title: 'MECH', parts: ['MH1'] }
  ],
  parts,
  pcb: { width: 3250, height: 2350, layout: 'skill', place }
};

if (printDesign) {
  process.stdout.write(JSON.stringify(design, null, 2) + '\n');
  process.exit(0);
}

const tmpDesign = keepDesign || path.join(os.tmpdir(), `pen_mb_${process.pid}.json`);
fs.mkdirSync(path.dirname(tmpDesign), { recursive: true });
fs.writeFileSync(tmpDesign, JSON.stringify(design, null, 2), 'utf8');

const buildArgs = [
  path.join(__dirname, 'build.js'),
  '--design', tmpDesign,
  '--dir', outDir,
  '--layout', 'skill'
];
if (force) buildArgs.push('--force');

const r = spawnSync(process.execPath, buildArgs, { stdio: 'inherit' });
if (!keepDesign) { try { fs.unlinkSync(tmpDesign); } catch (e) { /* ignore */ } }
process.exit(r.status === null ? 1 : r.status);
