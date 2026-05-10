#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define BUTTON_PIN   4
#define NUM_PAGES    4
#define NUM_FIELDS   8

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, -1);

String incoming = "";
String fields[NUM_FIELDS];
bool   hasData      = false;
int    currentPage  = 0;

// Debounce
bool          buttonState     = HIGH;
bool          lastButtonState = HIGH;
unsigned long lastDebounce    = 0;
const unsigned long DEBOUNCE_DELAY = 50;

void parseData(const String &data) {
  int idx = 0, start = 0;
  for (int i = 0; i <= (int)data.length() && idx < NUM_FIELDS; i++) {
    if (i == (int)data.length() || data[i] == '|') {
      fields[idx++] = data.substring(start, i);
      start = i + 1;
    }
  }
}

bool isPageAvailable(int page) {
  if (page == 0 || page == 1) return fields[0] != "N/A"; // requires LHM
  return true; // network & clock always available
}

int nextAvailablePage(int from) {
  for (int i = 1; i <= NUM_PAGES; i++) {
    int candidate = (from + i) % NUM_PAGES;
    if (isPageAvailable(candidate)) return candidate;
  }
  return from;
}

// Print string right-aligned at row y, text size sz (built-in font: 6px/char per size unit)
void printRight(const String &s, int y, uint8_t sz) {
  int x = SCREEN_WIDTH - (int)s.length() * 6 * sz;
  display.setCursor(x, y);
  display.print(s);
}

String fmtTemp(const String &val) {
  return (val == "N/A") ? "--\xF7" : val + "\xF7"; // degree symbol
}

void displayPage() {
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(2);

  switch (currentPage) {

    case 0: // ── Usage: CPU / GPU / RAM ────────────────
      display.setCursor(0,  0); display.print("CPU:");
      display.setCursor(0, 22); display.print("GPU:");
      display.setCursor(0, 44); display.print("RAM:");
      printRight(fields[0] + "%",  0, 2);
      printRight(fields[3] + "%", 22, 2);
      printRight(fields[2] + "%", 44, 2);
      break;

    case 1: // ── Temps: CPU / GPU ──────────────────────
      display.setCursor(0,  4); display.print("CPU:");
      display.setCursor(0, 36); display.print("GPU:");
      printRight(fmtTemp(fields[1]),  4, 2);
      printRight(fmtTemp(fields[4]), 36, 2);
      break;

    case 2: // ── Network up / down ─────────────────────
      printRight(fields[5] + " MBps",  4, 2);
      printRight(fields[6] + " MBps", 36, 2);
      display.setCursor(0,  4); display.print((char)0x18); // ↑
      display.setCursor(0, 36); display.print((char)0x19); // ↓
      break;

    case 3: // ── Clock HH:MM ───────────────────────────
      display.setTextSize(3);
      {
        String hhmm = (fields[7].length() >= 5) ? fields[7].substring(0, 5) : fields[7];
        int cx = (SCREEN_WIDTH - (int)hhmm.length() * 18) / 2;
        display.setCursor(cx, 20);
        display.print(hhmm);
      }
      break;
  }

  display.display();
}

void setup() {
  Serial.begin(115200);
  Wire.begin(8, 9);
  pinMode(BUTTON_PIN, INPUT_PULLUP);

  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    while (true);
  }

  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);

  display.setTextSize(2);
  // center "Waiting..." horizontally (10 chars × 12px = 120px)
  display.setCursor(4, 10);
  display.print("Waiting...");

  display.setTextSize(1);
  // center "Run monitor.py" (14 chars × 6px = 84px)
  display.setCursor(22, 42);
  display.print("Run monitor.py");

  display.display();
}

void loop() {
  // Serial receive
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      parseData(incoming);
      incoming = "";
      if (!hasData) {
        hasData = true;
        if (!isPageAvailable(currentPage))
          currentPage = nextAvailablePage(currentPage);
      }
      displayPage();
    } else {
      incoming += c;
    }
  }

  // Button debounce → cycle page
  bool reading = digitalRead(BUTTON_PIN);
  if (reading != lastButtonState) lastDebounce = millis();
  if ((millis() - lastDebounce) > DEBOUNCE_DELAY) {
    if (reading != buttonState) {
      buttonState = reading;
      if (buttonState == LOW) {
        currentPage = nextAvailablePage(currentPage);
        if (hasData) displayPage();
      }
    }
  }
  lastButtonState = reading;
}
