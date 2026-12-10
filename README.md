A simple FPS overlay for OBS Studio that displays your recording status as its FPS or a circle without showing up in the video. Customizable + Supports Hotkeys. (python addon - Win x64 only). Read the full description below for more info:


---


# REC FPS Indicator for OBS Studio

A tiny on-screen indicator for the **top-left corner** of your screen that shows when OBS is *actually* recording.
- Shows **OBS's real output FPS** as the indicator, not the game's. If your game runs at 60 but OBS records at 45, you see 45.
- Status: **Green** = not recording, **red** = recording
- You can change the FPS with a **Circle** and the sizes of both and their spot (margin) is tweakable.
- A hotkey you set shows/hides it (its in OBS's normal Hotkey settings)
- Never appears in your recordings, and doesn't inject into games. (so it shouldn't crash them or trip anti-cheat.)


---

## ⚠️ IMPORTANT
- **X64 Windows only!**
- **If you are updating, delete the `__pycache__` folder from your OBS scripts folder first.**
   Otherwise OBS may keep loading the old version of the script and/or it can cause other issues.

- **In `Game capture` mode it should ONLY work if you're running the game as a borderless window NOT (Exclusive)Full screen** **Check     your in game settings→display for borderless window**

---

## How to install

### 1. Get the right Python (version)

OBS Studio's Python scripting only works with slightly older Python versions, and **it does not work with the latest 
Python**. If you just grab the latest one, OBS will say it can't find or load it. 

Install **Python 3.12**:
```
py install 3.12
```
Run it in PowerShell or Command Prompt. If it says 3.12 is already installed,
or downloaded, extracted and reported the install you're good, **move on (to option 2)**

> If `py` isn't recognized, install the Python install manager first, then run the command above again:
> ```
> winget install 9NQ7512CXL7T
> ```
> **If 3.12 doesn't work for you, `py install 3.11` is the fallback command.
> (Older OBS versions need older Python versions so updating OBS is also highly recommended)**

### 2. Tell OBS where Python is

1. Open File Explorer, click the address bar, paste this, and press Enter:
   ```
   %LOCALAPPDATA%\Python\pythoncore-3.12-64
   ```
2. Click the address bar again and copy the full path it shows.
3. In OBS: **Tools → Scripts → Python Settings** tab. Paste the path into **Python Install Path** (or use Browse and pick that folder).
4. OBS should now show the loaded Python version under the path. If it does, you're ready.

### 3. Add the script

1. Download `OBSFPS.exe` and `obs_fps_overlay.py` from the [Releases page](../../releases/latest).
2. In OBS: **Tools → Scripts → Scripts** tab → click the **+** button. It opens OBS's scripts folder.
3. Drop **both files** (`OBSFPS.exe` and `obs_fps_overlay.py`) straight into that folder. Windows may ask for administrator permission.
4. Double-click `obs_fps_overlay.py` to add it. It appears in the list with all its options, and the overlay app starts automatically.


---


## How to use & optional changes

**- Setting your hotkey**

**OBS → Settings → Hotkeys.** At the top section, just below *Screenshot Output* and *Screenshot Selected Source*, 
find **REC FPS overlay:Show/hide**. Click its box, press your combo (Ctrl / Shift / Alt combinations work), then click OK.

- Additional Options in the script panel (OBS→Tools→Scripts→OBS_FPS_overlay.py):

**- The FPS/circle icon style:** 

`Style` For the type
`Margin from corner` & `Size px` for Position and size...
pretty straightforward.

**Verbose logging & Print status to logs**

for finding errors & issues... just leave it alone willya? (unless it dosen't work and you really need that indicator). :D

if so:


---


## Troubleshooting
**First off: Run your games in borderless/windowed fullscreen.** In true exclusive fullscreen, no external overlay can draw on top of the game. as mentioned above.
1. Open **Tools → Scripts → Script Log**. It shows you the overall script status.
2. Tick **Verbose logging**, then press **Print status to log**. It reports the exe path, whether the overlay is running, and why it is shown or hidden.
3. Nothing shows up? Check that you're using Game Capture (hooked) or have Display Capture mode ticked, and that your game isn't in exclusive fullscreen.
4. Overlay stopped responding? Press **Restart EXE Overlay**.
5. "Python not found" or the script won't load? Revisit step 1, you probably have a Python version that's too new. (Tools→Scripts→Python settings should say:"Loaded Python version 3.12)
6. **If not using the hotkey:**
For the `Game Capture source` it just runs with OBS and shows the indicator.
but for `Display / Monitor Capture`, the **Also show for Display/Monitor Capture** in the script options should be ticked.(it's ticked automatically at startup if things work correctly but it's worth mentioning).

***Antivirus or SmartScreen may flag*** `OBSFPS.exe` because it's a small unsigned program. If you'd rather not trust the download, **build it yourself below.**


## Build the exe yourself

With MinGW-w64 GCC (for example `winget install -e --id BrechtSanders.WinLibs.POSIX.UCRT`):

```
gcc OBSFPS.c -o OBSFPS.exe -O2 -s -mwindows -lgdi32 -lws2_32
```
(You need the actual compiler first and then run the build command after navigating to the source code folder where the .C file is in PowerShell and it spits out your .exe)
## How it works under the hood

The Python script runs inside OBS and reads the real output FPS, recording state and capture hook state. It sends them once per second over local UDP (`127.0.0.1:47321`) to `OBSFPS.exe`, a small native window that is topmost, click-through and excluded from screen capture. They are separate processes, and nothing touches the game.

## Requirements

- Windows 10 (version 2004) or newer
- A recent OBS Studio
- Python 3.12 (or 3.11), set in OBS's Python Settings

## Credits

This project was coded by **Claude Sonnet 5.5** (an AI model made by Anthropic) directed by **RunniNDotEXE**, who directed the design, tested it on real games, debugged and published it.
