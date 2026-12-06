@echo off
setlocal
set "FQBN=ATTinyCore:avr:attinyx5:chip=85,clock=8internal"
set "HEX=%~dp0ws2812_itten_controller.ino.hex"

if not exist "%HEX%" (
    echo [ERROR] HEX file not found: %HEX%
    pause
    exit /b 1
)

echo ============================================================
echo  ATtiny85 x 4 WS2812B - Official Firmware v1.0 Flasher
echo  Programmer: USBtinyISP
echo ============================================================

echo.
echo [Step 1/2] Burning ATtiny85 8 MHz internal fuses...
arduino-cli burn-bootloader -b %FQBN% -P usbtinyisp
if errorlevel 1 (
    echo [ERROR] Fuse burn failed. Check USBtinyISP and wiring.
    pause
    exit /b 1
)

echo.
echo [Step 2/2] Flashing release HEX...
arduino-cli upload -b %FQBN% -P usbtinyisp --input-file "%HEX%"
if errorlevel 1 (
    echo [ERROR] Flash upload failed.
    pause
    exit /b 1
)

echo.
echo [OK] Flash complete! You can unplug USBtinyISP and power on.
pause
