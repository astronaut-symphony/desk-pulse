# desk-pulse

Real-time PC hardware monitor on a 128x64 OLED, powered by an **ESP32-C3 Super Mini** and **LibreHardwareMonitor**.

## Hardware

| Component | Details |
|---|---|
| Microcontroller | Nologo ESP32-C3 Super Mini |
| Display | 0.96" SSD1306 OLED, 128x64, I2C |
| Button | Tactile push button — GPIO4 to GND (internal pull-up) |

**OLED wiring:** SDA → GPIO8, SCL → GPIO9, VCC → 3.3V, GND → GND

## Requirements

**PC:** Python 3.x — `pyserial` is installed automatically on first run.

**Arduino IDE:** ESP32 board support + libraries `Adafruit SSD1306` and `Adafruit GFX Library` (via Library Manager).

**LibreHardwareMonitor** (optional): requires [.NET 6 Runtime](https://dotnet.microsoft.com/en-us/download/dotnet/6.0).

## Setup

**1. Arduino** — open `arduino-code\arduino-code.ino` in Arduino IDE and upload to the ESP32-C3.

**2. Python** — set your COM port in `monitor.py`:
```python
COM_PORT = "COM5"
```
Then run:
```
python monitor.py
```

On startup, `monitor.py` handles LibreHardwareMonitor automatically:
1. Checks if LHM web server is already running at `http://localhost:8085`
2. If not, searches common install locations and tries to start it (UAC prompt will appear)
3. If not found, prompts you to choose:
   ```
     [D] Download to ./lib  (folder is configurable)
     [P] Provide path to your existing installation  (saved to config.json)
     [S] Skip LHM
   ```

Press **Ctrl+C** to stop — the serial port is closed cleanly and you'll be asked whether to also stop LHM.

## Pages

| # | Page | Requires LHM |
|---|---|---|
| 1 | **Usage** — CPU%, GPU%, RAM% | ✅ |
| 2 | **Temps** — CPU & GPU temperature | ✅ |
| 3 | **Network** — Upload / Download in MB/s | ❌ |
| 4 | **Clock** — HH:MM | ❌ |

> In fallback mode (LHM unavailable), pages 1 & 2 are hidden — only Network and Clock are accessible.

## How It Works

```
[Normal]   LHM → HTTP :8085 → monitor.py → Serial 115200 → ESP32-C3 → OLED
[Fallback] Windows netstat + system clock → monitor.py → Serial 115200 → ESP32-C3 → OLED
```

Serial payload (pipe-separated, sent every second):
```
cpu%|cpu_temp|ram%|gpu%|gpu_temp|net_up|net_down|HH:MM:SS
```

## Files

```
pc-monitoring/
├── arduino-code/
│   └── arduino-code.ino # Arduino sketch
├── monitor.py          # Python data bridge
├── config.json         # Auto-generated — stores saved LHM path
└── lib/                # LHM download destination (if chosen)
```
