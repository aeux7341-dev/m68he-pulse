import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import colorchooser
import winreg
import hid
import mss
import mss.windows.gdi as _mss_gdi
import numpy as np
import pyaudiowpatch as pyaudio

_mss_gdi.CAPTUREBLT = 0  # Prevent Windows cursor flicker from GDI CAPTUREBLT

VID = 0x1CA6
PID = 0x6E01
INTERFACE = 2
FPS = 45
STRIDE = 21
ROWS = 5
COLS = 15
TOTAL_SLOTS = 9 * 15
MODES = ("music", "screen", "off")
COLOR_PRESETS = (
    ("Ice Cyan", (255, 255, 110), "#6effff"),
    ("Sky Pastel", (255, 200, 120), "#78c8ff"),
    ("Mint Ice", (200, 255, 120), "#78ffc8"),
    ("Lavender", (255, 130, 185), "#b982ff"),
    ("Sakura Pink", (195, 130, 255), "#ff82c3"),
    ("Soft Peach", (120, 165, 255), "#ffa578"),
    ("Cool White", (255, 240, 210), "#d2f0ff"),
)

BG_ROOT = "#0f0f12"
BG_PANEL = "#1a1a1f"
BG_CARD = "#24242b"
BG_HOVER = "#2e2c38"
ACCENT = "#8f6bff"
ACCENT_SOFT = "#2a2340"
TEXT_MAIN = "#f2f2f7"
TEXT_DIM = "#8d8d99"
BORDER = "#2d2d36"

# Physical 68-key layout: (label, unit_width, matrix_col)
KEY_ROWS = (
    [("Esc", 1, 0), ("1", 1, 1), ("2", 1, 2), ("3", 1, 3), ("4", 1, 4), ("5", 1, 5), ("6", 1, 6), ("7", 1, 7), ("8", 1, 8), ("9", 1, 9), ("0", 1, 10), ("-", 1, 11), ("=", 1, 12), ("Backspace", 2, 13), ("Insert", 1, 14)],
    [("Tab", 1.5, 0), ("Q", 1, 1), ("W", 1, 2), ("E", 1, 3), ("R", 1, 4), ("T", 1, 5), ("Y", 1, 6), ("U", 1, 7), ("I", 1, 8), ("O", 1, 9), ("P", 1, 10), ("[", 1, 11), ("]", 1, 12), ("\\", 1.5, 13), ("Delete", 1, 14)],
    [("Caps", 1.75, 0), ("A", 1, 1), ("S", 1, 2), ("D", 1, 3), ("F", 1, 4), ("G", 1, 5), ("H", 1, 6), ("J", 1, 7), ("K", 1, 8), ("L", 1, 9), (";", 1, 10), ("'", 1, 11), ("Enter", 2.25, 13), ("PgUp", 1, 14)],
    [("L-Shift", 2.25, 0), ("Z", 1, 2), ("X", 1, 3), ("C", 1, 4), ("V", 1, 5), ("B", 1, 6), ("N", 1, 7), ("M", 1, 8), (",", 1, 9), (".", 1, 10), ("/", 1, 11), ("R-Shift", 1.75, 12), ("↑", 1, 13), ("PgDn", 1, 14)],
    [("L-Ctrl", 1.25, 0), ("L-Gui", 1.25, 1), ("L-Alt", 1.25, 2), ("Space", 6.25, 6), ("R-Alt", 1, 9), ("Fn1", 1, 10), ("R-Ctrl", 1, 11), ("←", 1, 12), ("↓", 1, 13), ("→", 1, 14)],
)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
HK_CYCLE = 1  # Ctrl + Alt + M
HK_GUI = 2    # Ctrl + Alt + G
HK_COLOR = 3  # Ctrl + Alt + C

_CLEAR_BUF = np.zeros((TOTAL_SLOTS, 4), dtype=np.uint8)
for _i in range(TOTAL_SLOTS):
    if _i < 120 and (_i % STRIDE) < COLS:
        _CLEAR_BUF[_i] = (0xFF, 0x00, 0xFF, 0x00)
_CLEAR_PAGES = [
    [0x00, 0x05, 0x04, 0x00, p] + _CLEAR_BUF[p * 15 : (p + 1) * 15].flatten().tolist()
    for p in range(9)
]


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "FurycubeM68HERGB"


def _startup_cmd() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --hidden'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else sys.executable
    return f'"{exe}" "{os.path.abspath(__file__)}" --hidden'


def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_startup_enabled(enabled: bool):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if enabled:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, _startup_cmd())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def open_keyboard():
    devs = [d for d in hid.enumerate(VID, PID) if d["interface_number"] == INTERFACE]
    if not devs:
        raise RuntimeError("M68HE not found")
    dev = hid.device()
    dev.open_path(devs[0]["path"])
    dev.write([0x00, 0x05, 0x03] + [0] * 62)
    time.sleep(0.005)
    return dev


def send_grid(dev, grid_bgr: np.ndarray):
    frame = np.zeros((TOTAL_SLOTS, 4), dtype=np.uint8)
    for r in range(ROWS):
        base = (r + 1) * STRIDE
        frame[base : base + COLS, :3] = grid_bgr[r]
        frame[base : base + COLS, 3] = 0xFF
    raw = frame.reshape(9, 60)
    for page in range(9):
        dev.write([0x00, 0x05, 0x04, 0x00, page] + raw[page].tolist())
        time.sleep(0.001)


def send_clear(dev):
    dev.write([0x00, 0x05, 0x03] + [0] * 62)
    time.sleep(0.01)
    for _ in range(2):
        for pkt in _CLEAR_PAGES:
            dev.write(pkt)
            time.sleep(0.004)


def get_loopback_device(pa: pyaudio.PyAudio, source: str = "win"):
    wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
    default_out = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
    loopbacks = list(pa.get_loopback_device_info_generator())

    if source == "fx":
        for dev in loopbacks:
            if "fxsound" in dev["name"].lower():
                return dev
    else:
        if "fxsound" not in default_out["name"].lower():
            for dev in loopbacks:
                if default_out["name"] in dev["name"]:
                    return dev
        for dev in loopbacks:
            if "fxsound" not in dev["name"].lower():
                return dev

    for dev in loopbacks:
        if default_out["name"] in dev["name"]:
            return dev
    return loopbacks[0] if loopbacks else default_out


class AudioTap:
    def __init__(self, source: str = "win"):
        self.pa = pyaudio.PyAudio()
        self.source = source
        self.name = ""
        self.rms = 0.0
        self.active = False
        self.stream = None
        self._open_stream(source)

    def _open_stream(self, source: str):
        spk = get_loopback_device(self.pa, source)
        self.source = source
        self.name = spk["name"]
        self.rms = 0.0
        self.stream = self.pa.open(
            format=pyaudio.paInt16,
            channels=spk["maxInputChannels"],
            rate=int(spk["defaultSampleRate"]),
            frames_per_buffer=512,
            input=True,
            input_device_index=spk["index"],
            stream_callback=self._cb,
        )
        self.stream.start_stream()

    def switch(self, source: str):
        if source == self.source:
            return
        if self.stream:
            self.stream.stop_stream()
            self.stream.close()
            self.stream = None
        self._open_stream(source)

    def _cb(self, in_data, frame_count, time_info, status):
        if self.active and in_data:
            samples = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32768.0
            self.rms = float(np.sqrt(np.mean(samples * samples)))
        return (None, pyaudio.paContinue)

    def close(self):
        try:
            if self.stream:
                self.stream.stop_stream()
                self.stream.close()
        finally:
            self.pa.terminate()


class RGBController:
    def __init__(self, on_status, on_conn, on_frame):
        self.on_status = on_status
        self.on_conn = on_conn
        self.on_frame = on_frame
        self.mode = "music"
        self.audio_source = "win"
        self.sensitivity = 35.0
        self.vibrance = 1.9
        self.music_bgr = COLOR_PRESETS[0][1]
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def set_mode(self, mode: str):
        self.mode = mode
        self._wake.set()

    def set_audio_source(self, source: str):
        self.audio_source = source
        self._wake.set()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run(self):
        interval = 1.0 / FPS
        audio = None
        sct = None

        while not self._stop.is_set():
            dev = None
            try:
                dev = open_keyboard()
                self.on_conn(True)
                if audio is None:
                    audio = AudioTap(self.audio_source)
                if sct is None:
                    sct = mss.MSS()
                mon = sct.monitors[1]

                last_mode = None
                smooth_rms = 0.0
                prev_screen = np.zeros((ROWS, COLS, 3), dtype=np.float32)

                while not self._stop.is_set():
                    mode = self.mode
                    src = self.audio_source
                    self._wake.clear()

                    if src != audio.source:
                        audio.switch(src)
                        if mode == "music":
                            tag = "FxSound" if src == "fx" else "Win"
                            self.on_status(f"Music ({tag}): {audio.name}")

                    if mode != last_mode:
                        if last_mode == "off" and mode in ("music", "screen"):
                            dev.write([0x00, 0x05, 0x03] + [0] * 62)
                        audio.active = mode == "music"
                        if mode == "music":
                            tag = "FxSound" if audio.source == "fx" else "Win"
                            self.on_status(f"Music ({tag}): {audio.name}")
                        elif mode == "screen":
                            self.on_status("Screen Sync: Primary Display")
                        else:
                            send_clear(dev)
                            self.on_frame(np.zeros((ROWS, COLS, 3), dtype=np.uint8))
                            self.on_status("Off (LEDs cleared)")
                        last_mode = mode

                    if mode == "off":
                        self._wake.wait(0.25)
                        continue

                    t0 = time.perf_counter()
                    if mode == "music":
                        rms = audio.rms
                        gain = 0.4 + (self.sensitivity / 100.0) * 6.5
                        norm = 0.0 if rms < 0.004 else min(1.0, (rms - 0.004) * gain)
                        target = norm ** 1.5
                        alpha = 0.85 if target > smooth_rms else 0.35
                        smooth_rms = (1.0 - alpha) * smooth_rms + alpha * target

                        lit = smooth_rms * COLS
                        b0, g0, r0 = self.music_bgr
                        grid = np.zeros((ROWS, COLS, 3), dtype=np.uint8)
                        for c in range(COLS):
                            f = max(0.0, min(1.0, lit - c))
                            grid[:, c] = (int(b0 * f), int(g0 * f), int(r0 * f))
                        send_grid(dev, grid)
                        self.on_frame(grid)

                    elif mode == "screen":
                        try:
                            shot = sct.grab(mon)
                            frame = np.frombuffer(shot.raw, dtype=np.uint8).reshape(
                                shot.height, shot.width, 4
                            )
                            sub = frame[::12, ::12, :3].astype(np.float32)
                            sh, sw, _ = sub.shape
                            ch, cw = max(1, sh // ROWS), max(1, sw // COLS)
                            grid = (
                                sub[: ch * ROWS, : cw * COLS]
                                .reshape(ROWS, ch, COLS, cw, 3)
                                .mean(axis=(1, 3))
                            )
                            grid = np.maximum(0.0, grid - 14.0) * (255.0 / 241.0)
                            lum = grid.mean(axis=2, keepdims=True)
                            grid = np.clip(lum + (grid - lum) * self.vibrance, 0.0, 255.0)
                            prev_screen = 0.15 * prev_screen + 0.85 * grid
                            out = np.clip(prev_screen, 0, 255).astype(np.uint8)
                            send_grid(dev, out)
                            self.on_frame(out)
                        except mss.exception.ScreenShotError:
                            pass

                    dt = time.perf_counter() - t0
                    if dt < interval:
                        self._wake.wait(interval - dt)

            except Exception as exc:
                self.on_conn(False)
                self.on_status(f"Waiting for keyboard... ({exc})")
                self._wake.wait(2.0)
            finally:
                if dev:
                    try:
                        send_clear(dev)
                    except Exception:
                        pass
                    dev.close()

        if audio:
            audio.close()
        if sct:
            sct.close()


class HotkeyListener:
    def __init__(self, on_cycle, on_show_gui, on_cycle_color):
        self.on_cycle = on_cycle
        self.on_show_gui = on_show_gui
        self.on_cycle_color = on_cycle_color
        self._tid = None
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        user32 = ctypes.windll.user32
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        mods = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
        user32.RegisterHotKey(None, HK_CYCLE, mods, ord("M"))
        user32.RegisterHotKey(None, HK_GUI, mods, ord("G"))
        user32.RegisterHotKey(None, HK_COLOR, mods, ord("C"))

        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    if msg.wParam == HK_CYCLE:
                        self.on_cycle()
                    elif msg.wParam == HK_GUI:
                        self.on_show_gui()
                    elif msg.wParam == HK_COLOR:
                        self.on_cycle_color()
        finally:
            user32.UnregisterHotKey(None, HK_CYCLE)
            user32.UnregisterHotKey(None, HK_GUI)
            user32.UnregisterHotKey(None, HK_COLOR)

    def stop(self):
        if self._tid:
            ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)


class PurpleSlider(tk.Canvas):
    """Custom Furycube-style rounded purple slider with white/purple ring thumb."""

    def __init__(self, parent, from_: float, to: float, value: float, step: float, command):
        super().__init__(parent, height=22, bg=BG_PANEL, highlightthickness=0, cursor="hand2")
        self.from_ = float(from_)
        self.to = float(to)
        self.value = float(value)
        self.step = float(step)
        self.command = command
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._on_drag)
        self.bind("<B1-Motion>", self._on_drag)

    def _on_drag(self, event):
        w = max(1, self.winfo_width())
        pad = 9
        ratio = max(0.0, min(1.0, (event.x - pad) / max(1, w - 2 * pad)))
        raw = self.from_ + ratio * (self.to - self.from_)
        snapped = round(raw / self.step) * self.step
        self.value = max(self.from_, min(self.to, snapped))
        self._draw()
        if self.command:
            self.command(self.value)

    def _draw(self):
        self.delete("all")
        w = max(40, self.winfo_width())
        cy = 11
        pad = 9
        ratio = (self.value - self.from_) / max(1e-9, self.to - self.from_)
        tx = pad + ratio * (w - 2 * pad)
        self.create_line(pad, cy, w - pad, cy, fill="#34343c", width=6, capstyle=tk.ROUND)
        if tx > pad:
            self.create_line(pad, cy, tx, cy, fill=ACCENT, width=6, capstyle=tk.ROUND)
        self.create_oval(tx - 7, cy - 7, tx + 7, cy + 7, fill="#ffffff", outline="")
        self.create_oval(tx - 4, cy - 4, tx + 4, cy + 4, fill="#9d7bff", outline="")


class App(tk.Tk):
    def __init__(self, start_hidden: bool = False):
        super().__init__()
        self.title("M68HE RGB Sync")
        self.configure(bg=BG_ROOT)
        self.resizable(True, True)
        self.minsize(860, 455)

        self.mode = "music"
        self.audio_source = "win"
        self.last_active_mode = "music"
        self.color_idx = 0
        self.sens_var = tk.DoubleVar(value=35.0)
        self.vib_var = tk.DoubleVar(value=1.9)
        self.status_var = tk.StringVar(value="Connecting...")
        self.conn_var = tk.StringVar(value="● Connecting")
        self._latest_grid = None
        self._key_rects = []
        self._dot_rings = []

        self._build_ui()
        self._select_color_preset(0)

        self.protocol("WM_DELETE_WINDOW", self.withdraw)
        self.ctrl = RGBController(self._set_status, self._set_conn, self._push_frame)
        self.hotkeys = HotkeyListener(
            on_cycle=lambda: self.after(0, self._cycle_mode),
            on_show_gui=lambda: self.after(0, self._show_gui),
            on_cycle_color=lambda: self.after(0, self._cycle_color),
        )

        if start_hidden:
            self.withdraw()
        self.after(33, self._render_preview_tick)

    def _build_ui(self):
        root = tk.Frame(self, bg=BG_ROOT, padx=12, pady=10)
        root.pack(fill="both", expand=True)

        # --- LEFT SIDEBAR ---
        side = tk.Frame(root, bg=BG_ROOT)
        side.pack(side="left", fill="y", padx=(0, 12))
        tk.Frame(side, bg=BG_ROOT, width=176, height=1).pack()

        tk.Label(side, text="F U R Y C U B E", bg=BG_ROOT, fg=TEXT_MAIN, font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 6))

        dev_row = tk.Frame(side, bg=BG_ROOT)
        dev_row.pack(fill="x", pady=(0, 10))
        tk.Label(dev_row, text="M68HE", bg=BG_ROOT, fg=TEXT_MAIN, font=("Segoe UI", 10, "bold")).pack(side="left")
        self.conn_lbl = tk.Label(dev_row, textvariable=self.conn_var, bg=BG_ROOT, fg=ACCENT, font=("Segoe UI", 8))
        self.conn_lbl.pack(side="left", padx=(6, 0))

        tk.Label(side, text="Keyboard Menu", bg=BG_ROOT, fg=TEXT_DIM, font=("Segoe UI", 8)).pack(anchor="w", pady=(2, 4))

        tk.Button(
            side, text="  Lighting", anchor="w", bg=ACCENT_SOFT, fg=TEXT_MAIN,
            activebackground=ACCENT_SOFT, activeforeground=TEXT_MAIN, relief="flat",
            font=("Segoe UI", 9, "bold"), pady=6, padx=8, bd=0,
            highlightthickness=1, highlightbackground=ACCENT,
        ).pack(fill="x", pady=(0, 8))

        hk_box = tk.Frame(side, bg=BG_PANEL, padx=8, pady=6, highlightthickness=1, highlightbackground=BORDER)
        hk_box.pack(fill="x", pady=(0, 8))
        tk.Label(hk_box, text="Global Hotkeys", bg=BG_PANEL, fg=TEXT_MAIN, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 3))
        for k, desc in (("Ctrl+Alt+M", "Mode"), ("Ctrl+Alt+C", "Color"), ("Ctrl+Alt+G", "Show UI")):
            r = tk.Frame(hk_box, bg=BG_PANEL)
            r.pack(fill="x", pady=1)
            tk.Label(r, text=k, bg=BG_CARD, fg=ACCENT, font=("Consolas", 8), padx=4).pack(side="left")
            tk.Label(r, text=desc, bg=BG_PANEL, fg=TEXT_DIM, font=("Segoe UI", 8)).pack(side="right")

        tk.Frame(side, bg=BG_ROOT).pack(fill="both", expand=True)

        self.startup_var = tk.BooleanVar(value=is_startup_enabled())
        tk.Checkbutton(
            side, text="Start with Windows", variable=self.startup_var,
            command=lambda: set_startup_enabled(self.startup_var.get()),
            bg=BG_ROOT, fg=TEXT_MAIN, selectcolor=BG_CARD,
            activebackground=BG_ROOT, activeforeground=TEXT_MAIN,
            font=("Segoe UI", 8), cursor="hand2", anchor="w",
        ).pack(fill="x", pady=(0, 6))

        tk.Button(
            side, text="Hide to Background", bg=BG_CARD, fg=TEXT_MAIN,
            activebackground=BG_HOVER, activeforeground=TEXT_MAIN, relief="flat",
            font=("Segoe UI", 8), pady=5, cursor="hand2", command=self.withdraw,
        ).pack(fill="x", pady=(0, 5))
        tk.Button(
            side, text="Quit App", bg="#2c1d24", fg="#ff8ca1",
            activebackground="#3d2430", activeforeground="#ffb3c0", relief="flat",
            font=("Segoe UI", 8, "bold"), pady=5, cursor="hand2", command=self._quit_app,
        ).pack(fill="x")

        # --- RIGHT CONTENT ---
        main = tk.Frame(root, bg=BG_ROOT)
        main.pack(side="left", fill="both", expand=True)
        self._kb_unit = 0

        # Keyboard Preview Canvas (responsive on resize/maximize)
        kb_wrap = tk.Frame(main, bg=BG_PANEL, padx=8, pady=8, highlightthickness=1, highlightbackground=BORDER)
        kb_wrap.pack(fill="x", pady=(0, 10))
        self.kb_canvas = tk.Canvas(kb_wrap, width=525, height=162, bg=BG_PANEL, highlightthickness=0)
        self.kb_canvas.pack(anchor="center")
        self._draw_kb(30)
        main.bind("<Configure>", self._on_main_resize)

        # Bottom Control Card (3 Columns, responsive)
        card = tk.Frame(main, bg=BG_PANEL, padx=14, pady=12, highlightthickness=1, highlightbackground=BORDER)
        card.pack(fill="both", expand=True)

        pill_row = tk.Frame(card, bg=BG_PANEL)
        pill_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            pill_row, text="Main Keyboard", bg=ACCENT, fg="#ffffff",
            font=("Segoe UI", 8, "bold"), padx=12, pady=3,
        ).pack()

        cols = tk.Frame(card, bg=BG_PANEL)
        cols.pack(fill="both", expand=True)
        cols.grid_columnconfigure(0, weight=1, minsize=170)
        cols.grid_columnconfigure(2, weight=1, minsize=195)
        cols.grid_columnconfigure(4, weight=1, minsize=195)
        cols.grid_rowconfigure(0, weight=1)

        # Col 1: Custom Color
        c1 = tk.Frame(cols, bg=BG_PANEL)
        c1.grid(row=0, column=0, sticky="nsew")
        tk.Label(c1, text="Custom Color", bg=BG_PANEL, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 6))

        sw_box = tk.Frame(c1, bg=BG_PANEL, height=40)
        sw_box.pack(fill="x", pady=(0, 6))
        sw_box.pack_propagate(False)
        self.swatch = tk.Label(sw_box, bg=COLOR_PRESETS[0][2], relief="flat", highlightthickness=1, highlightbackground=BORDER, cursor="hand2")
        self.swatch.pack(fill="both", expand=True)
        self.swatch.bind("<Button-1>", lambda _e: self._pick_color())

        self.rgb_lbl = tk.Label(c1, text="RGB  110  255  255", bg=BG_CARD, fg=TEXT_MAIN, font=("Consolas", 8), pady=3)
        self.rgb_lbl.pack(fill="x", pady=(0, 3))
        self.hex_lbl = tk.Label(c1, text="HEX  #6EFFFF  (Ice Cyan)", bg=BG_CARD, fg=TEXT_DIM, font=("Consolas", 8), pady=3)
        self.hex_lbl.pack(fill="x", pady=(0, 8))

        tk.Button(
            c1, text="Clear Custom Lighting", bg=ACCENT, fg="#ffffff",
            activebackground="#7a56eb", activeforeground="#ffffff", relief="flat",
            font=("Segoe UI", 8, "bold"), pady=5, cursor="hand2", command=lambda: self._set_mode("off"),
        ).pack(fill="x")

        tk.Frame(cols, bg=ACCENT, width=2).grid(row=0, column=1, sticky="ns", padx=14, pady=4)

        # Col 2: Lighting Mode Tiles
        c2 = tk.Frame(cols, bg=BG_PANEL)
        c2.grid(row=0, column=2, sticky="nsew")
        tk.Label(c2, text="Lighting Mode", bg=BG_PANEL, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 6))

        self.mode_btns = {}
        mode_defs = (
            ("music", "M1  •  Music (Left -> Right)"),
            ("screen", "M2  •  Screen Sync"),
            ("off", "M3  •  Off (Clear LEDs)"),
        )
        for m_key, m_text in mode_defs:
            btn = tk.Button(
                c2, text=m_text, anchor="w", bg=BG_CARD, fg=TEXT_MAIN,
                activebackground=BG_HOVER, activeforeground=TEXT_MAIN, relief="flat",
                font=("Segoe UI", 8), padx=10, pady=7, bd=0, cursor="hand2",
                highlightthickness=1, highlightbackground=BORDER,
                command=lambda m=m_key: self._set_mode(m),
            )
            btn.pack(fill="x", pady=(0, 6))
            self.mode_btns[m_key] = btn

        tk.Label(c2, text="Audio Source", bg=BG_PANEL, fg=TEXT_DIM, font=("Segoe UI", 8)).pack(anchor="w", pady=(2, 3))
        src_row = tk.Frame(c2, bg=BG_PANEL)
        src_row.pack(fill="x", pady=(0, 6))
        self.src_btns = {}
        for s_key, s_lbl in (("win", "Win Default"), ("fx", "FxSound")):
            b = tk.Button(
                src_row, text=s_lbl, bg=BG_CARD, fg=TEXT_MAIN,
                activebackground=BG_HOVER, activeforeground=TEXT_MAIN, relief="flat",
                font=("Segoe UI", 8), pady=4, bd=0, cursor="hand2",
                highlightthickness=1, highlightbackground=BORDER,
                command=lambda s=s_key: self._set_audio_source(s),
            )
            b.pack(side="left", expand=True, fill="x", padx=(0, 3) if s_key == "win" else (3, 0))
            self.src_btns[s_key] = b

        tk.Label(c2, textvariable=self.status_var, bg=BG_PANEL, fg=TEXT_DIM, font=("Segoe UI", 8), wraplength=190, justify="left").pack(anchor="w", pady=(2, 0))

        tk.Frame(cols, bg=ACCENT, width=2).grid(row=0, column=3, sticky="ns", padx=14, pady=4)

        # Col 3: Switch, Sliders & Color Dots
        c3 = tk.Frame(cols, bg=BG_PANEL)
        c3.grid(row=0, column=4, sticky="nsew")

        sw_row = tk.Frame(c3, bg=BG_PANEL)
        sw_row.pack(fill="x", pady=(0, 8))
        tk.Label(sw_row, text="Lighting Switch:", bg=BG_PANEL, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).pack(side="left")
        self.switch_cv = tk.Canvas(sw_row, width=40, height=20, bg=BG_PANEL, highlightthickness=0, cursor="hand2")
        self.switch_cv.pack(side="left", padx=(8, 0))
        self.switch_cv.bind("<Button-1>", lambda _e: self._toggle_switch())

        s1_hdr = tk.Frame(c3, bg=BG_PANEL)
        s1_hdr.pack(fill="x")
        tk.Label(s1_hdr, text="Music Sensitivity", bg=BG_PANEL, fg=TEXT_DIM, font=("Segoe UI", 8)).pack(side="left")
        self.sens_val_lbl = tk.Label(s1_hdr, text="35", bg=BG_CARD, fg=TEXT_MAIN, font=("Consolas", 8), padx=5)
        self.sens_val_lbl.pack(side="right")
        PurpleSlider(c3, 1, 100, 35, 1, self._on_sens).pack(fill="x", pady=(2, 8))

        s2_hdr = tk.Frame(c3, bg=BG_PANEL)
        s2_hdr.pack(fill="x")
        tk.Label(s2_hdr, text="Screen Vibrance", bg=BG_PANEL, fg=TEXT_DIM, font=("Segoe UI", 8)).pack(side="left")
        self.vib_val_lbl = tk.Label(s2_hdr, text="1.9", bg=BG_CARD, fg=TEXT_MAIN, font=("Consolas", 8), padx=5)
        self.vib_val_lbl.pack(side="right")
        PurpleSlider(c3, 1.0, 3.0, 1.9, 0.1, self._on_vib).pack(fill="x", pady=(2, 8))

        tk.Label(c3, text="Color", bg=BG_PANEL, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        dots_cv = tk.Canvas(c3, width=185, height=52, bg=BG_PANEL, highlightthickness=0)
        dots_cv.pack(anchor="w")
        self.dots_cv = dots_cv
        for idx, (_name, _bgr, hex_c) in enumerate(COLOR_PRESETS):
            row_i, col_i = divmod(idx, 4)
            cx = 15 + col_i * 42
            cy = 13 + row_i * 25
            ring = dots_cv.create_oval(cx - 11, cy - 11, cx + 11, cy + 11, outline=BG_PANEL, width=2)
            dot = dots_cv.create_oval(cx - 8, cy - 8, cx + 8, cy + 8, fill=hex_c, outline="")
            dots_cv.tag_bind(dot, "<Button-1>", lambda _e, i=idx: self._select_color_preset(i))
            dots_cv.tag_bind(ring, "<Button-1>", lambda _e, i=idx: self._select_color_preset(i))
            self._dot_rings.append(ring)

        self._refresh_mode_ui()

    def _draw_kb(self, unit: int):
        if unit == self._kb_unit:
            return
        self._kb_unit = unit
        gap = max(3, unit // 10)
        kb_w = 16 * unit + 15 * gap
        kb_h = 5 * unit + 4 * gap
        self.kb_canvas.configure(width=kb_w, height=kb_h)
        self.kb_canvas.delete("all")
        self._key_rects.clear()
        fsize = max(7, unit // 4)
        for r_idx, row in enumerate(KEY_ROWS):
            x = 0.0
            y = r_idx * (unit + gap)
            for label, w_u, col in row:
                kw = w_u * unit + (w_u - 1) * gap
                rect = self.kb_canvas.create_rectangle(
                    x, y, x + kw, y + unit, fill=BG_CARD, outline="#32323c", width=1
                )
                self.kb_canvas.create_text(
                    x + kw / 2, y + unit / 2, text=label, fill=TEXT_MAIN, font=("Segoe UI", fsize)
                )
                self._key_rects.append((r_idx, col, rect))
                x += kw + gap

    def _on_main_resize(self, event):
        unit = max(30, min(64, int((event.width - 30) / 17.5)))
        if abs(unit - self._kb_unit) >= 2:
            self._draw_kb(unit)

    def _refresh_mode_ui(self):
        for m_key, btn in self.mode_btns.items():
            active = self.mode == m_key
            btn.configure(
                bg=ACCENT_SOFT if active else BG_CARD,
                highlightbackground=ACCENT if active else BORDER,
            )
        for s_key, btn in self.src_btns.items():
            active = self.audio_source == s_key
            btn.configure(
                bg=ACCENT_SOFT if active else BG_CARD,
                highlightbackground=ACCENT if active else BORDER,
            )
        self.switch_cv.delete("all")
        on = self.mode != "off"
        self.switch_cv.create_oval(2, 2, 18, 18, fill=ACCENT if on else "#3a3a44", outline="")
        self.switch_cv.create_oval(20, 2, 36, 18, fill=ACCENT if on else "#3a3a44", outline="")
        self.switch_cv.create_rectangle(10, 2, 28, 18, fill=ACCENT if on else "#3a3a44", outline="")
        kx = 21 if on else 4
        self.switch_cv.create_oval(kx, 4, kx + 13, 16, fill="#ffffff", outline="")

    def _select_color_preset(self, idx: int):
        self.color_idx = idx
        name, bgr, hex_c = COLOR_PRESETS[idx]
        if hasattr(self, "ctrl"):
            self.ctrl.music_bgr = bgr
        b, g, r = bgr
        self.swatch.configure(bg=hex_c)
        self.rgb_lbl.configure(text=f"RGB  {r:3d}  {g:3d}  {b:3d}")
        self.hex_lbl.configure(text=f"HEX  {hex_c.upper()}  ({name})")
        for i, ring in enumerate(self._dot_rings):
            self.dots_cv.itemconfigure(ring, outline=ACCENT if i == idx else BG_PANEL)

    def _pick_color(self):
        rgb, hex_c = colorchooser.askcolor(color=self.swatch["bg"], title="Choose Music Color")
        if rgb and hex_c:
            r, g, b = (int(x) for x in rgb)
            self.ctrl.music_bgr = (b, g, r)
            self.swatch.configure(bg=hex_c)
            self.rgb_lbl.configure(text=f"RGB  {r:3d}  {g:3d}  {b:3d}")
            self.hex_lbl.configure(text=f"HEX  {hex_c.upper()}  (Custom)")
            for ring in self._dot_rings:
                self.dots_cv.itemconfigure(ring, outline=BG_PANEL)

    def _set_mode(self, mode: str):
        if mode != "off":
            self.last_active_mode = mode
        self.mode = mode
        self._refresh_mode_ui()
        self.ctrl.set_mode(mode)

    def _set_audio_source(self, source: str):
        self.audio_source = source
        self._refresh_mode_ui()
        self.ctrl.set_audio_source(source)

    def _toggle_switch(self):
        self._set_mode("off" if self.mode != "off" else self.last_active_mode)

    def _cycle_mode(self):
        nxt = MODES[(MODES.index(self.mode) + 1) % len(MODES)] if self.mode in MODES else "music"
        self._set_mode(nxt)

    def _cycle_color(self):
        self._select_color_preset((self.color_idx + 1) % len(COLOR_PRESETS))
        self.status_var.set(f"Color: {COLOR_PRESETS[self.color_idx][0]}")

    def _show_gui(self):
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.after(100, lambda: self.attributes("-topmost", False))
        self.focus_force()

    def _on_sens(self, val):
        v = float(val)
        self.ctrl.sensitivity = v
        self.sens_val_lbl.configure(text=f"{int(v)}")

    def _on_vib(self, val):
        v = float(val)
        self.ctrl.vibrance = v
        self.vib_val_lbl.configure(text=f"{v:.1f}")

    def _set_status(self, text: str):
        self.after(0, self.status_var.set, text)

    def _set_conn(self, ok: bool):
        self.after(
            0,
            lambda: (
                self.conn_var.set("● Connected" if ok else "● Disconnected"),
                self.conn_lbl.configure(fg=ACCENT if ok else "#ff6b81"),
            ),
        )

    def _push_frame(self, grid: np.ndarray):
        self._latest_grid = grid

    def _render_preview_tick(self):
        if self.winfo_viewable() and self._latest_grid is not None:
            grid = self._latest_grid
            self._latest_grid = None
            for r, col, rect in self._key_rects:
                b, g, red = grid[r, col]
                if int(b) + int(g) + int(red) < 12:
                    fill = BG_CARD
                else:
                    fill = f"#{int(red):02x}{int(g):02x}{int(b):02x}"
                self.kb_canvas.itemconfigure(rect, fill=fill)
        self.after(33, self._render_preview_tick)

    def _quit_app(self):
        self.hotkeys.stop()
        self.ctrl.stop()
        self.destroy()


def main():
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "FurycubeM68HERGB_SingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:
        return
    start_hidden = "--hidden" in sys.argv
    App(start_hidden=start_hidden).mainloop()
    ctypes.windll.kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
