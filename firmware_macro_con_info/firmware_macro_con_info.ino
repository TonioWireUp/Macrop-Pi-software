#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <KeyboardBLE.h>
#include <MouseBLE.h>
#include <PicoBluetoothBLEHID.h>
#include <WiFi.h>
#include <WebServer.h>
#include <Updater.h>
#include <LittleFS.h>
#include <ArduinoJson.h>
#include <vector>
#include <algorithm>
#include <cmath>

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET    -1
#define SCREEN_ADDRESS 0x3C

// OLED Pins (I2C0 default on Pico W)
#define OLED_SDA 4
#define OLED_SCL 5

// Rotary Encoder Pins
#define ENC_DT   6
#define ENC_CLK  7
#define ENC_SW   8

// Internal Pico W VSYS Monitor Pin (3:1 voltage divider, gated by GP25)
#define VSYS_ADC_PIN 29
#define SCHOTTKY_DROP_V 0.30f

// Continuous Logistic Li-Ion (IMR14500) SoC Model Parameters
#define BAT_V_MIN  3.15f
#define BAT_V_MAX  4.18f
#define BAT_V_MID  3.76f
#define BAT_SIG_K  11.5f

// Wi-Fi Access Point Credentials for Config Sync & Firmware OTA (K1 in SYS INFO)
const char* OTA_AP_SSID = "PicoW-Macropad-OTA";
const char* OTA_AP_PASS = "12345678";

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);
WebServer otaServer(80);

// 2x5 Matrix Pins
const int numRows = 2;
const int numCols = 5;
const int rowPins[numRows] = {9, 10};
const int colPins[numCols] = {11, 12, 13, 14, 15};

bool keyState[numRows][numCols] = {false};
bool prevKeyState[numRows][numCols] = {false};

struct ModeConfig {
  String name;
  String knobAction; // "VOL", "ZOOM"
  String labels[numRows][numCols];
  String actions[numRows][numCols];
};

std::vector<ModeConfig> modes;
int currentMode = 0;          // 0 .. modes.size()-1 are user modes; modes.size() is SYS INFO
bool knobControlsAction = false;
bool fsReady = false;

// On-Demand Wi-Fi AP Toggle inside SYS INFO (K1)
bool wifiOtaEnabled = false;
bool otaInProgress = false;
int otaProgressPct = 0;

// Soft Sleep state (Hold K1 + K5 for 1.5s to turn OLED off/on)
bool isSleeping = false;
unsigned long comboHoldStart = 0;
bool comboHandled = false;
const unsigned long SLEEP_HOLD_MS = 1500;

// Bluetooth Pairing & Host Name state
bool wasBleConnected = false;
bool manualBypassPairing = false;
String pairedHostName = "PC";
unsigned long pairedBannerUntil = 0;

// Smoothed & Slew-Rate Clamped Battery Gauge state
float filteredVsys = 3.70f;
int batteryPercent = 100;
bool isUsbPowered = false;
unsigned long lastBatSampleMs = 0;
const unsigned long BAT_SAMPLE_INTERVAL_MS = 2000;

// Non-blocking APP launcher state machine
struct PendingAppLaunch {
  int stage = 0; // 0=idle, 1=release Win+R, 2=type command & Enter
  unsigned long nextStepMs = 0;
  String cmd = "";
} appLauncher;

// System Info scroll state
int sysScrollIndex = 0;
const int SYS_TOTAL_LINES = 12;
const int SYS_VISIBLE_LINES = 4;

// Quadrature state-machine variables
volatile int encoderDelta = 0;
volatile uint8_t prevNextCode = 0;
volatile uint16_t store = 0;

const int8_t rotEncTable[16] = {
  0, 1, 1, 0,
  1, 0, 0, 1,
  1, 0, 0, 1,
  0, 1, 1, 0
};

void readEncoderISR() {
  prevNextCode <<= 2;
  if (digitalRead(ENC_DT))  prevNextCode |= 0x02;
  if (digitalRead(ENC_CLK)) prevNextCode |= 0x01;
  prevNextCode &= 0x0F;

  if (rotEncTable[prevNextCode]) {
    store <<= 4;
    store |= prevNextCode;

    if ((store & 0xFF) == 0x2B) {
      encoderDelta--;
    } else if ((store & 0xFF) == 0x17) {
      encoderDelta++;
    }
  }
}

bool lastStableBtnState = HIGH;
bool lastRawBtnState = HIGH;
unsigned long lastBtnDebounceTime = 0;
const unsigned long btnDebounceDelay = 30;

bool isSysInfoMode() {
  return (currentMode == (int)modes.size());
}

void renderOtaProgressScreen() {
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);

  display.setCursor(16, 0);
  display.print("WIFI OTA FLASHING");

  display.drawRect(14, 30, 100, 12, SSD1306_WHITE);
  int fillW = (otaProgressPct * 96) / 100;
  if (fillW > 96) fillW = 96;
  display.fillRect(16, 32, fillW, 8, SSD1306_WHITE);

  char buf[16];
  snprintf(buf, sizeof(buf), "%d%%", otaProgressPct);
  display.setCursor(54, 48);
  display.print(buf);
  display.display();
}

String buildModesJsonString() {
  JsonDocument doc;
  JsonArray arr = doc["modes"].to<JsonArray>();
  for (size_t m = 0; m < modes.size(); m++) {
    JsonObject obj = arr.add<JsonObject>();
    obj["name"] = modes[m].name;
    obj["knob"] = modes[m].knobAction;
    JsonArray lbls = obj["labels"].to<JsonArray>();
    JsonArray acts = obj["actions"].to<JsonArray>();
    for (int r = 0; r < numRows; r++) {
      for (int c = 0; c < numCols; c++) {
        lbls.add(modes[m].labels[r][c]);
        acts.add(modes[m].actions[r][c]);
      }
    }
  }
  String out;
  serializeJson(doc, out);
  return out;
}

bool saveModesToFlash();
bool applyJsonConfig(const String& jsonStr);

void setupOtaApiRoutes() {
  // Lettura configurazione JSON per Pico Macropad Studio
  otaServer.on("/cfg", HTTP_GET, []() {
    otaServer.send(200, "application/json", buildModesJsonString());
  });

  // Scrittura configurazione JSON per Pico Macropad Studio
  otaServer.on("/cfg", HTTP_POST, []() {
    if (!otaServer.hasArg("plain")) {
      otaServer.send(400, "text/plain", "ERR_EMPTY");
      return;
    }
    String payload = otaServer.arg("plain");
    if (!applyJsonConfig(payload)) {
      otaServer.send(400, "text/plain", "ERR_JSON");
    } else if (!saveModesToFlash()) {
      otaServer.send(500, "text/plain", "ERR_FS_CHECK_TOOLS_FLASH_SIZE");
    } else {
      otaServer.send(200, "text/plain", "OK");
    }
  });

  // Flash firmware binario (.bin) inviato da Pico Macropad Studio
  otaServer.on("/update", HTTP_POST,
    []() {
      bool ok = !Update.hasError();
      String errMsg = ok ? "OK" : ("ERR_" + String(Update.getError()));
      otaServer.send(ok ? 200 : 500, "text/plain", errMsg);
      if (ok) {
        delay(500);
        rp2040.reboot();
      } else {
        otaInProgress = false;
      }
    },
    []() {
      HTTPUpload& upload = otaServer.upload();
      if (upload.status == UPLOAD_FILE_START) {
        otaInProgress = true;
        otaProgressPct = 0;
        renderOtaProgressScreen();
        if (!Update.begin(700000)) {
          Update.printError(Serial);
        }
      } else if (upload.status == UPLOAD_FILE_WRITE) {
        if (Update.write(upload.buf, upload.currentSize) != upload.currentSize) {
          Update.printError(Serial);
        }
        static unsigned long lastBarDraw = 0;
        if (millis() - lastBarDraw > 250) {
          lastBarDraw = millis();
          otaProgressPct = min(95, otaProgressPct + 5);
          renderOtaProgressScreen();
        }
      } else if (upload.status == UPLOAD_FILE_END) {
        if (Update.end(true)) {
          otaProgressPct = 100;
          renderOtaProgressScreen();
        } else {
          Update.printError(Serial);
          otaInProgress = false;
        }
      }
    }
  );
}

void toggleWifiOta() {
  wifiOtaEnabled = !wifiOtaEnabled;
  if (wifiOtaEnabled) {
    PicoBluetoothBLEHID.end();
    delay(100);

    WiFi.mode(WIFI_AP);
    IPAddress apIP(192, 168, 42, 1);
    IPAddress netMsk(255, 255, 255, 0);
    WiFi.softAPConfig(apIP, apIP, netMsk);
    WiFi.softAP(OTA_AP_SSID, OTA_AP_PASS);
    delay(200);

    setupOtaApiRoutes();
    otaServer.begin();
  } else {
    otaServer.stop();
    WiFi.softAPdisconnect(true);
    WiFi.mode(WIFI_OFF);
    otaInProgress = false;
    delay(100);

    KeyboardBLE.begin("Pico W Macropad", "DIY", KeyboardLayout_it_IT);
    MouseBLE.begin("Pico W Macropad");
  }
}

int computeLiIonPercentage(float vBat) {
  if (vBat <= BAT_V_MIN) return 0;
  if (vBat >= BAT_V_MAX) return 100;

  float sigMin = 1.0f / (1.0f + expf(-BAT_SIG_K * (BAT_V_MIN - BAT_V_MID)));
  float sigMax = 1.0f / (1.0f + expf(-BAT_SIG_K * (BAT_V_MAX - BAT_V_MID)));
  float sigVal = 1.0f / (1.0f + expf(-BAT_SIG_K * (vBat      - BAT_V_MID)));

  float normalized = (sigVal - sigMin) / (sigMax - sigMin);
  int pct = (int)roundf(normalized * 100.0f);
  if (pct < 0) pct = 0;
  if (pct > 100) pct = 100;
  return pct;
}

void updateBatteryReading(bool immediate = false) {
  if (!immediate && (millis() - lastBatSampleMs < BAT_SAMPLE_INTERVAL_MS)) {
    return;
  }
  lastBatSampleMs = millis();

  pinMode(25, OUTPUT);
  digitalWrite(25, HIGH);
  pinMode(VSYS_ADC_PIN, INPUT);
  delayMicroseconds(150);

  uint16_t samples[32];
  for (int i = 0; i < 32; i++) {
    samples[i] = analogRead(VSYS_ADC_PIN);
    delayMicroseconds(40);
  }

  digitalWrite(25, LOW);

  std::sort(samples, samples + 32);

  uint32_t trimmedSum = 0;
  for (int i = 8; i < 24; i++) {
    trimmedSum += samples[i];
  }
  float rawAvg = trimmedSum / 16.0f;
  float measuredVsys = (rawAvg * 3.3f / 4095.0f) * 3.0f;

  if (measuredVsys < 1.50f) return;

  bool usbNow = (measuredVsys > 4.45f);

  if (immediate || usbNow != isUsbPowered) {
    filteredVsys = measuredVsys;
  } else {
    float emaTarget = (0.08f * measuredVsys) + (0.92f * filteredVsys);
    float delta = emaTarget - filteredVsys;
    const float maxStep = 0.015f;
    if (delta > maxStep)  delta = maxStep;
    if (delta < -maxStep) delta = -maxStep;
    filteredVsys += delta;
  }

  isUsbPowered = usbNow;
  if (isUsbPowered) {
    batteryPercent = 100;
  } else {
    float estBatV = filteredVsys + SCHOTTKY_DROP_V;
    batteryPercent = computeLiIonPercentage(estBatV);
  }
}

void drawTopRightBatteryStatus() {
  if (isUsbPowered) {
    display.setCursor(104, 0);
    display.print("USB");
    return;
  }

  char pctStr[5];
  snprintf(pctStr, sizeof(pctStr), "%d%%", batteryPercent);
  int textX = (batteryPercent == 100) ? 88 : (batteryPercent >= 10 ? 94 : 100);
  display.setCursor(textX, 0);
  display.print(pctStr);

  int bx = 114;
  int by = 0;
  int bw = 12;
  int bh = 7;
  display.drawRect(bx, by, bw, bh, SSD1306_WHITE);
  display.fillRect(bx + bw, by + 2, 2, 3, SSD1306_WHITE);

  int fillW = (batteryPercent * 8 + 50) / 100;
  if (fillW < 1 && batteryPercent > 0) fillW = 1;
  if (fillW > 8) fillW = 8;
  if (fillW > 0) {
    display.fillRect(bx + 2, by + 2, fillW, bh - 4, SSD1306_WHITE);
  }
}

void loadDefaultModes() {
  modes.clear();
  modes.push_back({"PLAYER", "VOL",
    {{"--","--","<<","||",">>"}, {"--","--","--","--","--"}},
    {{"NONE","NONE","MEDIA:PREV","MEDIA:PLAY","MEDIA:NEXT"}, {"NONE","NONE","NONE","NONE","NONE"}}
  });
  modes.push_back({"FUSION", "ZOOM",
    {{"s","r","c","y","e"}, {"--","--","--","--","--"}},
    {{"KEY:s","KEY:r","KEY:c","KEY:y","KEY:e"}, {"NONE","NONE","NONE","NONE","NONE"}}
  });
}

bool saveModesToFlash() {
  if (!fsReady) return false;

  JsonDocument doc;
  doc["hostName"] = pairedHostName;
  JsonArray arr = doc["modes"].to<JsonArray>();
  for (size_t m = 0; m < modes.size(); m++) {
    JsonObject obj = arr.add<JsonObject>();
    obj["name"] = modes[m].name;
    obj["knob"] = modes[m].knobAction;
    JsonArray lbls = obj["labels"].to<JsonArray>();
    JsonArray acts = obj["actions"].to<JsonArray>();
    for (int r = 0; r < numRows; r++) {
      for (int c = 0; c < numCols; c++) {
        lbls.add(modes[m].labels[r][c]);
        acts.add(modes[m].actions[r][c]);
      }
    }
  }

  File f = LittleFS.open("/config.json", "w");
  if (!f) return false;

  size_t written = serializeJson(doc, f);
  f.flush();
  f.close();
  return (written > 0);
}

bool applyJsonConfig(const String& jsonStr) {
  JsonDocument doc;
  if (deserializeJson(doc, jsonStr)) return false;

  if (doc["hostName"].is<const char*>()) {
    pairedHostName = doc["hostName"].as<String>();
  }

  JsonArray arr = doc["modes"];
  if (!arr || arr.size() == 0) return false;

  std::vector<ModeConfig> newModes;
  for (JsonObject obj : arr) {
    ModeConfig cfg;
    cfg.name = obj["name"] | "MODE";
    cfg.knobAction = obj["knob"] | "VOL";
    for (int i = 0; i < numRows * numCols; i++) {
      int r = i / numCols;
      int c = i % numCols;
      cfg.labels[r][c] = obj["labels"][i] | "--";
      cfg.actions[r][c] = obj["actions"][i] | "NONE";
    }
    newModes.push_back(cfg);
  }

  modes = newModes;
  if (currentMode > (int)modes.size()) {
    currentMode = 0;
  }
  return true;
}

void loadModesFromFlash() {
  loadDefaultModes();
  if (!fsReady) return;

  if (LittleFS.exists("/config.json")) {
    File f = LittleFS.open("/config.json", "r");
    if (f) {
      String saved = f.readString();
      f.close();
      applyJsonConfig(saved);
    }
  }
}

void handleStreamCommands(Stream& port) {
  if (!port.available()) return;

  String line = "";
  unsigned long start = millis();
  while (millis() - start < 400) {
    while (port.available()) {
      char c = port.read();
      if (c == '\n') {
        line.trim();
        if (line == "GET_CFG") {
          port.println(buildModesJsonString());
        } else if (line.startsWith("SET_CFG:")) {
          String payload = line.substring(8);
          if (!applyJsonConfig(payload)) {
            port.println("ERR_JSON");
          } else if (!saveModesToFlash()) {
            port.println("ERR_FS_CHECK_TOOLS_FLASH_SIZE");
          } else {
            port.println("OK");
          }
        } else if (line.startsWith("SET_HOST:")) {
          pairedHostName = line.substring(9);
          pairedHostName.trim();
          saveModesToFlash();
          port.println("OK");
        }
        return;
      }
      line += c;
      start = millis();
    }
  }
}

void processPendingAppLaunch() {
  if (appLauncher.stage == 0 || millis() < appLauncher.nextStepMs) return;

  if (appLauncher.stage == 1) {
    KeyboardBLE.releaseAll();
    appLauncher.stage = 2;
    appLauncher.nextStepMs = millis() + 300;
  } else if (appLauncher.stage == 2) {
    KeyboardBLE.print(appLauncher.cmd);
    delay(15);
    KeyboardBLE.write(KEY_RETURN);
    appLauncher.stage = 0;
  }
}

void executeAction(const String& act) {
  if (act == "NONE") return;

  if (act.startsWith("KEY:")) {
    String text = act.substring(4);
    text.replace("\\n", "\n");
    KeyboardBLE.print(text);
  } else if (act.startsWith("LINE:")) {
    String text = act.substring(5);
    text.replace("\\n", "\n");
    KeyboardBLE.print(text);
    delay(10);
    KeyboardBLE.write(KEY_RETURN);
  } else if (act.startsWith("SPECIAL:")) {
    String sp = act.substring(8);
    if (sp == "RETURN" || sp == "ENTER") KeyboardBLE.write(KEY_RETURN);
    else if (sp == "ESC")                KeyboardBLE.write(KEY_ESC);
    else if (sp == "TAB")                KeyboardBLE.write(KEY_TAB);
    else if (sp == "BACKSPACE")          KeyboardBLE.write(KEY_BACKSPACE);
    else if (sp == "SPACE")              KeyboardBLE.write(' ');
    else if (sp == "DELETE")             KeyboardBLE.write(KEY_DELETE);
  } else if (act.startsWith("CTRL:")) {
    char ch = act.charAt(5);
    KeyboardBLE.press(KEY_LEFT_CTRL);
    KeyboardBLE.press(ch);
    delay(10);
    KeyboardBLE.releaseAll();
  } else if (act.startsWith("APP:")) {
    appLauncher.cmd = act.substring(4);
    KeyboardBLE.press(KEY_LEFT_GUI);
    KeyboardBLE.press('r');
    appLauncher.stage = 1;
    appLauncher.nextStepMs = millis() + 60;
  } else if (act == "MEDIA:PLAY") {
    KeyboardBLE.consumerPress(KEY_PLAY_PAUSE);
    delay(10);
    KeyboardBLE.consumerRelease();
  } else if (act == "MEDIA:NEXT") {
    KeyboardBLE.consumerPress(KEY_SCAN_NEXT);
    delay(10);
    KeyboardBLE.consumerRelease();
  } else if (act == "MEDIA:PREV") {
    KeyboardBLE.consumerPress(KEY_SCAN_PREVIOUS);
    delay(10);
    KeyboardBLE.consumerRelease();
  } else if (act == "MEDIA:MUTE") {
    KeyboardBLE.consumerPress(KEY_MUTE);
    delay(10);
    KeyboardBLE.consumerRelease();
  } else if (act.startsWith("SHIFT:")) {
    String target = act.substring(6);
    KeyboardBLE.press(KEY_LEFT_SHIFT);
    if (target == "TAB") {
      KeyboardBLE.press(KEY_TAB);
    } else if (target == "DELETE") {
      KeyboardBLE.press(KEY_DELETE);
    } else if (target == "ENTER" || target == "RETURN") {
      KeyboardBLE.press(KEY_RETURN);
    } else if (target.length() > 0) {
      KeyboardBLE.press(target.charAt(0));
    }
}

void handleEncoderStep(int step) {
  if (step == 0) return;

  int totalSlots = (int)modes.size() + 1;

  if (!knobControlsAction) {
    currentMode = (currentMode + step) % totalSlots;
    if (currentMode < 0) currentMode += totalSlots;
    sysScrollIndex = 0;
    return;
  }

  if (isSysInfoMode()) {
    sysScrollIndex += step;
    int maxScroll = SYS_TOTAL_LINES - SYS_VISIBLE_LINES;
    if (sysScrollIndex < 0) sysScrollIndex = 0;
    if (sysScrollIndex > maxScroll) sysScrollIndex = maxScroll;
    return;
  }

  String kAct = modes[currentMode].knobAction;
  if (kAct == "VOL") {
    for (int i = 0; i < abs(step); i++) {
      KeyboardBLE.consumerPress(step > 0 ? KEY_VOLUME_INCREMENT : KEY_VOLUME_DECREMENT);
      delay(10);
      KeyboardBLE.consumerRelease();
    }
  } else if (kAct == "ZOOM") {
    MouseBLE.move(0, 0, step);
  }
}

void renderPairingScreen() {
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);

  display.setCursor(0, 0);
  display.print("BLUETOOTH LE");
  drawTopRightBatteryStatus();
  display.drawFastHLine(0, 11, 128, SSD1306_WHITE);

  int dots = (millis() / 400) % 4;
  display.setCursor(16, 20);
  display.print("Pairing");
  for (int i = 0; i < dots; i++) display.print(".");

  display.setCursor(16, 34);
  display.print("Pico W Macropad");

  display.setCursor(5, 50);
  display.print("[Press any key skip]");

  display.display();
}

void renderPairedBanner() {
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);

  display.drawRoundRect(4, 6, 120, 52, 4, SSD1306_WHITE);
  display.setCursor(26, 16);
  display.print("BLE CONNECTED");

  display.setCursor(14, 34);
  display.print("Host: ");
  display.print(pairedHostName.substring(0, 13));

  display.display();
}

void renderSysInfoScreen() {
  FSInfo fsInfo;
  size_t totalBytes = 0;
  size_t usedBytes = 0;
  size_t cfgBytes = 0;

  if (fsReady && LittleFS.info(fsInfo)) {
    totalBytes = fsInfo.totalBytes;
    usedBytes = fsInfo.usedBytes;
  }
  if (fsReady && LittleFS.exists("/config.json")) {
    File f = LittleFS.open("/config.json", "r");
    if (f) {
      cfgBytes = f.size();
      f.close();
    }
  }

  size_t freeBytes = (totalBytes >= usedBytes) ? (totalBytes - usedBytes) : 0;
  size_t estFreeModes = freeBytes / 180;

  uint32_t freeHeapKB = rp2040.getFreeHeap() / 1024;
  uint32_t cpuMHz = F_CPU / 1000000;
  float tempC = analogReadTemp();
  unsigned long secs = millis() / 1000;
  unsigned long mins = secs / 60;
  unsigned long hrs = mins / 60;

  char lines[SYS_TOTAL_LINES][24];
  snprintf(lines[0], 24, "WiFi AP [K1]: %s", wifiOtaEnabled ? "ON" : "OFF");
  if (wifiOtaEnabled) {
    snprintf(lines[1], 24, "IP: 192.168.42.1");
  } else {
    snprintf(lines[1], 24, "AP: PicoW-Macropad");
  }
  if (isUsbPowered) {
    snprintf(lines[2], 24, "Pwr: USB (%.2fV)", filteredVsys);
  } else {
    snprintf(lines[2], 24, "Bat: %d%% (%.2fV)", batteryPercent, filteredVsys + SCHOTTKY_DROP_V);
  }
  snprintf(lines[3], 24, "Host: %.15s", pairedHostName.c_str());
  snprintf(lines[4], 24, "FS Used: %u/%u KB", (unsigned)(usedBytes / 1024), (unsigned)(totalBytes / 1024));
  snprintf(lines[5], 24, "FS Free: %u KB", (unsigned)(freeBytes / 1024));
  snprintf(lines[6], 24, "Cfg File: %u B", (unsigned)cfgBytes);
  snprintf(lines[7], 24, "Modes: %d (~%u free)", (int)modes.size(), (unsigned)estFreeModes);
  snprintf(lines[8], 24, "MCU: RP2040W @%luMHz", (unsigned long)cpuMHz);
  snprintf(lines[9], 24, "Free RAM: %lu KB", (unsigned long)freeHeapKB);
  snprintf(lines[10], 24, "Core Temp: %.1f C", tempC);
  snprintf(lines[11], 24, "Uptime: %02lu:%02lu:%02lu", hrs, mins % 60, secs % 60);

  for (int i = 0; i < SYS_VISIBLE_LINES; i++) {
    int idx = sysScrollIndex + i;
    if (idx < SYS_TOTAL_LINES) {
      display.setCursor(2, 16 + i * 12);
      display.print(lines[idx]);
    }
  }

  int barTrackY = 16;
  int barTrackH = 46;
  display.drawRect(124, barTrackY, 3, barTrackH, SSD1306_WHITE);
  int thumbH = (barTrackH * SYS_VISIBLE_LINES) / SYS_TOTAL_LINES;
  int maxScroll = SYS_TOTAL_LINES - SYS_VISIBLE_LINES;
  int thumbY = barTrackY + ((barTrackH - thumbH) * sysScrollIndex) / maxScroll;
  display.fillRect(124, thumbY, 3, thumbH, SSD1306_WHITE);
}

void renderMainDisplay() {
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);

  display.setCursor(0, 0);
  if (isSysInfoMode()) {
    display.print("SYS INFO");
  } else {
    display.print(currentMode);
    display.print(":");
    display.print(modes[currentMode].name.substring(0, 5));
  }

  display.setCursor(49, 0);
  if (!knobControlsAction) {
    display.print("[MODE]");
  } else if (isSysInfoMode()) {
    display.print("[SCRL]");
  } else {
    display.print("[");
    display.print(modes[currentMode].knobAction);
    display.print("]");
  }

  drawTopRightBatteryStatus();
  display.drawFastHLine(0, 11, 128, SSD1306_WHITE);

  if (isSysInfoMode()) {
    renderSysInfoScreen();
  } else {
    int boxW = 22, boxH = 18, gap = 3, startX = 3, startY = 18;
    for (int r = 0; r < numRows; r++) {
      for (int c = 0; c < numCols; c++) {
        int x = startX + c * (boxW + gap);
        int y = startY + r * (boxH + gap);
        if (keyState[r][c]) {
          display.fillRoundRect(x, y, boxW, boxH, 3, SSD1306_WHITE);
          display.setTextColor(SSD1306_BLACK);
        } else {
          display.drawRoundRect(x, y, boxW, boxH, 3, SSD1306_WHITE);
          display.setTextColor(SSD1306_WHITE);
        }

        String lbl = modes[currentMode].labels[r][c].substring(0, 3);
        int16_t x1, y1;
        uint16_t tw, th;
        display.getTextBounds(lbl, 0, 0, &x1, &y1, &tw, &th);
        int cursorX = x + (boxW - (int)tw + 1) / 2;
        int cursorY = y + (boxH - (int)th) / 2;
        display.setCursor(cursorX, cursorY);
        display.print(lbl);
      }
    }
  }

  display.display();
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(500);

  analogReadResolution(12);

  fsReady = LittleFS.begin();
  if (!fsReady) {
    LittleFS.format();
    fsReady = LittleFS.begin();
  }

  loadModesFromFlash();

  pinMode(ENC_DT, INPUT_PULLUP);
  pinMode(ENC_CLK, INPUT_PULLUP);
  pinMode(ENC_SW, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(ENC_CLK), readEncoderISR, CHANGE);
  attachInterrupt(digitalPinToInterrupt(ENC_DT), readEncoderISR, CHANGE);

  for (int r = 0; r < numRows; r++) {
    pinMode(rowPins[r], OUTPUT);
    digitalWrite(rowPins[r], HIGH);
  }
  for (int c = 0; c < numCols; c++) {
    pinMode(colPins[c], INPUT_PULLUP);
  }

  Wire.setSDA(OLED_SDA);
  Wire.setSCL(OLED_SCL);
  Wire.begin();
  Wire.setClock(100000);

  delay(150);

  if (!display.begin(SSD1306_SWITCHCAPVCC, SCREEN_ADDRESS)) {
    while (true);
  }

  display.ssd1306_command(SSD1306_DISPLAYOFF);
  display.clearDisplay();
  display.display();
  delay(15);
  display.ssd1306_command(SSD1306_DISPLAYON);

  updateBatteryReading(true);

  KeyboardBLE.begin("Pico W Macropad", "DIY", KeyboardLayout_it_IT);
  MouseBLE.begin("Pico W Macropad");

  renderPairingScreen();
}

void loop() {
  if (wifiOtaEnabled) {
    otaServer.handleClient();
    if (otaInProgress) return;
  }

  updateBatteryReading(false);
  processPendingAppLaunch();

  handleStreamCommands(Serial);

  // 1. Scan 2x5 Matrix
  for (int r = 0; r < numRows; r++) {
    digitalWrite(rowPins[r], LOW);
    delayMicroseconds(10);
    for (int c = 0; c < numCols; c++) {
      keyState[r][c] = (digitalRead(colPins[c]) == LOW);
    }
    digitalWrite(rowPins[r], HIGH);
  }

  // 2. Check K1 + K5 Long Press (1.5s) to toggle OLED Standby/Wake
  bool comboPressed = keyState[0][0] && keyState[0][4];
  if (comboPressed) {
    if (comboHoldStart == 0) {
      comboHoldStart = millis();
      comboHandled = false;
    } else if (!comboHandled && (millis() - comboHoldStart >= SLEEP_HOLD_MS)) {
      isSleeping = !isSleeping;
      comboHandled = true;
      if (isSleeping) {
        display.clearDisplay();
        display.display();
        display.ssd1306_command(SSD1306_DISPLAYOFF);
      } else {
        display.ssd1306_command(SSD1306_DISPLAYON);
      }
    }
    for (int r = 0; r < numRows; r++) {
      for (int c = 0; c < numCols; c++) {
        prevKeyState[r][c] = keyState[r][c];
      }
    }
    return;
  } else {
    comboHoldStart = 0;
    comboHandled = false;
  }

  if (isSleeping) {
    noInterrupts();
    encoderDelta = 0;
    interrupts();
    for (int r = 0; r < numRows; r++) {
      for (int c = 0; c < numCols; c++) {
        prevKeyState[r][c] = keyState[r][c];
      }
    }
    delay(20);
    return;
  }

  // 3. Check Bluetooth HID Connection State (with any-key bypass)
  bool anyInputPressed = (digitalRead(ENC_SW) == LOW);
  for (int r = 0; r < numRows; r++) {
    for (int c = 0; c < numCols; c++) {
      if (keyState[r][c]) anyInputPressed = true;
    }
  }
  if (anyInputPressed) {
    manualBypassPairing = true;
  }

  bool bleConnected = PicoBluetoothBLEHID.connected();
  if (!bleConnected && !manualBypassPairing) {
    wasBleConnected = false;
    renderPairingScreen();
    delay(50);
    return;
  }

  if (bleConnected && !wasBleConnected) {
    wasBleConnected = true;
    manualBypassPairing = false;
    pairedBannerUntil = millis() + 2500;
  }

  if (millis() < pairedBannerUntil) {
    renderPairedBanner();
    delay(30);
    return;
  }

  // 4. Encoder Push & Rotation
  bool rawBtn = digitalRead(ENC_SW);
  if (rawBtn != lastRawBtnState) lastBtnDebounceTime = millis();
  if ((millis() - lastBtnDebounceTime) > btnDebounceDelay) {
    if (rawBtn != lastStableBtnState) {
      lastStableBtnState = rawBtn;
      if (lastStableBtnState == LOW) {
        knobControlsAction = !knobControlsAction;
      }
    }
  }
  lastRawBtnState = rawBtn;

  noInterrupts();
  int step = encoderDelta;
  encoderDelta = 0;
  interrupts();
  handleEncoderStep(step);

  // 5. Render OLED Display FIRST so key highlights respond with zero lag
  renderMainDisplay();

  // 6. Execute Single Key Presses (or toggle WiFi AP in SYS INFO via K1)
  for (int r = 0; r < numRows; r++) {
    for (int c = 0; c < numCols; c++) {
      if (keyState[r][c] && !prevKeyState[r][c]) {
        if (isSysInfoMode()) {
          if (r == 0 && c == 0) {
            toggleWifiOta();
          }
        } else {
          executeAction(modes[currentMode].actions[r][c]);
        }
      }
      prevKeyState[r][c] = keyState[r][c];
    }
  }
}