# Custodia

A small always-on-top desktop widget for Windows 10/11 and macOS that shows **CPU, RAM and GPU
usage** and runs **virus/malware scans**: with the Microsoft Defender engine already built into
Windows, or with the free ClamAV engine on a Mac (see [Mac](#mac)).

Downloads (stable): [Custodia.exe](https://github.com/thaqif0709/custodia/releases/latest/download/Custodia.exe)
for Windows, [Custodia-macOS.zip](https://github.com/thaqif0709/custodia/releases/latest/download/Custodia-macOS.zip)
for Apple Silicon Macs. Once installed, Custodia updates itself: a banner (and the ⋯ menu)
offers each new release. **Get test builds** in the ⋯ menu switches to the
[latest build](https://github.com/thaqif0709/custodia/releases/tag/latest-build), rebuilt on
every change.

**Releasing:** raise `__version__` in `custodia/__init__.py`, push, then run the **Release**
workflow (Actions tab). It builds both apps and publishes them as release `vX.Y.Z`.

![layout](docs/widget.png)

- Live CPU, RAM, GPU and network usage with 60-second history graphs, plus free space per drive
- Resizable: drag the grip in the bottom-right corner. Wider fits more detail; taller makes
  the graphs bigger. Shorter shrinks the graphs, then hides parts, least important first:
  graphs, the protection details, then the DISK, NET and GPU rows, then the Protection
  section, then RAM. Any shorter and it turns into the compact bar. Ctrl + scroll
  (⌘ + scroll on a Mac) or ⋯ → Widget size scales everything up or down
- Text size (⋯ → Text size): Small, Standard (the default), Large, Extra large or Huge
- CPU and GPU temperatures (see [Temperatures](#temperatures))
- Click CPU or RAM to see the 5 apps using the most, grouped like Task Manager, with an End button
- Protection status at a glance: Defender real-time protection, firewall, and virus-definition age
  (or the name of your third-party antivirus)
- Auto-scan downloads: every new file or unzipped folder in Downloads is scanned with Defender
  as soon as it finishes downloading
- Alerts (Windows notification + banner in the widget) when CPU or RAM stays high for a minute,
  the Windows drive is almost full, or protection is switched off
- GPU: NVIDIA via NVML (usage + VRAM), or AMD/Intel/NVIDIA via the Windows GPU counters Task Manager uses
- Quick scan, full scan, scan a file or folder, update virus definitions
- Tray icon (shield turns red if protection is off, blue while scanning) and a one-line compact mode
- Borderless, draggable, remembers its position; adjustable opacity; optional start with Windows
- Uses roughly 25-40 MB RAM and well under 1% CPU

## Custodia the ostrich

![walking](docs/ostrich-walk.gif)

A security-camera-headed ostrich patrols the bottom of your screen, just above the taskbar.

![moods](docs/ostrich-moods.png)

| What it's doing | Means |
| --- | --- |
| Strolling, stopping, panning its camera, sometimes looking at you | All quiet (green light blinks) |
| Walking slowly with a blue beam on the ground, red light blinking | A scan is running |
| Standing still, staring at you, "CPU is working hard…" | CPU has been above 85% for 5 seconds |
| Sprinting with a speech bubble | An alert just fired, or a threat was found |

Hover it for quick stats, click it to show or hide the widget, right-click for the menu.

**Grab it.** Press and drag the ostrich to carry it anywhere on screen. It dangles by the
scruff of its neck, kicks, swings when you move fast and complains about it. Let go and it
falls back to the taskbar, lands in a puff of dust, shakes itself off and glares at you
before going back to its patrol. A plain click still shows or hides the widget.

![grab and drop](docs/ostrich-drag.png)

It hides itself while a game, video or presentation is full screen. Turn it off or change
its size with *Show ostrich* and *Ostrich size* in the menu. Untick *Ostrich always on top*
to let your other windows cover it, so it only shows on the desktop and around them.

## Why Defender, not a custom antivirus?

Detecting malware reliably needs a signature database updated many times a day and a
real-time engine. Microsoft Defender ships with Windows and does that, so Custodia drives
its command-line scanner (`MpCmdRun.exe`) instead of pretending to be an antivirus. Anything
found is quarantined by Defender according to your Windows Security settings, and Custodia
opens *Windows Security > Protection history* so you can review it.

If you use a different antivirus (Norton, Bitdefender, ...), Windows turns Defender's scanner
off and the scan buttons will report an error: scan with that product instead.

## Mac

The Mac version has the same widget, characters, compact mode, scan history and themes, with
a few differences:

- **Install (easiest):** paste this into Terminal. It installs or updates Custodia and opens
  it without the *"Custodia" Not Opened* prompt:

  ```bash
  curl -fsSL https://github.com/thaqif0709/custodia/releases/latest/download/install-mac.sh | bash
  ```

  Or download `Custodia-macOS.zip`, unzip it and drag Custodia to Applications. The app isn't
  signed with a paid Apple Developer ID, so a browser download gets *"Custodia" Not Opened* the
  first time: click **Done**, open System Settings → Privacy & Security, scroll down to
  *"Custodia" was blocked*, click **Open Anyway** and confirm with your password. (Or run
  `xattr -dr com.apple.quarantine /Applications/Custodia.app` in Terminal once.) It runs on
  Apple Silicon Macs.
- **Scanning uses ClamAV.** macOS has no scanner other apps can drive (XProtect works on its
  own), so install the free, open-source ClamAV once with [Homebrew](https://brew.sh):
  `brew install clamav`. Custodia downloads the virus definitions itself the first time you
  scan, and moves infected files to its Quarantine folder (⋯ → Open Quarantine folder).
  ClamAV loads its whole signature set for every scan, so each scan takes a few extra
  seconds and around 1 GB of memory while it runs.
- **Protection status** shows XProtect, the macOS firewall (macOS ships with it off, so that
  never raises an alert) and the age of ClamAV's definitions.
- **Glass** uses macOS's own live blur behind the widget.
- **GPU usage** comes from the graphics driver (Apple Silicon, Intel or AMD). **Temperatures**
  aren't shown: macOS only lets apps with administrator rights read the sensors.
- The shield sits in the **menu bar** instead of the system tray, and **Open at login**
  replaces Start with Windows.
- The characters walk above the Dock and follow you to every desktop (Space).
- macOS may ask to let Custodia access Downloads, Desktop or Documents the first time it
  scans them.

## Run it

1. Install [Python 3.10+](https://www.python.org/downloads/windows/) (tick "Add python.exe to PATH").
2. In this folder:
   ```bat
   pip install -r requirements.txt
   ```
3. Double-click `run.bat` (or `pythonw custodia_app.py`).

## Build a standalone .exe

Double-click `build.bat`. It produces `dist\Custodia.exe`, which runs on PCs without Python.

## Pick a character

*Character* in the menu switches between the ostrich and the **knight kitten**: a fluffy
chibi kitten in silver armour and a cream cape, with a pink bow and an oversized sword. She
salutes, polishes her blade, practises swings, leans on her sword, fixes her bow and naps when
things are quiet. She marches on patrol during scans, charges at threats, and lands on her feet
when you drop her. Size, always-on-top and the grab-and-drop work the same for every character.

The **mecha spider** is a gunmetal cyberpunk robot with neon strips and a cluster of glowing
eyes. It roams the whole screen edge: along the taskbar, up the sides and upside down across
the top, sometimes dropping on a silk thread, spinning a web in a corner, or jet-jumping to
another edge. It sweeps a laser while scanning and fires a silk line to catch itself when you
drop it.

![mecha spider](docs/mecha-spider.png)

Each character brings its own look for Custodia's windows: dark glass for the ostrich, soft
pink glass for the knight kitten, and dark glass with neon edges for the mecha spider.

![themes](docs/themes.png)

![knight kitten](docs/knight-kitten.png)

## Startup animation

![Startup animation](docs/splash.gif)

When Custodia starts, a retro pixel-art card in the middle of the screen shows the ostrich in a
close-up while it loads: the camera lens focuses, the title stamps in and the loading bar fills.
It fades out once everything is ready. Turn it off with **⋯ → Startup animation**.

## Glass

![frosted glass](docs/glass.png)

Custodia's windows are frosted glass: whatever is behind them shows through, blurred and
tinted, and the glass updates as you move the widget or the content behind it changes.
Corners are rounded (Windows 11 rounds them natively; on Windows 10 Custodia clips them).

To see behind itself, Custodia asks Windows to leave its own windows out of screen capture.
A side effect is that **Custodia doesn't appear in screenshots, recordings or screen
sharing while glass is on**. Untick *Glass effect* in the menu to switch to a plain dark
background; Custodia then shows up in captures again.

## Using the widget

| Action | How |
| --- | --- |
| Move | Drag anywhere on the widget |
| Menu (scans, opacity, startup, exit) | Right-click, or click `⋯` |
| Top apps | Click the CPU or RAM row |
| Quick scan / cancel | The button in the Protection row |
| Open Windows Security | Click the ✓/✗ protection line |
| Compact mode (one line) | The `–` button in the title bar (the square button on the bar brings the full widget back), or *Compact mode* in the menu or the tray |
| Hide to tray | `✕` — click the shield icon in the system tray to bring it back |
| Scan history | Click the last-scan line under Protection, or *Scan history…* in the menu |
| Exit | *Exit* in the menu, or *Exit Custodia* in the tray |

To check that detection works, save the harmless
[EICAR test file](https://www.eicar.org/download-anti-malware-testfile/) and use *Scan a file…*:
Defender should report one threat.

Settings live in `%APPDATA%\Custodia\config.json`. "Start with Windows" adds a value under
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (no admin rights needed).

## Temperatures

- **GPU**: read directly on NVIDIA cards. AMD and Intel cards need LibreHardwareMonitor (below).
- **CPU**: Windows doesn't let ordinary apps read the CPU's temperature sensor; doing it directly
  needs admin rights and a kernel driver. Custodia doesn't install one. Instead:
  - Install the free, open-source [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor),
    run it as administrator and leave it running (minimised is fine). Custodia reads its sensors
    automatically, for both CPU and GPU, within a few seconds. OpenHardwareMonitor works too.
  - Without it, Custodia shows the Windows ACPI thermal zone if your PC has one, marked with `~`.
    That's often a motherboard zone rather than the CPU, so it's never used for alerts.
- Colours: grey below 70 °C, amber up to 85 °C, red above. Alerts fire after 30 seconds at
  `alert_cpu_temp` (90 °C) or `alert_gpu_temp` (87 °C).
- *About temperatures…* in the menu shows which source Custodia is using.

## Auto-scan downloads

Custodia checks your Downloads folder every 3 seconds. When a new file has finished downloading
(browser temp files like `.crdownload` and `.part` are skipped, and the file must stop changing),
it asks Defender to scan it. Clean files get a green "Download checked" line and a ✓ from the
ostrich; a threat gets a notification, the ostrich sprints, and Windows Security opens.

- Files that were already in Downloads when Custodia started are not rescanned.
- Defender's real-time protection usually catches bad downloads first. This is a second,
  visible check; if Defender removed the file before Custodia got to it, Defender's own
  notification is the one you'll see.
- Download scans run separately from manual scans, so they never wait for a full scan.
- Turn it off with *Auto-scan downloads* in the menu, or pick another folder with
  *Downloads folder to watch…*.

## Scan history

Every scan is logged: quick, full and custom scans, auto-scanned downloads and definition
updates, with the result (clean, threats, quarantined, failed or cancelled) and when it ran.
Open it by clicking the last-scan line under Protection, or with *Scan history…* in the menu.
The log is `%APPDATA%\Custodia\scan-history.jsonl` (one JSON object per line), keeps the last
500 scans, and *Clear* empties it. Windows Security keeps its own, separate protection history.

## Alerts

Thresholds live in `config.json`: `alert_cpu` (95), `alert_ram` (90), `alert_disk_free` (10 % free).
Each alert repeats at most every 15 minutes; turn them all off with *Alerts* in the menu.
Notifications show "Windows PowerShell" as their sender, because that is how an app without
an installer is allowed to send them.

## Notes

- Updating virus definitions may ask for, or need, administrator rights on some PCs.
- GPU usage with the Windows counters is the 3D engine load summed across apps (what Task
  Manager shows for "3D"); it appears a couple of seconds after start-up.
