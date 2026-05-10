# Agent Instructions

## Project Overview

ESP32-C3 PC Monitor — reads hardware metrics from LibreHardwareMonitor (LHM) on a Windows PC via Python, sends them over USB Serial to an ESP32-C3, and displays them on a 128x64 SSD1306 OLED.

## File Map

| File | Role |
|---|---|
| `monitor.py` | Python script — runs on PC, collects data, sends to ESP32 via serial |
| `arduino-code/arduino-code.ino` | Arduino sketch — receives serial data, renders to OLED |
| `config.json` | Auto-generated at runtime — stores user's saved LHM exe path. Not committed. |
| `lib/` | LHM download destination if user picks [D]. Not committed. |

## Serial Protocol

`monitor.py` sends one line per second over Serial at 115200 baud:

```
cpu%|cpu_temp|ram%|gpu%|gpu_temp|net_up|net_down|HH:MM:SS
```

- All fields are strings. LHM fields fall back to `N/A` when unavailable.
- `net_up` / `net_down` are in MB/s, always present (from Windows `netstat -e`).
- `HH:MM:SS` is always present (local system clock).

## OLED Pages

| Index | Content | Source |
|---|---|---|
| 0 | CPU%, GPU%, RAM% | LHM |
| 1 | CPU temp, GPU temp | LHM |
| 2 | Upload / Download MB/s | netstat |
| 3 | Clock HH:MM | system time |

Pages 0 and 1 are skipped when `fields[0] == "N/A"` (LHM unavailable). Button cycles only through available pages.

## Key Conventions

- **`monitor.py`** — all user-facing strings in English.
- **LHM bootstrap** — `bootstrap_lhm()` returns `(lhm_enabled: bool, lhm_managed: bool)`. `lhm_managed` is `True` only if this script started LHM (not if it was already running).
- **Elevation** — LHM must run as Administrator. Use `ctypes.windll.shell32.ShellExecuteW(..., "runas", ...)` to launch or kill it, never `subprocess.Popen` directly.
- **Config persistence** — use `load_config()` / `save_config()` for any user preference that should survive between runs. Backed by `config.json`.
- **Graceful shutdown** — `KeyboardInterrupt` is caught in `main()`. Always close `ser` in `finally`. Optionally kill LHM if `lhm_managed`.

## Hardware Pins

| Signal | ESP32-C3 GPIO |
|---|---|
| OLED SDA | 8 |
| OLED SCL | 9 |
| Button | 4 (INPUT_PULLUP, active LOW) |
