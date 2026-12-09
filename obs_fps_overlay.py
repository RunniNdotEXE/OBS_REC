"""
REC FPS indicator - OBS side. Auto-launches OBSFPS.exe and feeds it data.

Setup: put OBSFPS.exe in the same folder as this script (or set its path in the
script properties), then add this script in Tools > Scripts.
Hotkey: OBS Settings > Hotkeys > "REC FPS overlay: Show/hide" (combos like Ctrl+Shift+F work,
and it works while a game has focus).
Logs: Tools > Scripts > "Script Log" button.

Sends over UDP localhost, once per second:
  "<show> <rec> <fps> <circle|fps> <margin> <size>"
"""
import os
import socket
import subprocess
import sys
import time
import traceback

import obspython as obs

ADDR = ("127.0.0.1", 47321)
EXE_NAME = "OBSFPS.exe"
HOTKEY_NAME = "OBSFPS.toggle"
HOTKEY_DESC = "REC FPS overlay: Show/hide"

cfg = {"mode": "fps", "display": False, "margin": 12, "size": 28, "exe": "",
       "verbose": False, "startup": True, "visible": True}
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
proc = None
launched_path = None
exit_reported = False
settings_ref = None
startup_pending = True
hotkey_id = None  # set in script_load; OBS uses 0xFFFFFFFF for "invalid"
warned = set()
last_rec_frames = {"frames": None, "t": None}
last_key = None   # (show, reason) for change-only logging
last_rec = None


# ───────────────────────── logging ─────────────────────────
def log(msg, level=obs.LOG_INFO):
    if level in (obs.LOG_INFO, obs.LOG_DEBUG) and not cfg["verbose"]:
        return
    obs.script_log(level, "[OBSFPS] " + msg)


def warn_once(key, msg, level=obs.LOG_WARNING):
    """Log a problem once until clear_warn(key) says it's fixed (no spam every second)."""
    if key not in warned:
        warned.add(key)
        log(msg, level)


def clear_warn(key):
    if key in warned:
        warned.discard(key)
        log(f"Recovered: {key}")


# ───────────────────────── script UI ─────────────────────────
def script_description():
    return ("<b>REC FPS indicator</b><br>Top-left overlay via OBSFPS.exe. Green = idle, "
            "red = recording. Shows OBS's real output FPS, not the game's.<br><br>"
            "<b>Hotkey:</b> OBS Settings → Hotkeys → <i>REC FPS overlay: Show/hide</i>. "
            "It hides/shows the overlay everywhere and ticks/unticks Display Capture mode.<br>"
            "<b>Game Capture</b>: shown only while the game is hooked.<br>"
            "<b>Display/Monitor Capture</b>: needs the checkbox below (the hotkey flips it).<br>"
            "Use borderless/windowed fullscreen in games (exclusive fullscreen hides every overlay).<br>"
            "Problems? Open the <b>Script Log</b> button, everything is logged there.")


def script_properties():
    p = obs.obs_properties_create()
    m = obs.obs_properties_add_list(p, "mode", "Style", obs.OBS_COMBO_TYPE_LIST,
                                    obs.OBS_COMBO_FORMAT_STRING)
    obs.obs_property_list_add_string(m, "FPS number", "fps")
    obs.obs_property_list_add_string(m, "Tiny circle", "circle")
    obs.obs_properties_add_bool(p, "display", "Also show for Display/Monitor Capture")
    obs.obs_properties_add_bool(p, "startup", "Auto-tick the option above when OBS starts / script reloads")
    obs.obs_properties_add_int(p, "margin", "Margin from corner (px)", 0, 200, 1)
    obs.obs_properties_add_int(p, "size", "Size (px)", 10, 100, 1)
    obs.obs_properties_add_path(p, "exe", "OBSFPS.exe path (leave empty if it's in this script's folder)",
                                obs.OBS_PATH_FILE, "Executable (*.exe)", None)
    obs.obs_properties_add_bool(p, "verbose", "Verbose logging (Script Log)")
    obs.obs_properties_add_button(p, "restart", "Restart EXE Overlay", on_restart)
    obs.obs_properties_add_button(p, "status", "Print status to log", on_status)
    return p


def script_defaults(s):
    obs.obs_data_set_default_string(s, "mode", "fps")
    obs.obs_data_set_default_bool(s, "display", False)
    obs.obs_data_set_default_bool(s, "startup", True)
    obs.obs_data_set_default_int(s, "margin", 12)
    obs.obs_data_set_default_int(s, "size", 28)
    obs.obs_data_set_default_string(s, "exe", "")
    obs.obs_data_set_default_bool(s, "verbose", False)


# ───────────────────────── overlay process ─────────────────────────
def resolve_exe():
    """Configured path if set, otherwise OBSFPS.exe next to this script."""
    path = cfg["exe"].strip().strip('"')
    return path if path else os.path.join(os.path.dirname(script_path()), EXE_NAME)


def stop_overlay():
    global proc
    if proc is not None and proc.poll() is None:
        proc.terminate()
        log(f"Stopped overlay (pid {proc.pid})")
    proc = None


def launch_overlay(force=False):
    """Returns True if the overlay is running (or was just launched)."""
    global proc, launched_path, exit_reported
    path = resolve_exe()
    if proc is not None and proc.poll() is None and launched_path == path and not force:
        return True
    stop_overlay()
    if not os.path.isfile(path):
        log(f"{EXE_NAME} not found at: {path} - put it next to the script or set its path "
            f"in the script properties.", obs.LOG_ERROR)
        return False
    try:
        proc = subprocess.Popen([path], creationflags=0x08000000)  # CREATE_NO_WINDOW
        launched_path, exit_reported = path, False
        log(f"Launched {path} (pid {proc.pid})")
        return True
    except OSError as e:
        log(f"Couldn't start {path}: {e}. Antivirus/SmartScreen blocking it? "
            f"Try running it manually once.", obs.LOG_ERROR)
        return False


def check_overlay():
    """Explain it if the exe died, once."""
    global exit_reported
    if proc is None or exit_reported or proc.poll() is None:
        return
    exit_reported = True
    rc = proc.returncode
    if rc == 0:
        log("OBSFPS.exe exited right after launch (code 0). That means another OBSFPS.exe already "
            "owns UDP port 47321 - fine if you can see the overlay. If not, end it in Task Manager "
            "and press 'Restart overlay'.", obs.LOG_WARNING)
    else:
        log(f"OBSFPS.exe exited with code {rc} (1 = Winsock or window creation failed). "
            f"Try running it manually.", obs.LOG_ERROR)


def on_restart(props, prop):
    log("Restart EXE Overlay pressed")
    launch_overlay(force=True)
    return False


def on_status(props, prop):
    path = resolve_exe()
    alive = proc is not None and proc.poll() is None
    log("──── status ────")
    log(f"OBS {obs.obs_get_version_string()} | Python {sys.version.split()[0]}")
    log(f"Exe: {path} | exists: {os.path.isfile(path)} | running: {alive}"
        + (f" (pid {proc.pid})" if alive else ""))
    log(f"Style: {cfg['mode']} | margin: {cfg['margin']}px | size: {cfg['size']}px | display mode: {cfg['display']} | "
        f"overlay visible (hotkey state): {cfg['visible']}")
    log(f"Hotkey registered: {hotkey_ok()} "
        f"(bind it in Settings → Hotkeys → '{HOTKEY_DESC}')")
    active, reason = capture_state()
    log(f"Capture trigger: {'ACTIVE' if active else 'inactive'} - {reason}")
    log(f"Recording: {bool(obs.obs_frontend_recording_active())} | OBS active FPS: "
        f"{obs.obs_get_active_fps():.1f}")
    return False


# ───────────────────────── hotkey ─────────────────────────
def hotkey_ok():
    return hotkey_id is not None and hotkey_id != 0xFFFFFFFF


def on_hotkey(pressed):
    if not pressed:
        return
    new = not cfg["visible"]
    cfg["visible"] = new
    cfg["display"] = new
    if settings_ref is not None:
        try:
            obs.obs_data_set_bool(settings_ref, "display", new)
        except Exception as e:
            log(f"Couldn't update the checkbox state: {e}", obs.LOG_WARNING)
    log(f"Hotkey pressed: overlay {'ON' if new else 'OFF'}, Display Capture mode "
        f"{'ticked' if new else 'unticked'}")
    tick()


def script_save(s):
    if not hotkey_ok():
        return
    arr = obs.obs_hotkey_save(hotkey_id)
    obs.obs_data_set_array(s, "hotkey_toggle", arr)
    obs.obs_data_array_release(arr)


# ───────────────────────── capture / fps ─────────────────────────
def hook_info(src):
    ph = obs.obs_source_get_proc_handler(src)
    cd = obs.calldata_create()
    try:
        obs.proc_handler_call(ph, "get_hooked", cd)
        hooked = bool(obs.calldata_bool(cd, "hooked"))
        exe = ""
        if hooked:
            try:
                exe = obs.calldata_string(cd, "executable") or ""
            except Exception:
                pass
        return hooked, exe
    finally:
        obs.calldata_destroy(cd)


def capture_state():
    """(active, reason). Reason explains the decision, for the log."""
    n_game = n_disp = 0
    hooked_exe = None
    sources = obs.obs_enum_sources()
    try:
        for s in sources or []:
            if not obs.obs_source_showing(s):
                continue
            sid = obs.obs_source_get_id(s)
            if sid == "game_capture":
                n_game += 1
                hooked, exe = hook_info(s)
                if hooked and hooked_exe is None:
                    hooked_exe = exe or "unknown exe"
            elif sid in ("monitor_capture", "display_capture"):
                n_disp += 1
    finally:
        obs.source_list_release(sources)

    if hooked_exe is not None:
        return True, f"Game Capture hooked ({hooked_exe})"
    if cfg["display"] and n_disp:
        return True, "Display Capture visible and display mode is on"
    if n_game:
        return False, ("Game Capture is visible but not hooked (is the game running and in "
                       "borderless/windowed mode?)")
    if n_disp:
        return False, ("Display Capture is visible but display mode is off "
                       "(press the hotkey or tick the checkbox)")
    return False, "no visible Game/Display Capture source in the current scene"


def real_fps(recording):
    """Actual frames/sec OBS produces; while recording, measured from the output itself."""
    fps = obs.obs_get_active_fps()
    if not recording:
        last_rec_frames["frames"] = None
        return fps
    try:
        out = obs.obs_frontend_get_recording_output()
        if not out:
            warn_once("recording output", "OBS gave no recording output; using OBS's active FPS instead.")
            return fps
        frames = obs.obs_output_get_total_frames(out)
        obs.obs_output_release(out)
        now = time.monotonic()
        if last_rec_frames["frames"] is not None and now > last_rec_frames["t"]:
            fps = (frames - last_rec_frames["frames"]) / (now - last_rec_frames["t"])
        last_rec_frames["frames"], last_rec_frames["t"] = frames, now
        clear_warn("recording output")
    except Exception as e:
        warn_once("recording FPS", f"Couldn't measure the recorded FPS ({e}); using OBS's active FPS. "
                  f"Older OBS version?")
    return fps


def tick():
    global last_key, last_rec
    try:
        check_overlay()
        rec = bool(obs.obs_frontend_recording_active())
        active, reason = capture_state()
        show = active and cfg["visible"]
        if not cfg["visible"]:
            reason = "hidden by hotkey"
        fps = real_fps(rec)

        if rec != last_rec:
            if last_rec is not None:
                log(f"Recording {'STARTED -> overlay red' if rec else 'STOPPED -> overlay green'}")
            last_rec = rec
        if (show, reason) != last_key:
            log(f"Overlay {'SHOWN' if show else 'HIDDEN'} - {reason}")
            last_key = (show, reason)

        msg = f"{int(show)} {int(rec)} {fps:.1f} {cfg['mode']} {cfg['margin']} {cfg['size']}"
        sock.sendto(msg.encode(), ADDR)
        clear_warn("update loop")
    except Exception:
        # Logged once per distinct error; never propagates into OBS.
        warn_once("update loop", "Update failed:\n" + traceback.format_exc(), obs.LOG_ERROR)


# ───────────────────────── lifecycle ─────────────────────────
def script_update(s):
    global settings_ref, startup_pending
    settings_ref = s
    disp = obs.obs_data_get_bool(s, "display")
    if disp and not cfg["display"]:
        cfg["visible"] = True  # ticking it manually should make the overlay appear
    cfg["display"] = disp
    cfg["mode"] = obs.obs_data_get_string(s, "mode")
    cfg["margin"] = obs.obs_data_get_int(s, "margin")
    cfg["size"] = obs.obs_data_get_int(s, "size")
    cfg["exe"] = obs.obs_data_get_string(s, "exe")
    cfg["startup"] = obs.obs_data_get_bool(s, "startup")
    cfg["verbose"] = obs.obs_data_get_bool(s, "verbose")
    log(f"Settings: style={cfg['mode']}, margin={cfg['margin']}px, size={cfg['size']}px, display mode={cfg['display']}, "
        f"verbose={cfg['verbose']}")

    ok = launch_overlay()

    if startup_pending:  # once per load: try to tick the display option
        startup_pending = False
        if cfg["startup"]:
            try:
                if not ok:
                    raise RuntimeError("the overlay exe isn't running")
                obs.obs_data_set_bool(s, "display", True)
                cfg["display"], cfg["visible"] = True, True
                log("Startup: ticked 'Also show for Display/Monitor Capture'")
            except Exception as e:
                cfg["display"] = False
                try:
                    obs.obs_data_set_bool(s, "display", False)
                except Exception:
                    pass
                log(f"Startup auto-tick failed ({e}); left it unticked.", obs.LOG_WARNING)


def script_load(s):
    global hotkey_id
    log(f"Loaded. OBS {obs.obs_get_version_string()}, Python {sys.version.split()[0]}")
    hotkey_id = obs.obs_hotkey_register_frontend(HOTKEY_NAME, HOTKEY_DESC, on_hotkey)
    if not hotkey_ok():
        log("Couldn't register the hotkey.", obs.LOG_ERROR)
    else:
        arr = obs.obs_data_get_array(s, "hotkey_toggle")
        obs.obs_hotkey_load(hotkey_id, arr)
        obs.obs_data_array_release(arr)
        log(f"Hotkey registered. Bind it in Settings → Hotkeys → '{HOTKEY_DESC}'")
    obs.timer_add(tick, 1000)


def script_unload():
    obs.timer_remove(tick)
    stop_overlay()
    log("Unloaded")
