/*
 * ATtiny85 x 4 WS2812B 基礎功能測試程式 — PB3 短按切換 紅 / 藍 / 綠
 *
 * 對應電路圖腳位（ATtiny85 DIP-8，內部 8 MHz 時脈）：
 *   - PB4（Arduino 腳位 4 / DIP-8 第 3 腳）：經 330Ω 電阻接至 4 顆 WS2812B DIN
 *   - PB3（Arduino 腳位 3 / DIP-8 第 2 腳）：MODE 按鍵接地（低電位觸發，板載 10kΩ 上拉 + 內建上拉）
 *
 * 操作方式：
 *   - 上電預設亮「紅色」（中等亮度 100 / 255，約 40% 佔空比，目視舒適不刺眼）
 *   - 每短按一下 PB3 按鍵，4 顆燈珠依序切換：紅 -> 藍 -> 綠 -> 紅 ...
 */

#include <Adafruit_NeoPixel.h>

constexpr uint8_t WS2812_PIN = 4;        // PB4 (DIP-8 第 3 腳)
constexpr uint8_t BTN_PIN = 3;           // PB3 (DIP-8 第 2 腳)
constexpr uint8_t NUM_LEDS = 4;
constexpr uint8_t BRIGHTNESS = 100;      // 中等亮度（0~255）
constexpr uint16_t DEBOUNCE_MS = 35;     // 按鍵去彈跳時間

Adafruit_NeoPixel strip(NUM_LEDS, WS2812_PIN, NEO_GRB + NEO_KHZ800);

// 紅 -> 藍 -> 綠
constexpr uint8_t COLOR_COUNT = 3;
constexpr uint8_t COLORS[COLOR_COUNT][3] = {
  {255,   0,   0},  // 0: 紅
  {  0,   0, 255},  // 1: 藍
  {  0, 255,   0},  // 2: 綠
};

uint8_t currentMode = 0;

// 去彈跳狀態機變數
bool lastRawState = HIGH;
bool stableState = HIGH;
uint32_t lastChangeMs = 0;

void applyColor(uint8_t mode) {
  uint32_t c = strip.Color(COLORS[mode][0], COLORS[mode][1], COLORS[mode][2]);
  for (uint8_t i = 0; i < NUM_LEDS; i++) {
    strip.setPixelColor(i, c);
  }
  strip.show();
}

void setup() {
  pinMode(BTN_PIN, INPUT_PULLUP);

  strip.begin();
  strip.setBrightness(BRIGHTNESS);
  applyColor(currentMode);
}

void loop() {
  bool rawState = digitalRead(BTN_PIN);
  uint32_t now = millis();

  if (rawState != lastRawState) {
    lastChangeMs = now;
    lastRawState = rawState;
  }

  if ((now - lastChangeMs) >= DEBOUNCE_MS && rawState != stableState) {
    stableState = rawState;
    // 按鍵按下（HIGH -> LOW）時立即切換顏色，長按不連發
    if (stableState == LOW) {
      currentMode = (currentMode + 1) % COLOR_COUNT;
      applyColor(currentMode);
    }
  }
}
