<#
.SYNOPSIS
  一鍵燒錄 ATtiny85 正式版韌體（v1.0）— 透過 USBtinyISP 設定 8 MHz Fuse 並寫入 release HEX
.EXAMPLE
  .\flash_usbtiny.ps1
  .\flash_usbtiny.ps1 -SkipFuses
#>
param(
    [switch]$SkipFuses
)

$ErrorActionPreference = "Stop"
$fqbn = "ATTinyCore:avr:attinyx5:chip=85,clock=8internal"
$hexPath = Join-Path $PSScriptRoot "ws2812_itten_controller.ino.hex"

if (-not (Test-Path $hexPath)) {
    throw "找不到正式版 HEX 檔案：$hexPath"
}

if (-not $SkipFuses) {
    Write-Host "=== Step 1/2: 寫入 ATtiny85 內部 8 MHz Fuse（保留 RESET 與 EEPROM）===" -ForegroundColor Cyan
    arduino-cli burn-bootloader -b $fqbn -P usbtinyisp
}

Write-Host "`n=== Step 2/2: 燒錄正式版 HEX ($hexPath) ===" -ForegroundColor Cyan
arduino-cli upload -b $fqbn -P usbtinyisp --input-file $hexPath

Write-Host "`n燒錄完成！可拔除 USBtinyISP 並上電測試。" -ForegroundColor Green
