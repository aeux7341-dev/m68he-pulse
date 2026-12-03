# M68HE Pulse (Unofficial)

Unofficial open-source Python RGB controller for the **Furycube M68HE** magnetic switch keyboard (`VID 0x1CA6 / PID 0x6E01`). Provides real-time **Audio-Reactive Music Bar** and **Screen Sync** modes via USB HID (`MI_02`), with a dark GUI and global Windows hotkeys.

> **Disclaimer:** This is an independent, unofficial community tool and is **not** affiliated with, endorsed by, or supported by Furycube.

## Supported Hardware

- **Tested:** Furycube M68HE (`VID_1CA6`, `PID_6E01`, `MI_02`, 68-key `5x15` matrix) over wired USB.
- **Untested:** Other `driver.furycube.com` / SparkLink Hall-Effect models (e.g., `M68HE v2`, `M30HE`) may share a similar HID protocol, but have not been tested and likely require a different `PID` or matrix layout.
- **Not Compatible:** Mechanical keyboards using QMK/VIA or different vendor protocols.

## Features

- **Music Mode (Left-to-Right Bar):** Captures Windows system audio via WASAPI loopback (`PyAudioWPatch`) with zero virtual audio cables; supports switching between **Win Default** and **FxSound** audio sources, adjustable sensitivity (`1–100`), custom color picker, and 7 pastel presets.
- **Screen Sync Mode:** Captures the primary display via `mss` (with GDI `CAPTUREBLT` disabled to prevent cursor flicker) and maps averaged colors with adjustable vibrance (`1.0–3.0`) to the `5x15` keyboard matrix at 45 FPS.
- **Off / Clear Mode:** Sends the native `ff 00 ff 00` clear packet sequence cleanly across all active LED slots.
- **Live 68-Key GUI Preview:** Dark UI inspired by the stock driver with real-time key preview, hide-to-background mode, and single-instance protection.
- **Global Windows Hotkeys:**
  - `Ctrl + Alt + M` — Cycle mode (`Music -> Screen Sync -> Off`)
  - `Ctrl + Alt + C` — Cycle pastel color presets
  - `Ctrl + Alt + G` — Show / restore the GUI window

## Requirements

- Windows 10 / 11
- Python 3.10+ (tested on Python 3.13)
- Close the official `driver.furycube.com` web driver tab before running so it does not conflict on HID `MI_02`.

## Installation & Usage

### Option 1: Standalone `.exe` (No Python Required)

Download `m68he-pulse.exe` from the [Releases](https://github.com/aeux7341-dev/m68he-pulse/releases) page and double-click to run. Toggle **Start with Windows** in the sidebar to launch automatically on boot in background mode (`Ctrl + Alt + G` to show UI).

### Option 2: Run from Source (Python 3.10+)

```powershell
git clone https://github.com/aeux7341-dev/m68he-pulse.git
cd m68he-pulse
run.bat
```

`run.bat` automatically installs dependencies from `requirements.txt` on the first run and starts the app in the background (`Ctrl + Alt + G` to open GUI). Or run directly with GUI visible:

```powershell
pip install -r requirements.txt
python music_rgb.py
```

### Build `.exe` Yourself

```powershell
pip install pyinstaller
pyinstaller --onefile --windowed --name m68he-pulse --collect-all hidapi music_rgb.py
```

## License

[MIT](LICENSE)
