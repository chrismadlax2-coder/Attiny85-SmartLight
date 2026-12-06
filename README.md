# Attiny85-SmartLight — ATtiny85 × 4 顆角落 WS2812B 控制器

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](./LICENSE)

本專案為開源硬體與韌體設計，包含通過 KiCad 10 ERC／DRC 零違規驗證與麵包板實測的 **PCB Rev 1.1** 與 **Firmware v1.0**。

![3D 立體預覽](./output/pcb_3d_iso.png)

| 頂面 3D 預覽（雙面 GND 鋪銅 + 四角落 WS2812B） | 底面 3D 預覽（45° 倒角佈線 + M3 禁止鋪銅環） |
| :---: | :---: |
| ![頂面 3D 預覽](./output/pcb_3d_top.png) | ![底面 3D 預覽](./output/pcb_3d_bottom.png) |

---

## 1. 硬體摘要（PCB Rev 1.1）

- **板材規格**：`50 × 50 mm` 雙層板（FR-4 1.6 mm / 1 oz 銅厚）、**R3.0 mm 四角圓角**、雙面 GND 鋪銅（25 顆 GND 縫合貫孔 + 10 顆元件就近接地貫孔）、全板 45° 倒角佈線。
- **機構固定**：2 顆對稱 **M3 非鍍銅固定孔**（`H1`、`H2`，孔距 `37.0 mm`），雙面周圍皆設 Ø7.0 mm 圓形禁止鋪銅隔離區防止螺絲短路。
- **電源與保護**：`J1` 2-pin 5.08 mm 螺絲端子台輸入 5V → `Q1`（`AO3401A` P-MOSFET）無壓降防反接保護（`/5V_RAW` 與 `Q1` 輸出為 `2.0 mm`、4 顆倒 T 並聯貫孔 + 正面實心三角銅箔、`1.0 mm` 主幹、`J1.2` 1.5× 加寬 X 跨接橋）→ `C1`（100 µF/16V 儲能）+ 各 IC/LED 獨立 100 nF 去耦電容。
- **腳位配置**：
  - `PB4`（DIP-8 第 3 腳）：經 `R2`（330 Ω）驅動四角落 `D1（左上）→ D2（左下）→ D3（右下）→ D4（右上）→ J3（3-pin DOUT 擴充）`
  - `PB3`（DIP-8 第 2 腳）：`SW1`（MODE 輕觸開關，低電位觸發 + `R3` 10 kΩ 上拉）
  - `PB0 / PB1 / PB2 / ~RESET`：標準 6-pin AVR ISP（`J2`）+ `R1`（10 kΩ Reset 上拉）

### 硬體檔案
- KiCad 10 專案：[attiny85_ws2812x4.kicad_pro](./attiny85_ws2812x4.kicad_pro)
- 參數化 KiCad 產生腳本：[generate_board.py](./generate_board.py)
- 板廠下單 Gerber ZIP：[output/attiny85_ws2812x4_Rev1.1_gerbers.zip](./output/attiny85_ws2812x4_Rev1.1_gerbers.zip)
- 電路圖 PDF：[output/attiny85_ws2812x4_sch.pdf](./output/attiny85_ws2812x4_sch.pdf)
- BOM / 座標檔 / 鑽孔報告：[output/bom.csv](./output/bom.csv) ｜ [output/pos.csv](./output/pos.csv) ｜ [output/drill_report.txt](./output/drill_report.txt)

---

## 2. 韌體摘要（Firmware v1.0）

- **正式版原始碼**：[firmware/ws2812_itten_controller/ws2812_itten_controller.ino](./firmware/ws2812_itten_controller/ws2812_itten_controller.ino)
- **正式版 HEX**：[firmware/release/ws2812_itten_controller.ino.hex](./firmware/release/ws2812_itten_controller.ino.hex)
- **USBtinyISP 一鍵燒錄腳本**：[firmware/release/flash_usbtiny.bat](./firmware/release/flash_usbtiny.bat)（Windows 可直接點兩下）｜ [firmware/release/flash_usbtiny.ps1](./firmware/release/flash_usbtiny.ps1)
- **目標環境**：`ATTinyCore:avr:attinyx5:chip=85,clock=8internal`（ATtiny85 內部 8 MHz，Flash `4972 B` / 60%，SRAM `79 B` / 15%）

### 按鍵操作（`SW1` / `PB3`）
- **單擊（開燈時）**：依序循環 **15 種模式**：
  - `Mode 0`（初始預設）：4 顆同步彩虹漸變
  - `Mode 1`：白光平滑呼吸燈（Gamma 校正）
  - `Mode 2`：伊登 12 色隨機跳色（間隔 `0.3 秒`，不連抽同色）
  - `Mode 3–14`：伊登 12 色手動定色（紅 → 紅橙 → 橙 → 黃橙 → 黃 → 黃綠 → 綠 → 藍綠 → 藍 → 藍紫 → 紫 → 紅紫）
- **雙擊（開燈時，300 ms 內連按兩下）**：關燈；關燈時**單擊一下**立即喚醒恢復原模式與亮度。
- **長按（開燈時，按住 ≥ 600 ms）**：三段亮度循環 **低（35）→ 中（100）→ 高（220）**。
- **EEPROM 斷電記憶**：最後模式與亮度於停止操作 2 秒後自動以 `EEPROM.update()` 寫入，重新上電自動還原。

### 新晶片一鍵燒錄（USBtinyISP）
Windows 可直接在檔案總管點兩下 `firmware\release\flash_usbtiny.bat`，或在終端機執行：
```powershell
cd firmware\release
.\flash_usbtiny.bat
```
*(若使用 PowerShell 腳本且系統預設停用 `.ps1` 執行，可改執行 `powershell -ExecutionPolicy Bypass -File .\flash_usbtiny.ps1`)*

---

## 授權條款（License）

本專案採用 **GNU General Public License v3.0（GPL-3.0）** 授權，詳見 [LICENSE](./LICENSE)。
