#!/usr/bin/env node
'use strict';
/**
 * build_hs_bga_demo.js — 生成「高阶板 hs_bga」演示工程（6 层 + BGA + 高速）。
 *
 * 用法：
 *   node scripts/build_hs_bga_demo.js --out <dir> [--force] [--print-design]
 *
 * 板内容（高速数据采集 / 无线主控核心板，STM32F446ZEJ6 UFBGA144 为中心）：
 *   电源 ：J1 USB-C（6 脚简化）→ L1 磁珠 → VBUS_5V → U1 AMS1117-3.3 → 3V3
 *          → U2 LDO 1V8；D1 VBUS TVS；C1–C4 输入/输出去耦
 *   主控 ：U4 STM32F446ZEJ6 UFBGA144（10×10 mm / 0.8mm pitch / 12×12 球阵，球径 0.4mm）
 *          真实球位（ST DS10689 + STM32_open_pin_data Jx）：VDD×11/VDDUSB/VDDA/VBAT/VREF+/
 *          PDR_ON→3V3；VSS×7/VSSA/VREF-/BYPASS_REG→GND；VCAP_1/VCAP_2 各 2.2µF；
 *          信号球按真实复用功能（USB=PA11/PA12、SDIO=PC8–PC12+PD2、QSPI=PB2/PB6/PF6–PF9 等）；未用球 NC
 *   去耦 ：C6–C25 100nF（20 颗：18×3V3 + 2×1V8）；C36/C37 2.2µF（VCAP_1/2）、C38 100nF（NRST）
 *   时钟 ：Y1 25MHz（4 脚）+ C28/C29 20pF + R1 1M；Y2 32.768kHz + C30/C31 12pF
 *   USB  ：R3/R4 22R 串阻、R5/R6 5.1k CC 下拉、U5 ESD → USB2.0 HS（90Ω 差分）
 *   存储 ：U7 WSON-8 QSPI Flash + R12 上拉 + C33 → QSPI（50Ω）
 *          J3 microSD 8 脚 + R7–R11 10k 上拉 + U6 ESD + C32 → SDIO 4-bit（50Ω）
 *   调试 ：J4 SWD 6 脚、J5 UART 3 脚、SW1 复位、SW2 用户键、D2/D3 指示灯
 *   模拟 ：U8 运放 + R16–R19 分压/反馈 + C34/C35 → ADC 前端
 *   机械 ：MH1–MH4 安装孔（0 电气引脚）+ TP1–TP4 测试点
 *
 * 层叠（6 层，1.6mm）：L1 元件面 / L2 完整 GND 平面 / L3 高速带状线 /
 *                      L4 一般信号 / L5 电源平面 / L6 底层。
 *   层 ID 顺序（S0-1 实测）：1(Top), 15(Inner1), 16(Inner2), 17(Inner3),
 *   18(Inner4), 2(Bottom)；介质 Dielectric2..5 = layerId 362..365。
 *
 * 注：本工程由本仓库自己的生成器产出，inline 符号/封装自绘，不含第三方示例。
 * U4 球位取自 ST 官方 STM32_open_pin_data（mcu/STM32F446Z(C-E)Jx.xml，UFBGA144），
 * 证据落盘于 evidence/hs_bga/s1/stm32f446_ufbga144_pinout.json；
 * 其余器件脚位见 parts[].pinoutSource（凡为简化模型者均已注明）。
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const P = require('./lib/parts');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  if (i < 0) return dflt;
  const v = process.argv[i + 1];
  if (v === undefined || v.startsWith('--')) return true;
  return v;
}

const outDir = arg('out', '');
if (!outDir) {
  console.error('usage: node scripts/build_hs_bga_demo.js --out <dir> [--force]');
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
function sot223(name) {
  return {
    name, designator: 'U',
    pads: [
      [1, -65, -70, 30, 60], [2, 0, -70, 30, 60], [3, 65, -70, 30, 60], [4, 0, 70, 180, 80]
    ],
    outline: [-110, -110, 110, 120]
  };
}
function sot23_3(name) {
  // LDO 1V8 / 1V2：1=GND 2=OUT 3=IN
  return {
    name, designator: 'U',
    pads: [[1, -35, -45, 20, 30], [2, 35, -45, 20, 30], [3, 0, 45, 20, 30]],
    outline: [-60, -75, 60, 75]
  };
}
function sot23_5(name) {
  // 5 脚小 IC（运放 / ESD 阵列）：1..3 下排，4..5 上排
  return {
    name, designator: 'U',
    pads: [
      [1, -55, -45, 20, 30], [2, -18.3, -45, 20, 30], [3, 18.3, -45, 20, 30],
      [4, 18.3, 45, 20, 30], [5, -18.3, 45, 20, 30]
    ],
    outline: [-85, -75, 85, 75]
  };
}
function sot23_6(name) {
  // SOT-23-6：1..3 下排、4..6 上排（USBLC6-2SC6 等 6 脚小 IC）
  return {
    name, designator: 'U',
    pads: [
      [1, -45, -50, 20, 30], [2, 0, -50, 20, 30], [3, 45, -50, 20, 30],
      [4, 45, 50, 20, 30], [5, 0, 50, 20, 30], [6, -45, 50, 20, 30]
    ],
    outline: [-80, -80, 80, 80]
  };
}
function xtal4(name) {
  // 4 脚 3225 晶振：1/3 为晶体端，2/4 为壳体地
  return {
    name, designator: 'Y',
    pads: [[1, -45, 0, 24, 36], [2, 0, -45, 36, 24], [3, 45, 0, 24, 36], [4, 0, 45, 36, 24]],
    outline: [-78, -78, 78, 78]
  };
}
function xtal2(name) {
  // 2 脚 3215 晶振
  return {
    name, designator: 'Y',
    pads: [[1, -40, 0, 24, 30], [2, 40, 0, 24, 30]],
    outline: [-70, -45, 70, 45]
  };
}
function usbc6(name) {
  // USB-C 简化 6 脚：1 VBUS 2 GND 3 CC1 4 CC2 5 D+ 6 D-
  const pads = [];
  for (let i = 0; i < 6; i++) pads.push([i + 1, -125 + i * 50, 0, 30, 40]);
  return { name, designator: 'J', pads, outline: [-175, -70, 175, 70] };
}
function microsd8(name) {
  const pads = [];
  for (let i = 0; i < 8; i++) pads.push([i + 1, -175 + i * 50, 0, 26, 46]);
  return { name, designator: 'J', pads, outline: [-220, -90, 220, 90] };
}
function wson8(name) {
  return {
    name, designator: 'U',
    pads: [
      [1, -55, 45, 20, 30], [2, -18.3, 45, 20, 30], [3, 18.3, 45, 20, 30], [4, 55, 45, 20, 30],
      [5, 55, -45, 20, 30], [6, 18.3, -45, 20, 30], [7, -18.3, -45, 20, 30], [8, -55, -45, 20, 30]
    ],
    outline: [-90, -70, 90, 70]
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
  return { name, designator: 'MH', pads: [], outline: [-120, -120, 120, 120] };
}
function tp(name) {
  // 测试点封装：inline 自绘圆焊盘（0.5mm = 19.685 mil）。不用库模板 TP0.5：
  // 真实客户端打开该模板生成的 footprint 文档后保存时，会把引用它的 4 个元件的
  // Footprint 属性清掉（2026-12-19 与 S3 实测，pads 328→324）；inline 封装无此问题。
  return {
    name, designator: 'TP',
    pads: [{ num: '1', x: 0, y: 0, w: 19.685, h: 19.685, padType: 'ELLIPSE' }],
    outline: [-20, -20, 20, 20]
  };
}

/* ---------- 器件定义 ---------- */
const parts = [];
function add(p) { parts.push(p); return p; }
function res(id, value, a, b) {
  return add({ id, symbol: 'RES', footprint: 'R0603', value, pins: { 1: a, 2: b } });
}
function cap(id, value, a, b) {
  return add({ id, symbol: 'CAP', footprint: 'C0603', value, pins: { 1: a, 2: b } });
}

/* ---- POWER（11）：USB-C → 磁珠 → LDO 3V3 / 1V8 / 1V2 ---- */
add({
  // 引脚排布（2026-12-20 评审整改 S3）：VBUS(1) 移到右列最下，出线柱避开 U1 的 VBUS_5V 旗标；
  // 电气编号/名称/连线不变。
  id: 'J1', symbol: { name: 'USB_C_6P', designator: 'J', pins: ['5:DP::L', '3:CC1::L', '1:VBUS::L', '2:GND::R', '4:CC2::R', '6:DN::R'] },
  footprint: usbc6('USB_C_6P'), value: 'USB-C 5V',
  pins: { 1: 'VBUS_USB', 2: 'GND', 3: 'CC1', 4: 'CC2', 5: 'CONN_DP', 6: 'CONN_DN' },
  pinoutSource: '6 脚 USB-C 受电/数据座简化模型：1=VBUS, 2=GND, 3=CC1, 4=CC2, 5=D+, 6=D-（具体座子按选型手册核对外壳/固定脚）'
});
add({
  id: 'L1', symbol: { name: 'BEAD', designator: 'L', pins: ['1:A', '2:B'] },
  footprint: { name: 'L0603_BEAD', designator: 'L', pads: [[1, -40, 0, 30, 30], [2, 40, 0, 30, 30]], outline: [-70, -40, 70, 40] },
  value: '600R@100MHz', pins: { 1: 'VBUS_USB', 2: 'VBUS_5V' }
});
add({
  id: 'D1', symbol: { name: 'TVS_VBUS', designator: 'D', pins: ['1:K', '2:A'] },
  footprint: { name: 'SOD123_TVS', designator: 'D', pads: [[1, -60, 0, 40, 40], [2, 60, 0, 40, 40]], outline: [-105, -55, 105, 55] },
  value: 'SMBJ5.0A', pins: { 1: 'VBUS_5V', 2: 'GND' }
});
add({
  id: 'U1', symbol: { name: 'LDO_AMS1117_3V3', designator: 'U', pins: ['1:GND', '2:VOUT', '3:VIN', '4:VOUT'] },
  footprint: sot223('SOT-223_AMS1117'), value: 'AMS1117-3.3',
  pins: { 1: 'GND', 2: '3V3', 3: 'VBUS_5V', 4: '3V3' },
  pinoutSource: 'AMS1117 SOT-223: 1=GND, 2=VOUT, 3=VIN, 4=VOUT(tab)'
});
add({
  id: 'U2', symbol: { name: 'LDO_1V8', designator: 'U', pins: ['1:GND', '2:OUT', '3:IN'] },
  footprint: sot23_3('SOT-23-3_LDO18'), value: 'LDO 1.8V',
  pins: { 1: 'GND', 2: '1V8', 3: '3V3' },
  pinoutSource: 'XC6206P182MR SOT-23-3: 1=VSS(GND), 2=VOUT, 3=VIN（与当前脚位一致）'
});
cap('C1', '10uF', 'VBUS_5V', 'GND');
cap('C2', '10uF', '3V3', 'GND');
cap('C3', '1uF', '3V3', 'GND');
cap('C4', '1uF', '1V8', 'GND');

/* ---- MCU：U4 STM32F446ZEJ6 UFBGA144（10×10 mm / 0.8mm pitch / 12×12 球阵） ----
 * 真实球位来自 ST 官方引脚数据 STM32_open_pin_data（mcu/STM32F446Z(C-E)Jx.xml，UFBGA144）：
 *   VDD  = D3,F4,F5,F6,F7,F8,F9,F10,G5,G6,G7        VDDUSB=C11  VDDA=M1  VBAT=C2
 *   VREF+=L1  PDR_ON=E5（接 VDD 启用内部 PDR）      → 3V3
 *   VSS  = D2,E6,E7,G4,G8,G10,H6   VSSA=J1  VREF-=K1
 *   BYPASS_REG=H5（接 GND 启用内部稳压器）          → GND
 *   VCAP_1=H7, VCAP_2=G9（各 2.2µF 到 GND）         NRST=F1  BOOT0=D5
 * 信号（按芯片复用功能）：
 *   USB_DP=PA12(B12)  USB_DN=PA11(C12)              SDIO: PC8(F11) PC9(E11) PC10(B11) PC11(B10) PC12(C10) PD2(E9)
 *   QSPI: PB2(J5) PB6(C6) PF8(G3) PF9(G2) PF7(F2) PF6(F3)
 *   OSC_IN=PH0(D1) OSC_OUT=PH1(E1) RTC=PC14(B1)/PC15(C1)
 *   SWDIO=PA13(A12) SWCLK=PA14(A11) SWO=PB3(A7) UART=PA9(D12)/PA10(D11)
 *   BTN_USER=PA0-WKUP(J2) LED_STAT=PB0(L4) ADC_IN1=PA1(K2)
 * 其余 88 个球未使用 → NC（设计层 autoNC 约定）。
 */
const BALLS = P.bgaPinNames(12, 12); // A1..M12，JEDEC 跳过 I/O/Q/S/X/Z
const BGA_ASSIGN = {
  // 3V3：VDD×11 + VDDUSB + VDDA + VBAT + VREF+ + PDR_ON
  D3: '3V3', F4: '3V3', F5: '3V3', F6: '3V3', F7: '3V3', F8: '3V3', F9: '3V3', F10: '3V3',
  G5: '3V3', G6: '3V3', G7: '3V3', C11: '3V3', M1: '3V3', C2: '3V3', L1: '3V3', E5: '3V3',
  // GND：VSS×7 + VSSA + VREF- + BYPASS_REG
  D2: 'GND', E6: 'GND', E7: 'GND', G4: 'GND', G8: 'GND', G10: 'GND', H6: 'GND',
  J1: 'GND', K1: 'GND', H5: 'GND',
  // 内核稳压器外接电容（新网络，各 2.2µF 到 GND）
  H7: 'VCAP_1', G9: 'VCAP_2',
  // 信号
  B12: 'USB_DP', C12: 'USB_DN',
  C10: 'SD_CLK', E9: 'SD_CMD', F11: 'SD_D0', E11: 'SD_D1', B11: 'SD_D2', B10: 'SD_D3',
  J5: 'QSPI_CLK', C6: 'QSPI_CS', G3: 'QSPI_D0', G2: 'QSPI_D1', F2: 'QSPI_D2', F3: 'QSPI_D3',
  D1: 'OSC_IN', E1: 'OSC_OUT', B1: 'RTC_XI', C1: 'RTC_XO',
  A12: 'SWDIO', A11: 'SWCLK', F1: 'NRST', D5: 'BOOT0',
  D12: 'UART_TX', D11: 'UART_RX', A7: 'SWO',
  J2: 'BTN_USER', L4: 'LED_STAT', K2: 'ADC_IN1'
};
const bgaPins = {};
BALLS.forEach((ball) => { bgaPins[ball] = BGA_ASSIGN[ball] || 'NC'; });
add({
  id: 'U4',
  symbol: P.bgaSymbol({
    name: 'BGA144_STM32F446', designator: 'U', rows: 12, cols: 12,
    pinsPerSide: 72, pinPitch: 20, pinLen: 20
  }),
  footprint: P.bgaFootprint({
    name: 'UFBGA144_P0P8', rows: 12, cols: 12, pitchMil: 31.5, ballDiaMil: 15.7
  }),
  value: 'STM32F446ZEJ6',
  pins: bgaPins,
  pinoutSource: 'ST STM32F446Z(C-E)Jx UFBGA144（10×10 mm，0.8 mm）：球位取自 ST 官方引脚数据 STM32_open_pin_data（mcu/STM32F446Z(C-E)Jx.xml）与数据手册 DS10689（DocID027107）；'
    + '型号 STM32F446ZEJ6（订货码 J = UFBGA 10×10 mm / 0.8 mm；T = LQFP144，H = UFBGA 7×7 mm / 0.5 mm）'
});

/* ---- 去耦电容阵列（20）：C6–C23 3V3 + C24/C25 1V8；MCU 专用 C36/C37（VCAP 2.2µF）、C38（NRST 100nF） ---- */
for (let i = 6; i <= 23; i++) cap('C' + i, '100nF', '3V3', 'GND');
cap('C24', '100nF', '1V8', 'GND');
cap('C25', '100nF', '1V8', 'GND');
cap('C36', '2.2uF', 'VCAP_1', 'GND');
cap('C37', '2.2uF', 'VCAP_2', 'GND');
cap('C38', '100nF', 'NRST', 'GND');

/* ---- CLOCK（7） ---- */
add({
  id: 'Y1', symbol: { name: 'XTAL_25M_4P', designator: 'Y', pins: ['1:XIN', '2:GND', '3:XOUT', '4:GND'] },
  footprint: xtal4('XTAL_3225_4P'), value: '25MHz',
  pins: { 1: 'OSC_IN', 2: 'GND', 3: 'OSC_OUT', 4: 'GND' }
});
cap('C28', '20pF', 'OSC_IN', 'GND');
cap('C29', '20pF', 'OSC_OUT', 'GND');
res('R1', '1M', 'OSC_IN', 'OSC_OUT');
add({
  id: 'Y2', symbol: { name: 'XTAL_32K_2P', designator: 'Y', pins: ['1:XI', '2:XO'] },
  footprint: xtal2('XTAL_3215_2P'), value: '32.768kHz',
  pins: { 1: 'RTC_XI', 2: 'RTC_XO' }
});
cap('C30', '12pF', 'RTC_XI', 'GND');
cap('C31', '12pF', 'RTC_XO', 'GND');

/* ---- USB2.0 HS（5）：22R 串阻 ×2、CC 下拉 ×2、ESD ---- */
// R3/R4 保持水平排布（不要叠成竖列：竖排时 R4 的端口体会压到 R3 的 CONN_DP 短桩）
res('R3', '22R', 'USB_DP', 'CONN_DP').rotation = 0;
res('R4', '22R', 'USB_DN', 'CONN_DN').rotation = 0;
res('R5', '5.1k', 'CC1', 'GND');
res('R6', '5.1k', 'CC2', 'GND');
add({
  // 真实 USBLC6-2SC6（SOT-23-6）：1/6=I/O1、3/4=I/O2、2=GND、5=VBUS
  id: 'U5', symbol: { name: 'USBLC6_2SC6', designator: 'U', pins: ['1:I/O1', '2:GND', '3:I/O2', '4:I/O2', '5:VBUS', '6:I/O1'] },
  footprint: sot23_6('SOT-23-6_USBLC6'), value: 'USBLC6-2SC6',
  pins: { 1: 'CONN_DP', 2: 'GND', 3: 'CONN_DN', 4: 'CONN_DN', 5: 'VBUS_USB', 6: 'CONN_DP' },
  pinoutSource: 'ST USBLC6-2SC6 (SOT-23-6): 1/6=I/O1, 2=GND, 3/4=I/O2, 5=VBUS'
});

/* ---- QSPI Flash（3） ---- */
add({
  id: 'U7', symbol: { name: 'W25Q128_WSON8', designator: 'U', pins: ['1:CS#', '2:DO(IO1)', '3:WP#(IO2)', '4:GND', '5:DI(IO0)', '6:CLK', '7:HOLD#(IO3)', '8:VCC'] },
  footprint: wson8('WSON-8_6X5'), value: 'W25Q128JV',
  pins: { 1: 'QSPI_CS', 2: 'QSPI_D1', 3: 'QSPI_D2', 4: 'GND', 5: 'QSPI_D0', 6: 'QSPI_CLK', 7: 'QSPI_D3', 8: '3V3' },
  pinoutSource: 'Winbond W25Q128JV WSON-8 (6×5 mm): 1=CS#, 2=DO(IO1), 3=WP#(IO2), 4=GND, 5=DI(IO0), 6=CLK, 7=HOLD#/RESET#(IO3), 8=VCC（与数据手册脚位一致）'
});
res('R12', '10k', 'QSPI_CS', '3V3');
cap('C33', '100nF', '3V3', 'GND');

/* ---- SDIO 4-bit（8） ---- */
add({
  // 引脚排布（2026-12-20 评审整改 S3）：符号内把 VDD(4) 放到右列最上、VSS(6) 放到右列最下，
  // 电源脚有独立上下出口可挂真正的电源符号；电气编号/名称/连线不变。
  id: 'J3', symbol: { name: 'MICROSD_8P', designator: 'J', pins: ['1:DAT2::L', '3:CMD::L', '5:CLK::L', '7:DAT0::L', '6:VSS::R', '2:DAT3::R', '8:DAT1::R', '4:VDD::R'] },
  footprint: microsd8('MICROSD_8P'), value: 'microSD',
  pins: { 1: 'SD_D2', 2: 'SD_D3', 3: 'SD_CMD', 4: '3V3', 5: 'SD_CLK', 6: 'GND', 7: 'SD_D0', 8: 'SD_D1' },
  pinoutSource: 'microSD 8P 标准：1=DAT2, 2=CD/DAT3, 3=CMD, 4=VDD, 5=CLK, 6=VSS, 7=DAT0, 8=DAT1'
});
res('R7', '10k', 'SD_CMD', '3V3');
res('R8', '10k', 'SD_D0', '3V3');
res('R9', '10k', 'SD_D1', '3V3');
res('R10', '10k', 'SD_D2', '3V3');
res('R11', '10k', 'SD_D3', '3V3');
add({
  id: 'U6', symbol: { name: 'ESD4_SD', designator: 'U', pins: ['1:D0', '2:D1', '3:D2', '4:D3', '5:GND'] },
  footprint: sot23_5('SOT-23-5_ESD4'), value: 'ESD4',
  pins: { 1: 'SD_D0', 2: 'SD_D1', 3: 'SD_D2', 4: 'SD_D3', 5: 'GND' },
  pinoutSource: '通用 4 路 ESD 阵列（4×I/O + GND，SOT-23-5 演示封装）；实件（如 SRV05-4 / USBLC6-4SC6，SOT-23-6 含 VCC 脚）替换时需改封装与脚数'
});
cap('C32', '1uF', '3V3', 'GND');

/* ---- DEBUG / INTERACTIVE（10） ---- */
add({
  // 引脚排布（2026-12-20 评审整改 S3）：3V3(1) 移到左列最上（远离 J5 一侧），GND(5) 留在右列最下；
  // 电气编号/名称/连线不变。
  id: 'J4', symbol: { name: 'SWD_6P', designator: 'J', pins: ['2:SWDIO::L', '3:SWCLK::L', '5:GND::L', '1:3V3::R', '4:NRST::R', '6:SWO::R'] },
  footprint: hdr('HDR_6P_SWD', 6), value: 'SWD',
  pins: { 1: '3V3', 2: 'SWDIO', 3: 'SWCLK', 4: 'NRST', 5: 'GND', 6: 'SWO' },
  pinoutSource: '自定义 6P SWD 排针（板侧定义：1=3V3, 2=SWDIO, 3=SWCLK, 4=NRST, 5=GND, 6=SWO；非 ST-Link 20P 标准）'
});
add({
  id: 'J5', symbol: { name: 'UART_3P', designator: 'J', pins: ['1:TXD', '2:RXD', '3:GND'] },
  footprint: hdr('HDR_3P_UART', 3), value: 'UART',
  pins: { 1: 'UART_TX', 2: 'UART_RX', 3: 'GND' },
  pinoutSource: '自定义 3P UART 排针（板侧命名：1=MCU TXD, 2=MCU RXD, 3=GND）'
});
add({
  id: 'SW1', symbol: { name: 'TACT_SW', designator: 'SW', pins: ['1:A', '2:B'] },
  footprint: sw2('SW_6X6_SMD'), value: 'RESET', pins: { 1: 'NRST', 2: 'GND' }
});
add({
  id: 'SW2', symbol: { name: 'TACT_SW', designator: 'SW', pins: ['1:A', '2:B'] },
  footprint: sw2('SW_6X6_SMD'), value: 'KEY_USER', pins: { 1: 'BTN_USER', 2: 'GND' }
});
add({
  id: 'D2', symbol: 'LED', footprint: 'LED0603', polarity: { 1: '+', 2: '-' },
  value: 'STATUS', pins: { 1: 'LED_DRV', 2: 'GND' }
});
res('R13', '1k', 'LED_STAT', 'LED_DRV');
add({
  id: 'D3', symbol: 'LED', footprint: 'LED0603', polarity: { 1: '+', 2: '-' },
  value: 'PWR', pins: { 1: '3V3', 2: 'LED_CATH' }
});
res('R14', '1k', 'LED_CATH', 'GND');
res('R15', '10k', 'BTN_USER', '3V3');
res('R2', '10k', 'BOOT0', 'GND');

/* ---- ADC 前端（7） ---- */
add({
  // 引脚排布（2026-12-20 评审整改 S3）：V+(5) 移到右列最上，1V8 电源脚有独立向上出口；
  // 电气编号/名称/连线不变。
  id: 'U8', symbol: { name: 'OPAMP_5P', designator: 'U', pins: ['5:V+::L', '1:OUT::L', '3:IN+::L', '2:V-::R', '4:IN-::R'] },
  footprint: sot23_5('SOT-23-5_OPAMP'), value: 'OPA340',
  pins: { 1: 'ADC_OUT', 2: 'GND', 3: 'ADC_MID', 4: 'ADC_FB', 5: '1V8' },
  pinoutSource: 'TI OPA340 SOT-23-5 (DBV): 1=OUT, 2=V-, 3=+IN, 4=-IN, 5=V+（与当前脚位一致）'
});
res('R16', '1k', 'ADC_IN1', 'ADC_MID');
res('R17', '1k', 'ADC_MID', 'GND');
res('R18', '10k', 'ADC_OUT', 'ADC_FB');
res('R19', '1k', 'ADC_FB', 'GND');
cap('C34', '100nF', '1V8', 'GND');
cap('C35', '100nF', 'ADC_OUT', 'GND');

/* ---- MECH + TEST POINT（8） ---- */
for (const id of ['MH1', 'MH2', 'MH3', 'MH4']) {
  add({
    id,
    symbol: {
      name: 'MH_HOLE', designator: 'MH', raw: true, title: 'MH_HOLE',
      pins: [], graphics: [{ type: 'RECT', body: { dotX1: -100, dotY1: -100, dotX2: 100, dotY2: 100 } }]
    },
    footprint: mh('MH_3MM'), value: 'M3_HOLE', pins: {}
  });
}
const TP_NETS = { TP1: '3V3', TP2: '1V8', TP3: 'NRST', TP4: 'ADC_OUT' };
for (const [id, net] of Object.entries(TP_NETS)) {
  add({
    id, symbol: { name: 'TP', designator: 'TP', pins: ['1:TP'] },
    footprint: tp('TP_0P5'), value: 'TP_' + net, pins: { 1: net }
  });
}

/* ---------- PCB 摆放（mil，Y 向上） ---------- */
const place = {
  // ===== 布局原则（2026-12-19 重排）：以 U4 (1400,1100) 为锚 =====
  // 1) 电源带（上排 y=1950）：J1 → L1 → U1 → U2 单向
  J1: [420, 1950, 0], L1: [660, 1950, 0], D1: [840, 1950, 0], U1: [1060, 1950, 0],
  C1: [1300, 1950, 0], C2: [1500, 1950, 0], C3: [1700, 1950, 0], C4: [1900, 1950, 0],
  U2: [2100, 1950, 0],
  // USB CC 下拉（J1 下方）
  R5: [420, 1850, 0], R6: [580, 1850, 0],
  // 2) 去耦环：贴 U4 四周（下/上/左/右 + 第二圈），全部 ≤200 mil
  C6: [1250, 888, 0], C7: [1350, 888, 0], C8: [1450, 888, 0], C9: [1690, 1360, 0],
  C10: [1250, 1310, 0], C11: [1350, 1310, 0], C12: [1450, 1310, 0], C13: [1550, 1310, 0],
  C14: [1160, 1000, 0], C15: [1160, 1060, 0], C16: [1160, 1160, 0], C17: [1160, 1220, 0],
  C18: [1640, 1000, 0], C19: [1640, 1060, 0], C20: [1640, 1160, 0], C21: [1640, 1220, 0],
  C22: [1160, 940, 0],
  C23: [1640, 960, 0],
  // MCU 专用：VCAP_1/2 2.2µF 与 NRST 100nF（贴 U4 下沿）
  C36: [1260, 835, 0], C37: [1365, 835, 0], C38: [1690, 880, 0],
  C32: [1150, 1285, 0], C33: [1650, 1300, 0],
  C24: [1760, 1070, 0], C25: [1760, 1125, 0],
  // 3) 主控 BGA
  U4: [1400, 1100, 0],
  // USB 串阻（贴 K9/K10 下方）与 ESD
  R3: [1470, 830, 0], R4: [1590, 830, 0], U5: [1750, 760, 0],
  // 4) 时钟：Y1 靠 L11/L12（右下）；Y2 靠 M1/M2（左下）
  Y1: [1850, 920, 0], C28: [1980, 880, 0], C29: [1980, 960, 0], R1: [2110, 920, 0],
  Y2: [1010, 930, 0], C30: [1010, 850, 0], C31: [1010, 1010, 0],
  // 5) QSPI（U4 正下方）
  U7: [1450, 560, 0], R12: [1640, 600, 0],
  // 6) SDIO 卡座组（候选1：回到板右原落点——板右下开阔区，L1/L2 出线通道无遮挡）
  J3: [2350, 420, 0], U6: [2020, 520, 0],
  R7: [1880, 230, 0], R8: [2030, 230, 0], R9: [2180, 230, 0], R10: [2330, 230, 0], R11: [2460, 230, 0],
  // 7) 调试与交互（下方中左）
  J4: [1150, 360, 0], J5: [1150, 240, 0],
  SW1: [1600, 360, 0], SW2: [1600, 240, 0],
  D2: [1000, 150, 0], R13: [1120, 150, 0], D3: [1250, 150, 0],
  R14: [1370, 150, 0], R15: [1490, 150, 0], R2: [1610, 150, 0],
  // 8) ADC 前端（右下）
  U8: [2050, 700, 0], R16: [1900, 800, 0], R17: [2010, 800, 0], R18: [2120, 800, 0],
  R19: [2230, 700, 0], C34: [1900, 700, 0], C35: [1900, 620, 0],
  // 9) 机械 / 测试点
  MH1: [150, 150, 0], MH2: [2650, 150, 0], MH3: [150, 2050, 0], MH4: [2660, 2040, 0],
  TP1: [1700, 2080, 0], TP2: [1850, 2080, 0], TP3: [2000, 2080, 0], TP4: [2150, 2080, 0]
};

/* ---------- 高速网络声明 ---------- */
const nets = {
  USB_DP: { diffPair: 'USB', diffPositive: true, impedance: 90, width: 10, lengthGroup: 'USB_HS', lengthToleranceMil: 5 },
  USB_DN: { diffPair: 'USB', diffPositive: false, impedance: 90, width: 10, lengthGroup: 'USB_HS', lengthToleranceMil: 5 },
  // 评审 S6 补丁：连接器侧（R3/R4 之后到 J1/U5 的 CONN_DP/CONN_DN）同样按 90Ω 差分 ±5 mil 约束，
  // 与本页注记“USB_DP/USB_DN 为 90Ω 差分”覆盖的范围对齐（网名不变，仅补声明）。
  CONN_DP: { diffPair: 'USB_CONN', diffPositive: true, impedance: 90, width: 10, lengthGroup: 'USB_HS', lengthToleranceMil: 5 },
  CONN_DN: { diffPair: 'USB_CONN', diffPositive: false, impedance: 90, width: 10, lengthGroup: 'USB_HS', lengthToleranceMil: 5 }
};
for (const n of ['SD_CLK', 'SD_CMD', 'SD_D0', 'SD_D1', 'SD_D2', 'SD_D3']) {
  nets[n] = { impedance: 50, width: 8, lengthGroup: 'SDIO', lengthToleranceMil: 20 };
}
for (const n of ['QSPI_CLK', 'QSPI_CS', 'QSPI_D0', 'QSPI_D1', 'QSPI_D2', 'QSPI_D3']) {
  nets[n] = { impedance: 50, width: 8, lengthGroup: 'QSPI', lengthToleranceMil: 20 };
}
// 电源网络线宽（handoff annotation）
nets['VBUS_5V'] = { width: 25 };
nets['VBUS_USB'] = { width: 25 };
nets['3V3'] = { width: 20 };
nets['1V8'] = { width: 14 };
nets['VCAP_1'] = { width: 14 };
nets['VCAP_2'] = { width: 14 };
nets['GND'] = { width: 20 };

const design = {
  name: 'hs_bga',
  board: { width: 2800, height: 2200 },
  sheets: 3,
  // 去耦电容并排 bank 每行 11 个（两行），避免超宽单行把图幅撑到 A0
  layout: { bankMaxCols: 11 },
  sheetNames: ['POWER_USB', 'MCU_CLK', 'IO_MECH'],
  sheet: { schematic: 'Schematic1', name: 'P1' },
  powers: { GND: 'down', '3V3': 'up', '1V8': 'up', VBUS_5V: 'up', VBUS_USB: 'up' },
  nets,
  // 模块分组：每块画一个矩形框；title 为「中文类型 + 英文代号」，desc 为中文说明。
  blocks: [
    { title: '电源 POWER', sheet: 1, desc: 'USB-C 5V 输入（J1）→ 磁珠 L1 → VBUS_5V；AMS1117-3.3（U1）→ 3V3；U2 产生 1V8；C1–C4 输入/输出去耦',
      parts: ['J1', 'L1', 'D1', 'U1', 'U2', 'C1', 'C2', 'C3', 'C4'] },
    { title: 'USB 接口 USB', sheet: 1, desc: 'R3/R4 22Ω 串联匹配，R5/R6 5.1kΩ CC 下拉，U5（USBLC6-2SC6）ESD 保护；USB_DP/USB_DN 90Ω 差分 ±5 mil',
      parts: ['R3', 'R4', 'R5', 'R6', 'U5'] },
    { title: '主控 MCU', sheet: 2, desc: 'STM32F446ZEJ6（U4，UFBGA144，12×12 球阵）；按 ST DS10689 真实球位：VDD/VSS/VCAP_1/VCAP_2 与 USB/SD/QSPI 信号球见引脚表；C36/C37 VCAP 2.2µF、C38 NRST 100nF 随本块',
      parts: ['U4', 'C36', 'C37', 'C38'] },
    { title: '去耦电容 DECOUP', sheet: 2, desc: 'C6–C23 100nF（3V3×18）、C24/C25 100nF（1V8）；要求贴近 U4 四周 ≤200 mil',
      parts: Array.from({ length: 20 }, (_, i) => 'C' + (6 + i)) },
    { title: '时钟 CLOCK', sheet: 2, desc: 'Y1 25MHz 主晶振（C28/C29 20pF、R1 1MΩ）；Y2 32.768kHz RTC 晶振（C30/C31 12pF）',
      parts: ['Y1', 'Y2', 'C28', 'C29', 'C30', 'C31', 'R1'] },
    { title: 'QSPI 闪存 QSPI', sheet: 2, desc: 'W25Q128JV（U7）四线 QSPI；R12 10kΩ 上拉 CS，C33 100nF 去耦；50Ω ±20 mil 等长',
      parts: ['U7', 'R12', 'C33'] },
    { title: 'SD 卡接口 SDIO', sheet: 3, desc: 'microSD 卡座 J3；R7–R11 10kΩ 上拉，U6（ESD4）保护，C32 1uF 去耦；50Ω 4-bit ±20 mil 等长',
      parts: ['J3', 'R7', 'R8', 'R9', 'R10', 'R11', 'U6', 'C32'] },
    { title: '调试与交互 DEBUG', sheet: 3, desc: 'SWD（J4 6P）、UART（J5 3P）、复位键 SW1、用户键 SW2、电源/状态灯 D2/D3 及 R13–R15、BOOT0 下拉 R2',
      parts: ['J4', 'J5', 'SW1', 'SW2', 'D2', 'D3', 'R13', 'R14', 'R15', 'R2'] },
    { title: '模拟采集 ADC', sheet: 3, desc: '运放 U8（OPA340）与 R16–R19 分压/反馈、C34/C35 滤波；输出 ADC_OUT 至 MCU（TP4 测试点）',
      parts: ['U8', 'R16', 'R17', 'R18', 'R19', 'C34', 'C35'] },
    { title: '机械与测试点 MECH', sheet: 3, desc: 'MH1–MH4 M3 安装孔（无电气引脚）；TP1 3V3 / TP2 1V8 / TP3 NRST / TP4 ADC_OUT 测试点',
      parts: ['MH1', 'MH2', 'MH3', 'MH4', 'TP1', 'TP2', 'TP3', 'TP4'] }
  ],
  // 页面级中文注记（画在每页内容框下方的文字）
  sheetNotes: {
    1: '注：本页为电源与 USB 接口。电源树：USB-C 5V → L1 磁珠 → VBUS_5V → U1 AMS1117-3.3（3V3）→ U2（1V8）；USB 数据对 USB_DP/USB_DN 为 90Ω 差分。',
    2: '注：本页为主控、时钟、QSPI 闪存与去耦电容。高速信号（SDIO / QSPI 50Ω，USB 90Ω 差分）需按叠层做阻抗控制与等长。',
    3: '注：本页为 SD 卡接口、调试/交互、模拟采集前端与机械件/测试点。'
  },
  parts,
  expect: {
    highspeed: {
      diffPairs: [
        { name: 'USB', positive: 'USB_DP', negative: 'USB_DN', targetImpedance: 90, gapMil: 6, lengthToleranceMil: 5 },
        { name: 'USB_CONN', positive: 'CONN_DP', negative: 'CONN_DN', targetImpedance: 90, gapMil: 6, lengthToleranceMil: 5 }
      ],
      lengthGroups: [
        { name: 'USB_HS', nets: ['USB_DP', 'USB_DN', 'CONN_DP', 'CONN_DN'], toleranceMil: 5 },
        { name: 'SDIO', nets: ['SD_CLK', 'SD_CMD', 'SD_D0', 'SD_D1', 'SD_D2', 'SD_D3'], toleranceMil: 20 },
        { name: 'QSPI', nets: ['QSPI_CLK', 'QSPI_CS', 'QSPI_D0', 'QSPI_D1', 'QSPI_D2', 'QSPI_D3'], toleranceMil: 20 }
      ],
      referencePlanes: [{ net: 'GND', layer: 15 }, { net: '3V3', layer: 18 }]
    }
  },
  pcb: {
    layout: 'skill',
    place,
    layers: 6,
    respectBoardSize: true,
    // 6 层 1.6mm 叠层：L1 铜 / 介质 ×4 / L6 铜；单位 mil
    //   Dielectric2..5 = layerId 362..365（与客户端 S0-1 合成一致）
    stackup: [
      { layerId: 361, kind: 'dielectric', material: 'FR4', thickness: 13.5, permittivity: 4.3, lossTangent: 0.02 },
      { layerId: 362, kind: 'dielectric', material: 'FR4', thickness: 8.0, permittivity: 4.3, lossTangent: 0.02 },
      { layerId: 363, kind: 'dielectric', material: 'FR4', thickness: 8.0, permittivity: 4.3, lossTangent: 0.02 },
      { layerId: 364, kind: 'dielectric', material: 'FR4', thickness: 8.0, permittivity: 4.3, lossTangent: 0.02 },
      { layerId: 365, kind: 'dielectric', material: 'FR4', thickness: 16.434, permittivity: 4.5, lossTangent: 0.02 }
    ]
  }
};

if (printDesign) {
  process.stdout.write(JSON.stringify(design, null, 2) + '\n');
  process.exit(0);
}

const tmpDesign = keepDesign || path.join(os.tmpdir(), `hs_bga_${process.pid}.json`);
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
