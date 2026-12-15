# Custodia

A small always-on-top desktop widget for Windows 10/11 that shows **CPU, RAM and GPU usage**
and runs **virus/malware scans** with the Microsoft Defender engine already built into Windows.

![layout](docs/widget.png)

- Live CPU, RAM and GPU percentages with a 60-second history graph
- GPU: NVIDIA via NVML (usage + VRAM), or AMD/Intel/NVIDIA via the Windows GPU counters Task Manager uses
- Quick scan, full scan, scan a file or folder, update virus definitions
- Borderless, draggable, remembers its position; adjustable opacity; optional start with Windows
- Uses roughly 25-40 MB RAM and well under 1% CPU

## Why Defender, not a custom antivirus?

Detecting malware reliably needs a signature database updated many times a day and a
real-time engine. Microsoft Defender ships with Windows and does that, so Custodia drives
its command-line scanner (`MpCmdRun.exe`) instead of pretending to be an antivirus. Anything
found is quarantined by Defender according to your Windows Security settings, and Custodia
opens *Windows Security > Protection history* so you can review it.

If you use a different antivirus (Norton, Bitdefender, ...), Windows turns Defender's scanner
off and the scan buttons will report an error: scan with that product instead.

## Run it

1. Install [Python 3.10+](https://www.python.org/downloads/windows/) (tick "Add python.exe to PATH").
2. In this folder:
   ```bat
   pip install -r requirements.txt
   ```
3. Double-click `run.bat` (or `pythonw custodia_app.py`).

## Build a standalone .exe

Double-click `build.bat`. It produces `dist\Custodia.exe`, which runs on PCs without Python.

## Using the widget

| Action | How |
| --- | --- |
| Move | Drag anywhere on the widget |
| Menu (scans, opacity, startup, exit) | Right-click, or click `⋯` |
| Quick scan / cancel | The button in the Protection row |
| Close | `✕` |

To check that detection works, save the harmless
[EICAR test file](https://www.eicar.org/download-anti-malware-testfile/) and use *Scan a file…*:
Defender should report one threat.

Settings live in `%APPDATA%\Custodia\config.json`. "Start with Windows" adds a value under
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (no admin rights needed).

## Notes

- Updating virus definitions may ask for, or need, administrator rights on some PCs.
- GPU usage with the Windows counters is the 3D engine load summed across apps (what Task
  Manager shows for "3D"); it appears a couple of seconds after start-up.
