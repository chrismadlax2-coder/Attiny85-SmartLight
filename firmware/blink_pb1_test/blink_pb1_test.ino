/*
 * ATtiny85 麵包板硬體快速驗證程式 — PB1 (P1 / DIP-8 第 6 腳) LED 快速閃爍
 *
 * 接線確認：
 *   - LED 正極（長腳） -> 串聯 220~330Ω 限流電阻 -> ATtiny85 PB1（DIP-8 第 6 腳 / ISP MISO）
 *   - LED 負極（短腳） -> GND
 *   - 注意：P1 是邏輯腳位 PB1（實體第 6 腳），請勿誤接到實體第 1 腳（~RESET）！
 *
 * 燒錄方式（USBtinyISP）：
 *   - Arduino IDE（ATTinyCore）：
 *       Board      : ATtiny25/45/85 (No bootloader)
 *       Chip       : ATtiny85
 *       Clock      : 8 MHz (internal)   <-- 首次使用新晶片記得先按一次「燒錄開機載入程式 (Burn Bootloader)」設定 Fuse！
 *       Programmer : USBtinyISP (ATTinyCore)
 *       上傳       : 草稿碼 -> 使用燒錄器上傳 (Upload Using Programmer)
 *
 * 閃爍頻率判讀（診斷時脈 Fuse）：
 *   - 約每秒閃 5 下（亮 100 ms / 滅 100 ms）：代表晶片時脈已正確設為 8 MHz！
 *   - 若變慢 8 倍（約 1.6 秒才閃 1 下）：代表晶片還是出廠預設 1 MHz，需執行 Burn Bootloader 寫入 8 MHz Fuse。
 */

constexpr uint8_t LED_PIN = 1;           // PB1 (P1)，對應 DIP-8 實體第 6 腳
constexpr uint16_t BLINK_INTERVAL_MS = 100;  // 100 ms 亮 / 100 ms 滅（5 Hz 快速閃爍）

void setup() {
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
}

void loop() {
  digitalWrite(LED_PIN, HIGH);
  delay(BLINK_INTERVAL_MS);
  digitalWrite(LED_PIN, LOW);
  delay(BLINK_INTERVAL_MS);
}
