/*
 * ATtiny85 x 4 WS2812B 控制器 — 伊登 12 色環 + 同步彩虹 + 白光呼吸 + 三段亮度 + 雙擊關燈 + EEPROM 記憶
 *
 * 硬體對應（ATtiny85 DIP-8，內部 8 MHz 時脈）：
 *   - PB4（Arduino 腳位 4 / DIP-8 第 3 腳）：經 330Ω 電阻接至 4 顆 WS2812B DIN
 *   - PB3（Arduino 腳位 3 / DIP-8 第 2 腳）：MODE 按鍵接地（低電位觸發，板載 10kΩ 上拉 + 內建上拉）
 *
 * 操作方式：
 *   - 開燈狀態：
 *       短按（單擊）      : 依序切換 15 種模式
 *                           0    : 彩虹燈模式（4 顆燈珠同步平滑變色，預設初始模式）
 *                           1    : 白光呼吸燈模式（Gamma 校正平順呼吸，依目前亮度段位縮放）
 *                           2    : 伊登 12 色隨機跳色模式（間隔 0.3 秒亂數跳色，不連抽同色）
 *                           3~14 : 伊登 12 色手動定色（紅 -> 紅橙 -> 橙 -> 黃橙 -> 黃 -> 黃綠 -> 綠 -> 藍綠 -> 藍 -> 藍紫 -> 紫 -> 紅紫）
 *       雙擊（300 ms 內） : 關閉所有燈珠（進入待機熄燈狀態）
 *       長按（>= 600 ms） : 三段亮度循環切換（低 35 -> 中 100 -> 高 220 -> 低）
 *   - 關燈狀態：
 *       短按一下          : 立即開燈，恢復先前模式與亮度
 *
 * 斷電記憶（EEPROM）：
 *   - 模式或亮度變更後，若 2 秒內無繼續操作，自動以 EEPROM.update() 寫入，保護 EEPROM 壽命。
 *   - 下次重新上電時自動以最後記憶的模式與亮度亮燈。
 */

#include <Adafruit_NeoPixel.h>
#include <EEPROM.h>
#include <avr/pgmspace.h>

constexpr uint8_t WS2812_PIN = 4;            // PB4 (DIP-8 第 3 腳)
constexpr uint8_t BTN_PIN = 3;               // PB3 (DIP-8 第 2 腳)
constexpr uint8_t NUM_LEDS = 4;

constexpr uint16_t DEBOUNCE_MS = 35;         // 按鍵去彈跳時間
constexpr uint16_t DOUBLE_CLICK_MS = 300;    // 雙擊判定視窗
constexpr uint16_t LONG_PRESS_MS = 600;      // 長按判定時間
constexpr uint16_t FRAME_INTERVAL_MS = 20;   // 動畫更新週期（50 FPS）
constexpr uint16_t EEPROM_SAVE_DELAY_MS = 2000;  // 停止操作 2 秒後再寫入 EEPROM

// EEPROM 配置位址與驗證魔術字（順序變更時升級版本字以重置為新預設模式 0）
constexpr uint8_t EEPROM_MAGIC = 0xA7;
constexpr int ADDR_MAGIC = 0;
constexpr int ADDR_MODE = 1;
constexpr int ADDR_BRIGHTNESS = 2;

// 三段亮度：低 / 中 / 高
constexpr uint8_t BRIGHTNESS_LEVELS[3] = {35, 100, 220};
uint8_t brightnessIdx = 1;                   // 預設「中」（100）

// 模式索引順序：0 = 彩虹燈 -> 1 = 白光呼吸燈 -> 2 = 伊登12色自動切換 -> 3~14 = 伊登12色定色
constexpr uint8_t MODE_RAINBOW = 0;
constexpr uint8_t MODE_BREATHE_WHITE = 1;
constexpr uint8_t MODE_ITTEN_AUTO = 2;
constexpr uint8_t MODE_ITTEN_START = 3;
constexpr uint8_t ITTEN_COUNT = 12;
constexpr uint8_t TOTAL_MODES = MODE_ITTEN_START + ITTEN_COUNT;

// 伊登 12 色隨機跳色間隔（0.3 秒直接亂數跳色）
constexpr uint16_t ITTEN_AUTO_INTERVAL_MS = 300;

const uint8_t ITTEN_COLORS[ITTEN_COUNT][3] PROGMEM = {
  {255,   0,   0},  //  0: 紅 (Red)
  {255,  28,   0},  //  1: 紅橙 (Red-Orange)
  {255,  72,   0},  //  2: 橙 (Orange)
  {255, 135,   0},  //  3: 黃橙 (Yellow-Orange)
  {255, 215,   0},  //  4: 黃 (Yellow)
  {135, 255,   0},  //  5: 黃綠 (Yellow-Green)
  {  0, 255,   0},  //  6: 綠 (Green)
  {  0, 195, 135},  //  7: 藍綠 (Blue-Green)
  {  0,   0, 255},  //  8: 藍 (Blue)
  { 60,   0, 255},  //  9: 藍紫 (Blue-Violet)
  {140,   0, 225},  // 10: 紫 (Violet)
  {215,   0,  90},  // 11: 紅紫 (Red-Violet)
};

// 64 階 Gamma 校正平滑呼吸曲線（共 128 步 ≈ 2.56 秒/週期）
const uint8_t BREATHE_LUT[64] PROGMEM = {
    6,   6,   7,   7,   8,   9,  10,  11,
   13,  15,  17,  19,  22,  25,  28,  32,
   36,  40,  45,  50,  55,  61,  67,  73,
   80,  87,  94, 102, 110, 118, 126, 134,
  142, 151, 159, 168, 176, 184, 192, 199,
  206, 213, 219, 225, 230, 235, 239, 243,
  246, 249, 251, 252, 253, 254, 255, 255,
  255, 255, 255, 255, 255, 255, 255, 255
};

Adafruit_NeoPixel strip(NUM_LEDS, WS2812_PIN, NEO_GRB + NEO_KHZ800);

bool isPowerOn = true;
uint8_t currentMode = 0;
uint16_t rainbowHue = 0;
uint8_t breatheStep = 0;
uint8_t ittenAutoIdx = 0;
uint16_t rngState = 0xACE1;
uint32_t lastFrameMs = 0;

uint8_t nextRandomIttenColor(uint8_t prevIdx) {
  // 輕量 16-bit Galois LFSR 偽亂數，並確保不與上一色重複（偏移 1..11）
  uint16_t lsb = rngState & 1U;
  rngState >>= 1;
  if (lsb) {
    rngState ^= 0xB400U;
  }
  uint8_t step = 1 + (uint8_t)(rngState % (ITTEN_COUNT - 1));
  return (prevIdx + step) % ITTEN_COUNT;
}

// 延遲寫入 EEPROM 狀態
bool eepromDirty = false;
uint32_t lastConfigChangeMs = 0;

// 按鍵去彈跳與單擊／雙擊／長按狀態機
bool lastRawBtn = HIGH;
bool stableBtn = HIGH;
uint32_t lastBounceMs = 0;
uint32_t pressStartMs = 0;
bool longPressHandled = false;
bool suppressRelease = false;       // 雙擊第二次按下後忽略釋放與長按
bool pendingSingleClick = false;
uint32_t firstReleaseMs = 0;

void loadSettingsFromEEPROM() {
  if (EEPROM.read(ADDR_MAGIC) == EEPROM_MAGIC) {
    uint8_t savedMode = EEPROM.read(ADDR_MODE);
    uint8_t savedBright = EEPROM.read(ADDR_BRIGHTNESS);
    if (savedMode < TOTAL_MODES) {
      currentMode = savedMode;
    }
    if (savedBright < 3) {
      brightnessIdx = savedBright;
    }
  } else {
    // 初次使用：寫入預設值
    EEPROM.update(ADDR_MAGIC, EEPROM_MAGIC);
    EEPROM.update(ADDR_MODE, currentMode);
    EEPROM.update(ADDR_BRIGHTNESS, brightnessIdx);
  }
}

void markSettingsDirty(uint32_t now) {
  eepromDirty = true;
  lastConfigChangeMs = now;
}

void flushSettingsToEEPROM(uint32_t now) {
  if (eepromDirty && (now - lastConfigChangeMs) >= EEPROM_SAVE_DELAY_MS) {
    EEPROM.update(ADDR_MAGIC, EEPROM_MAGIC);
    EEPROM.update(ADDR_MODE, currentMode);
    EEPROM.update(ADDR_BRIGHTNESS, brightnessIdx);
    eepromDirty = false;
  }
}

void setAllPixels(uint32_t color) {
  for (uint8_t i = 0; i < NUM_LEDS; i++) {
    strip.setPixelColor(i, color);
  }
  strip.show();
}

void showStaticIttenColor(uint8_t idx) {
  uint8_t r = pgm_read_byte(&ITTEN_COLORS[idx][0]);
  uint8_t g = pgm_read_byte(&ITTEN_COLORS[idx][1]);
  uint8_t b = pgm_read_byte(&ITTEN_COLORS[idx][2]);
  setAllPixels(strip.Color(r, g, b));
}

void renderRainbowFrame() {
  // 4 顆燈珠同步變色（相同色相平滑漸變）
  uint32_t c = strip.gamma32(strip.ColorHSV(rainbowHue, 255, 255));
  setAllPixels(c);
  rainbowHue += 256;  // 約 5.1 秒完整繞 360° 彩虹一圈
}

void renderBreatheWhiteFrame() {
  uint8_t lutIdx = (breatheStep < 64) ? breatheStep : (127 - breatheStep);
  uint8_t level = pgm_read_byte(&BREATHE_LUT[lutIdx]);
  uint8_t r = level;
  uint8_t g = (uint16_t)level * 240 / 255;
  uint8_t b = (uint16_t)level * 225 / 255;
  setAllPixels(strip.Color(r, g, b));
  breatheStep = (breatheStep + 1) & 127;
}

void turnOffLeds() {
  isPowerOn = false;
  strip.clear();
  strip.show();
}

void refreshCurrentModeImmediate() {
  if (!isPowerOn) {
    turnOffLeds();
    return;
  }
  strip.setBrightness(BRIGHTNESS_LEVELS[brightnessIdx]);
  if (currentMode == MODE_RAINBOW) {
    renderRainbowFrame();
  } else if (currentMode == MODE_BREATHE_WHITE) {
    renderBreatheWhiteFrame();
  } else if (currentMode == MODE_ITTEN_AUTO) {
    showStaticIttenColor(ittenAutoIdx);
  } else {
    showStaticIttenColor(currentMode - MODE_ITTEN_START);
  }
}

void handleButton(uint32_t now) {
  bool raw = digitalRead(BTN_PIN);

  if (raw != lastRawBtn) {
    lastBounceMs = now;
    lastRawBtn = raw;
  }

  if ((now - lastBounceMs) >= DEBOUNCE_MS && raw != stableBtn) {
    stableBtn = raw;

    if (stableBtn == LOW) {
      // 按下事件
      pressStartMs = now;
      longPressHandled = false;

      if (isPowerOn && pendingSingleClick && (now - firstReleaseMs) <= DOUBLE_CLICK_MS) {
        // 偵測到雙擊 -> 立即關燈
        pendingSingleClick = false;
        suppressRelease = true;
        turnOffLeds();
      } else {
        suppressRelease = false;
      }
    } else {
      // 放開事件
      if (suppressRelease) {
        suppressRelease = false;
      } else if (!longPressHandled) {
        if (!isPowerOn) {
          // 關燈狀態下短按 -> 立即喚醒並恢復最後模式與亮度
          isPowerOn = true;
          if (currentMode == MODE_BREATHE_WHITE) {
            breatheStep = 24;
          }
          refreshCurrentModeImmediate();
          lastFrameMs = now;
        } else {
          // 開燈狀態下第一次短按放開 -> 等待雙擊視窗結束再執行單擊切模式
          pendingSingleClick = true;
          firstReleaseMs = now;
        }
      }
    }
  }

  // 雙擊視窗逾時 -> 確認為單擊：切換下一個模式
  if (pendingSingleClick && stableBtn == HIGH && (now - firstReleaseMs) > DOUBLE_CLICK_MS) {
    pendingSingleClick = false;
    currentMode = (currentMode + 1) % TOTAL_MODES;
    if (currentMode == MODE_BREATHE_WHITE) {
      breatheStep = 24;
    } else if (currentMode == MODE_ITTEN_AUTO) {
      rngState ^= (uint16_t)micros() ^ (uint16_t)now;
      if (rngState == 0) rngState = 0xACE1;
      ittenAutoIdx = nextRandomIttenColor(ittenAutoIdx);
    }
    refreshCurrentModeImmediate();
    markSettingsDirty(now);
    lastFrameMs = now;
  }

  // 開燈狀態下按住 >= LONG_PRESS_MS -> 立即觸發長按切換亮度（低 / 中 / 高）
  if (isPowerOn && stableBtn == LOW && !suppressRelease && !longPressHandled &&
      (now - pressStartMs) >= LONG_PRESS_MS) {
    longPressHandled = true;
    pendingSingleClick = false;
    brightnessIdx = (brightnessIdx + 1) % 3;
    if (currentMode == MODE_BREATHE_WHITE) {
      breatheStep = 55;  // 切換亮度時跳到較亮處方便目視確認
    }
    refreshCurrentModeImmediate();
    markSettingsDirty(now);
    lastFrameMs = now;
  }
}

void setup() {
  pinMode(BTN_PIN, INPUT_PULLUP);

  // 混入未接腳雜訊與計時器作為初始亂數種子
  rngState ^= (uint16_t)analogRead(A1) ^ (uint16_t)micros();
  if (rngState == 0) rngState = 0xACE1;

  loadSettingsFromEEPROM();

  strip.begin();
  if (currentMode == MODE_BREATHE_WHITE) {
    breatheStep = 24;
  }
  refreshCurrentModeImmediate();
}

void loop() {
  uint32_t now = millis();
  handleButton(now);
  flushSettingsToEEPROM(now);

  if (isPowerOn) {
    if (currentMode == MODE_RAINBOW && (now - lastFrameMs) >= FRAME_INTERVAL_MS) {
      lastFrameMs = now;
      renderRainbowFrame();
    } else if (currentMode == MODE_BREATHE_WHITE && (now - lastFrameMs) >= FRAME_INTERVAL_MS) {
      lastFrameMs = now;
      renderBreatheWhiteFrame();
    } else if (currentMode == MODE_ITTEN_AUTO && (now - lastFrameMs) >= ITTEN_AUTO_INTERVAL_MS) {
      lastFrameMs = now;
      ittenAutoIdx = nextRandomIttenColor(ittenAutoIdx);
      showStaticIttenColor(ittenAutoIdx);
    }
  }
}
