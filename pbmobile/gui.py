"""GUI Python (Tkinter) untuk PBMobile Headless.

Halaman: Ringkasan, Jalankan Bot, Akun, Dummy + panel log bawah.
Semua proses lewat WebSocket pbmobile.ch; browser hanya untuk captcha daftar.

Jalankan dari folder repo:
    python -m pbmobile.gui
"""
import math
import queue
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import messagebox, simpledialog, ttk

from . import bot as botmod
from .accounts import AccountStore, ROLE_DUMMY, ROLE_UTAMA, profile_from_acct
from .protocol import AuthError, PMClient, make_device, make_fp, weapon_damage, weapon_item

SITE = "https://pbmobile.ch/"

# daftar map dari pb.js pbmobile.ch
MAPS = [
    "Downtown", "Downtown2", "BurningHall", "Luxville", "Crackdown", "Hospital",
    "Helispot", "Sentrybase", "Uptown", "NPort", "NStation", "BlackPanther",
    "Giran2", "Tutorial", "C_Sandstorm", "Kickpoint", "Outpost", "Breakdown",
    "DSquad", "Metro", "RushHour", "StillRaid", "Provence", "MachuPichu",
    "CargoPort", "TwoTowers", "SafeHouse", "Blowcity", "Stormtube", "SandStorm",
    "Under23", "Junkyard", "Library", "TinyTown", "PumpkinHollow", "Construction",
    "BreedingNest", "Wilderness", "Historic_Site", "DesertCamp", "D_BreakDown",
    "D_Uptown", "DowntownNatal", "Villa", "SecretMansion", "BrokenAlley",
    "WildWestExpress",
]

_T_G = [3, 5, 10, 15, 20, 25, 30]
_T_R = [3, 5, 7]
# mode room dari pb.js: id -> label + default kills/menit/map
ROOM_MODES = {
    "kconf": {"label": "Kill Confirmed", "wins": [30, 50, 65, 80], "win": 50, "times": _T_G, "time": 10, "def": "Construction"},
    "dm": {"label": "Deathmatch", "wins": [60, 80, 100, 120, 140, 160], "win": 100, "times": _T_G, "time": 10, "def": "NPort"},
    "bomb": {"label": "Bomb", "wins": [3, 5, 7, 9], "win": 5, "times": _T_R, "time": 3, "def": "Downtown"},
    "natal": {"label": "Natal (event)", "wins": [50], "win": 50, "times": [10], "time": 10, "def": "DowntownNatal"},
    "dom": {"label": "Dominasi", "wins": [100, 150, 200], "win": 100, "times": _T_G, "time": 10, "def": "Library"},
    "ffa": {"label": "Free For All", "wins": [20, 30, 40, 50], "win": 30, "times": _T_G, "time": 10, "def": "NPort"},
    "gungame": {"label": "Gun Game", "wins": [16], "win": 16, "times": _T_G, "time": 10, "def": "Crackdown"},
    "zombie": {"label": "Infectado", "wins": [3, 5, 7, 9], "win": 5, "times": _T_R, "time": 3, "def": "Downtown"},
    "elim": {"label": "Eliminate", "wins": [3, 5, 7, 9], "win": 5, "times": _T_R, "time": 3, "def": "NPort"},
    "escape": {"label": "Escape", "wins": [100], "win": 100, "times": _T_R, "time": 3, "def": "BreedingNest"},
    "destroy": {"label": "Destroy", "wins": [3, 5, 7, 9], "win": 3, "times": _T_R, "time": 3, "def": "Giran2"},
    "defense": {"label": "Defense", "wins": [3, 5, 7, 9], "win": 3, "times": _T_R, "time": 3, "def": "BlackPanther"},
    "cross": {"label": "Cross-Counter", "wins": [100], "win": 100, "times": _T_G, "time": 10, "def": "NPort"},
    "extort": {"label": "Extortion", "wins": [3, 5, 7, 9], "win": 3, "times": _T_G, "time": 10, "def": "C_Sandstorm"},
    "royale": {"label": "Battle Royale", "wins": [1], "win": 1, "times": [10, 15, 20], "time": 10, "def": "Wilderness"},
}
MODE_LABELS = ["%s — %s" % (mid, ROOM_MODES[mid]["label"]) for mid in ROOM_MODES]


def mode_id(label):
    return str(label or "dm").split(" — ")[0].split(" ")[0].strip()


# nama pangkat dari /static/game/ranks.json pbmobile.ch (index = stats.rank)
RANK_NAMES = [
    "Novato", "Private Rank 1", "Soldado", "Cabo", "Sargento",
    "Terceiro-Sargento 1", "Terceiro-Sargento 2", "Terceiro-Sargento 3",
    "Segundo-Sargento 1", "Segundo-Sargento 2", "Segundo-Sargento 3", "Segundo-Sargento 4",
    "Primeiro-Sargento 1", "Primeiro-Sargento 2", "Primeiro-Sargento 3",
    "Primeiro-Sargento 4", "Primeiro-Sargento 5",
    "Segundo-Tenente 1", "Segundo-Tenente 2", "Segundo-Tenente 3", "Segundo-Tenente 4",
    "Primeiro-Tenente 1", "Primeiro-Tenente 2", "Primeiro-Tenente 3",
    "Primeiro-Tenente 4", "Primeiro-Tenente 5",
    "Capitão 1", "Capitão 2", "Capitão 3", "Capitão 4", "Capitão 5",
    "Captain Rank 2", "Captain Rank 3", "Captain Rank 4",
    "Major Rank 1", "Major Rank 2",
    "Tenente Coronel 1", "Tenente Coronel 2", "Tenente Coronel 3",
    "Tenente Coronel 4", "Tenente Coronel 5",
    "Coronel 1", "Coronel 2", "Coronel 3", "Coronel 4", "Coronel 5",
    "General de Brigada", "General de Divisão", "General de Exército",
    "General", "Herói de Guerra", "Hero", "Beginner", "GM", "MOD", "",
    "Striker", "Hitman", "Destroyer", "Hunter", "Sniper",
]

# palet tema gelap
BG = "#0b0f16"
SIDEBAR = "#0e131c"
PANEL = "#121925"
PANEL_HI = "#182231"
FIELD = "#0c121b"
BORDER = "#1e2a3a"
FG = "#e8eef7"
DIM = "#8190a5"
FAINT = "#4f5d70"
ACCENT = "#4c9aff"
ACCENT_DIM = "#1d3a5f"
GREEN = "#3fb950"
GREEN_DIM = "#1f4d2b"
YELLOW = "#e3b341"
RED = "#f85149"
RED_DIM = "#5a2323"
PURPLE = "#a371f7"

UI_FONT = "TkDefaultFont"
MONO_FONT = "TkFixedFont"


def font(size=10, weight="normal"):
    return (UI_FONT, size, weight)


def mfont(size=9, weight="normal"):
    return (MONO_FONT, size, weight)


# warna per jenis baris log
TAG_COLORS = {
    "->": "#5b8def",     # paket dikirim
    "<-": "#687a91",     # paket diterima
    "!": RED,
    "BOT": "#a9b8cc",
    "KILL": YELLOW,
    "HIT": "#7ee787",
    "OK": GREEN,
    "GUI": "#79c0ff",
    "SYS": "#5f6f84",
    "ERR": RED,
}
TAG_BOLD = ("KILL", "ERR", "OK")
PROTO_TAGS = ("->", "<-")
CATEGORY = {
    "->": "proto", "<-": "proto",
    "HIT": "event", "KILL": "event", "OK": "event",
    "ERR": "error", "!": "error",
    "BOT": "bot", "GUI": "bot", "SYS": "sys",
}

PHASE_STEP = {
    "login": 0, "latihan": 1, "room": 2, "tim": 3, "tunggu": 3,
    "match": 4, "selesai": 6,
}
STEPS = ["Login", "Cek latihan", "Room", "Siap & mulai", "Match", "Selesai"]


def blend(c1, c2, t):
    """Campur dua warna hex (#rrggbb), t=0 -> c1, t=1 -> c2."""
    t = max(0.0, min(1.0, float(t)))
    try:
        a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    except Exception:
        return c1
    return "#%02x%02x%02x" % tuple(
        int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def round_rect_points(x1, y1, x2, y2, r):
    r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    return [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]


def fmt_num(n):
    try:
        return "{:,}".format(int(round(float(n)))).replace(",", ".")
    except Exception:
        return str(n)


def fmt_time(sec):
    try:
        sec = max(0.0, float(sec))
    except Exception:
        sec = 0.0
    m, s = divmod(int(sec), 60)
    return "%02d:%02d" % (m, s)


def rank_label(rank):
    try:
        r = int(rank)
    except Exception:
        return "-"
    name = RANK_NAMES[r] if 0 <= r < len(RANK_NAMES) else ""
    return ("%s · Rank %d" % (name, r)) if name else "Rank %d" % r


def exp_percent(prof):
    if not prof:
        return 0.0
    try:
        base = float(prof.get("base") or 0)
        nxt = float(prof.get("next") or 0)
        exp = float(prof.get("exp") or 0)
    except Exception:
        return 0.0
    if nxt > base:
        return max(0.0, min(100.0, 100.0 * (exp - base) / (nxt - base)))
    return 100.0 if nxt > 0 else 0.0


def short_acct(acct):
    if not acct:
        return "(data akun kosong)"
    stats = acct.get("stats") or {}
    return "%s · %s · EXP %s · gold %s · cash %s · senjata %s" % (
        acct.get("name") or acct.get("login") or "-",
        rank_label(stats.get("rank")), fmt_num(stats.get("exp") or 0),
        fmt_num(acct.get("gold") or 0), fmt_num(acct.get("cash") or 0),
        (acct.get("equip") or {}).get("1") or "-")


# ---------------- widget kustom ----------------
class ProgressBar(tk.Canvas):
    """Progress bar rata dengan animasi halus; value 0..100."""

    def __init__(self, master, height=6, color=ACCENT, **kw):
        super().__init__(master, height=height, bg=PANEL, highlightthickness=0,
                         bd=0, **kw)
        self.color = color
        self._val = 0.0
        self._shown = 0.0
        self._target = 0.0
        self.bind("<Configure>", lambda _e: self._draw())

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = dict(cnf, **kw)
            cnf = None
        if "value" in kw:
            try:
                v = float(kw.pop("value"))
            except Exception:
                v = 0.0
            self._val = max(0.0, min(100.0, v))
            self._target = self._val
        if "color" in kw:
            self.color = kw.pop("color")
        super().configure(cnf, **kw)
        self._draw()

    config = configure

    def __getitem__(self, key):
        if key == "value":
            return self._val
        return super().__getitem__(key)

    def set_value(self, v, animate=True):
        try:
            v = float(v)
        except Exception:
            v = 0.0
        self._val = max(0.0, min(100.0, v))
        self._target = self._val
        if not animate:
            self._shown = self._val
            self._draw()

    def step_anim(self, dt=0.28):
        diff = self._target - self._shown
        if abs(diff) > 0.04:
            self._shown += diff * dt
            self._draw()
        elif self._shown != self._target:
            self._shown = self._target
            self._draw()

    def _draw(self):
        try:
            w = self.winfo_width()
            h = self.winfo_height()
        except Exception:
            return
        if w <= 1:
            return
        self.delete("all")
        r = h / 2.0
        self.create_polygon(round_rect_points(0, 0, w, h, r), smooth=True,
                            fill=BORDER, outline="")
        pct = max(0.0, min(100.0, self._shown))
        if pct > 0:
            fill_w = max(h, w * pct / 100.0) if pct > 0 else h
            fill_w = min(w, fill_w)
            self.create_polygon(round_rect_points(0, 0, fill_w, h, r),
                                smooth=True, fill=self.color, outline="")


class Sparkline(tk.Canvas):
    """Grafik kecil laju hit untuk monitor bot."""

    def __init__(self, master, height=34, color=ACCENT, **kw):
        super().__init__(master, height=height, bg=PANEL, highlightthickness=0,
                         bd=0, **kw)
        self.color = color
        self.samples = []
        self.max_n = 48
        self.bind("<Configure>", lambda _e: self._draw())

    def add(self, v):
        try:
            v = max(0.0, float(v))
        except Exception:
            v = 0.0
        self.samples.append(v)
        if len(self.samples) > self.max_n:
            self.samples = self.samples[-self.max_n:]
        self._draw()

    def clear(self):
        self.samples = []
        self._draw()

    def _draw(self):
        try:
            w = self.winfo_width()
            h = self.winfo_height()
        except Exception:
            return
        if w <= 1:
            return
        self.delete("all")
        for i in (1, 2):
            y = h * i / 3.0
            self.create_line(0, y, w, y, fill=BORDER)
        if len(self.samples) < 2:
            return
        peak = max(1.0, max(self.samples))
        n = len(self.samples)
        pts = []
        for i, v in enumerate(self.samples):
            x = w * i / float(self.max_n - 1)
            y = h - 3 - (h - 8) * min(1.0, v / peak)
            pts.extend((x, y))
        self.create_polygon(pts + [w * (n - 1) / float(self.max_n - 1), h, 0, h],
                            fill=blend(PANEL, self.color, 0.22), outline="")
        self.create_line(pts, fill=self.color, width=2, smooth=True)
        self.create_oval(pts[-2] - 2, pts[-1] - 2, pts[-2] + 2, pts[-1] + 2,
                         fill=self.color, outline="")


class ModeOption(tk.Frame):
    def __init__(self, parent, value, title, desc, var, command):
        super().__init__(parent, bg=FIELD, highlightbackground=BORDER,
                         highlightthickness=1, cursor="hand2")
        self.value = value
        self.var = var
        self.command = command
        self.selected = False
        self.dot = tk.Canvas(self, width=16, height=16, bg=FIELD,
                             highlightthickness=0, bd=0)
        self.dot.grid(row=0, column=0, rowspan=2, padx=(10, 8), pady=8)
        self.t = tk.Label(self, text=title, bg=FIELD, fg=FG,
                          font=font(10, "bold"), anchor="w")
        self.t.grid(row=0, column=1, sticky="w", pady=(6, 0))
        self.d = tk.Label(self, text=desc, bg=FIELD, fg=DIM,
                          font=font(8), anchor="w")
        self.d.grid(row=1, column=1, sticky="w", pady=(0, 6), padx=(0, 8))
        self.columnconfigure(1, weight=1)
        for w in (self, self.dot, self.t, self.d):
            w.bind("<Button-1>", self._pick)
            w.bind("<Enter>", self._hover_on)
            w.bind("<Leave>", self._hover_off)
        self._draw()

    def _pick(self, _e=None):
        self.var.set(self.value)
        self.command()

    def _hover_on(self, _e=None):
        if not self.selected:
            self.configure(highlightbackground=FAINT)

    def _hover_off(self, _e=None):
        self.configure(highlightbackground=ACCENT if self.selected else BORDER)

    def set_state(self, selected):
        self.selected = bool(selected)
        bg = "#122238" if selected else FIELD
        for w in (self, self.dot, self.t, self.d):
            w.configure(bg=bg)
        self.configure(highlightbackground=ACCENT if selected else BORDER)
        self._draw()

    def _draw(self):
        self.dot.delete("all")
        if self.selected:
            self.dot.create_oval(2, 2, 14, 14, outline=ACCENT, width=2)
            self.dot.create_oval(5.5, 5.5, 10.5, 10.5, fill=ACCENT, outline="")
        else:
            self.dot.create_oval(2, 2, 14, 14, outline=FAINT, width=1.5)


class StepList(tk.Frame):
    """Daftar tahap proses akun dengan penanda aktif berdenyut."""

    def __init__(self, parent):
        super().__init__(parent, bg=PANEL)
        self.cvs = []
        self.lbls = []
        self.states = ["pending"] * len(STEPS)
        self.active = -1
        for i, name in enumerate(STEPS):
            cv = tk.Canvas(self, width=22, height=24, bg=PANEL,
                           highlightthickness=0, bd=0)
            cv.grid(row=i, column=0, sticky="w")
            lb = tk.Label(self, text=name, bg=PANEL, fg=FAINT,
                          font=font(9), anchor="w")
            lb.grid(row=i, column=1, sticky="w", padx=(6, 0))
            self.cvs.append(cv)
            self.lbls.append(lb)
        self.columnconfigure(1, weight=1)

    def set_phase(self, phase):
        phase = phase or "login"
        if phase == "selesai":
            self.states = ["done"] * len(STEPS)
            self.active = -1
        else:
            idx = PHASE_STEP.get(phase, 0)
            idx = max(0, min(len(STEPS) - 1, idx))
            self.states = []
            for i in range(len(STEPS)):
                if i < idx:
                    self.states.append("done")
                elif i == idx:
                    self.states.append("active")
                else:
                    self.states.append("pending")
            self.active = idx
        for i, lb in enumerate(self.lbls):
            st = self.states[i]
            if st == "active":
                lb.configure(fg=FG, font=font(9, "bold"))
            elif st == "done":
                lb.configure(fg=DIM, font=font(9))
            else:
                lb.configure(fg=FAINT, font=font(9))
        self.draw(0.5)

    def pulse(self, t):
        if self.active >= 0:
            self._draw_row(self.active, t)

    def draw(self, t=0.5):
        for i in range(len(self.cvs)):
            self._draw_row(i, t)

    def _draw_row(self, i, pulse):
        cv = self.cvs[i]
        cv.delete("all")
        st = self.states[i]
        if st == "done":
            cv.create_line(11, 0, 11, 24, fill=GREEN_DIM, width=2)
            cv.create_oval(6, 8, 16, 18, fill=GREEN, outline="")
            cv.create_line(8.5, 13, 10.5, 15.4, fill=BG, width=1.6)
            cv.create_line(10.5, 15.4, 13.8, 10.8, fill=BG, width=1.6)
        elif st == "active":
            cv.create_line(11, 0, 11, 12, fill=GREEN_DIM, width=2)
            cv.create_line(11, 12, 11, 24, fill=BORDER, width=2)
            ring = blend("#23466f", ACCENT, pulse)
            cv.create_oval(5, 7, 17, 19, outline=ring, width=2)
            cv.create_oval(9, 11, 13, 15, fill=ACCENT, outline="")
        else:
            cv.create_line(11, 0, 11, 24, fill=BORDER, width=2)
            cv.create_oval(7, 9, 15, 17, fill=PANEL, outline=BORDER, width=1.5)


class ScrollPage(tk.Frame):
    """Halaman dengan scroll vertikal; isi ditaruh di `body`."""

    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self.vs = ttk.Scrollbar(self, orient="vertical",
                                command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vs.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self._scroll_shown = False
        self.body = tk.Frame(self.canvas, bg=BG)
        self.win = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _e: self._refresh())
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", lambda _e: self._wheel(True))
        self.canvas.bind("<Leave>", lambda _e: self._wheel(False))
        self._wheel_on = False

    def _refresh(self):
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        except Exception:
            pass
        self._auto_scrollbar()

    def _on_canvas(self, ev):
        try:
            self.canvas.itemconfigure(self.win, width=ev.width)
        except Exception:
            pass
        self._auto_scrollbar()

    def _auto_scrollbar(self):
        try:
            need = self.body.winfo_reqheight() > self.canvas.winfo_height() + 1
        except Exception:
            need = False
        if need and not self._scroll_shown:
            self.vs.pack(side="right", fill="y")
            self._scroll_shown = True
        elif not need and self._scroll_shown:
            self.vs.pack_forget()
            self._scroll_shown = False
            try:
                self.canvas.yview_moveto(0)
            except Exception:
                pass

    def _wheel(self, on):
        if on == self._wheel_on:
            return
        self._wheel_on = on
        if on:
            self.bind_all("<MouseWheel>", self._on_wheel)
            self.bind_all("<Button-4>", self._on_wheel)
            self.bind_all("<Button-5>", self._on_wheel)
        else:
            self.unbind_all("<MouseWheel>")
            self.unbind_all("<Button-4>")
            self.unbind_all("<Button-5>")

    def _on_wheel(self, ev):
        try:
            if getattr(ev, "num", None) == 4:
                self.canvas.yview_scroll(-2, "units")
            elif getattr(ev, "num", None) == 5:
                self.canvas.yview_scroll(2, "units")
            else:
                delta = -1 if ev.delta > 0 else 1
                self.canvas.yview_scroll(delta * 2, "units")
        except Exception:
            pass


class ParticipantRow(tk.Frame):
    def __init__(self, parent, user, role, color):
        super().__init__(parent, bg=PANEL)
        self.user = user
        self.color = color
        self.dot = tk.Canvas(self, width=10, height=10, bg=PANEL,
                             highlightthickness=0, bd=0)
        self.dot.grid(row=0, column=0, padx=(0, 7))
        self.name = tk.Label(self, text=user, bg=PANEL, fg=FG,
                             font=mfont(9), anchor="w")
        self.name.grid(row=0, column=1, sticky="w")
        self.badge = tk.Label(self, text=role, bg=PANEL, fg=color,
                              font=font(8, "bold"), anchor="e")
        self.badge.grid(row=0, column=2, sticky="e", padx=(8, 0))
        self.columnconfigure(1, weight=1)
        self._draw(False)

    def _draw(self, active):
        bg = PANEL_HI if active else PANEL
        for w in (self, self.dot, self.name, self.badge):
            w.configure(bg=bg)
        self.dot.delete("all")
        self.dot.create_oval(1, 1, 9, 9, fill=self.color if active else BORDER,
                             outline="")

    def set_active(self, active):
        self._draw(active)


def make_button(parent, text, command, kind="secondary", small=False):
    """Tombol datar (tanpa emoji) dengan efek hover."""
    palettes = {
        "primary": (ACCENT, "#ffffff", "#6aacff"),
        "secondary": (PANEL_HI, FG, "#223044"),
        "ghost": (PANEL, DIM, PANEL_HI),
        "danger": ("#331b1e", "#ff9d97", "#452427"),
    }
    bg, fg, hover = palettes.get(kind, palettes["secondary"])
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                  activebackground=hover, activeforeground=fg,
                  disabledforeground=FAINT, relief="flat", bd=0,
                  highlightthickness=0, cursor="hand2",
                  font=font(9, "bold") if kind in ("primary", "danger") else font(9),
                  padx=9 if small else 14, pady=4 if small else 7)
    b._hover_bg = hover
    b._base_bg = bg

    def on_enter(_e):
        if str(b["state"]) != "disabled":
            b.configure(bg=hover)

    def on_leave(_e):
        b.configure(bg=b._base_bg)

    b.bind("<Enter>", on_enter)
    b.bind("<Leave>", on_leave)
    return b


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self._init_fonts()
        self.title("PBMobile — Headless Client")
        self.geometry("1180x860")
        self.minsize(1040, 720)
        self.configure(bg=BG)
        self.store = AccountStore()
        self.q = queue.Queue()
        self.busy = False
        self.bot_running = False
        self.bot_thread = None
        self.stop_event = threading.Event()
        self.stats = {}
        self.profiles = {}
        self.session = {
            "running": False, "started": 0.0, "phase": "idle",
            "account": "", "shots": 0, "kills": 0, "exp": 0,
            "exp_gain": 0, "total": 0.0, "remaining": 0.0,
        }
        self._target = {
            "hits": 0.0, "kills": 0.0, "exp_total": 0.0, "exp_gain": 0.0,
            "bots": 0.0, "remaining": 0.0, "total": 0.0,
        }
        self._shown = dict(self._target)
        self._label_text = {}
        self._hours = 0
        self._bars = []
        self._participants = {}
        self._active_participant = None
        self._state_kind = "idle"
        self._state_text = "Siap"
        self._pulse = 0.0
        self._spin_angle = 0.0
        self._last_spark_time = 0.0
        self._last_hits_for_spark = 0
        self._log_expanded = False
        self._log_entries = []
        self._build_style()
        self._build_shell()
        self.refresh_accounts()
        self._show_page("overview")
        self.after(80, self._pump)
        self.after(50, self._tick)
        self._set_status("Data akun: %s" % self.store.path)

    # ---------------- font & style ----------------
    def _init_fonts(self):
        global UI_FONT, MONO_FONT
        try:
            fams = set(tkfont.families(self))
        except Exception:
            fams = set()
        for cand in ("Inter", "Segoe UI", "SF Pro Text", "Helvetica Neue",
                     "Ubuntu", "Cantarell", "DejaVu Sans", "Noto Sans"):
            if cand in fams:
                UI_FONT = cand
                break
        else:
            UI_FONT = "TkDefaultFont"
        for cand in ("JetBrains Mono", "Cascadia Mono", "Consolas", "Menlo",
                     "DejaVu Sans Mono", "Liberation Mono"):
            if cand in fams:
                MONO_FONT = cand
                break
        else:
            MONO_FONT = "TkFixedFont"

    def _build_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(".", background=BG, foreground=FG, fieldbackground=FIELD,
                     bordercolor=BORDER, darkcolor=BG, lightcolor=BG,
                     font=font(10))
        st.configure("TEntry", fieldbackground=FIELD, foreground=FG,
                     insertcolor=FG, bordercolor=BORDER, lightcolor=FIELD,
                     darkcolor=FIELD, padding=(6, 5), relief="flat")
        st.map("TEntry", bordercolor=[("focus", ACCENT)],
               lightcolor=[("focus", FIELD)], darkcolor=[("focus", FIELD)])
        st.configure("TSpinbox", fieldbackground=FIELD, foreground=FG,
                     insertcolor=FG, arrowcolor=DIM, bordercolor=BORDER,
                     lightcolor=FIELD, darkcolor=FIELD, padding=(5, 4))
        st.map("TSpinbox", bordercolor=[("focus", ACCENT)])
        st.configure("TCombobox", fieldbackground=FIELD, foreground=FG,
                     background=PANEL_HI, arrowcolor=DIM, bordercolor=BORDER,
                     lightcolor=FIELD, darkcolor=FIELD, padding=(6, 4))
        st.map("TCombobox",
               fieldbackground=[("readonly", FIELD), ("disabled", PANEL)],
               foreground=[("readonly", FG), ("disabled", FAINT)],
               bordercolor=[("focus", ACCENT)])
        st.configure("Card.TCheckbutton", background=PANEL, foreground=FG,
                     focuscolor=PANEL, font=font(9))
        st.map("Card.TCheckbutton", background=[("active", PANEL)],
               foreground=[("disabled", FAINT)])
        st.configure("Card.TRadiobutton", background=PANEL, foreground=FG,
                     focuscolor=PANEL, font=font(9))
        st.map("Card.TRadiobutton", background=[("active", PANEL)])
        st.configure("Accounts.Treeview", background=PANEL,
                     fieldbackground=PANEL, foreground=FG, rowheight=30,
                     borderwidth=0, font=font(10))
        st.configure("Accounts.Treeview.Heading", background=PANEL,
                     foreground=DIM, font=font(8, "bold"), relief="flat",
                     padding=(8, 6))
        st.map("Accounts.Treeview",
               background=[("selected", ACCENT_DIM)],
               foreground=[("selected", FG)])
        st.configure("Vertical.TScrollbar", background=BORDER,
                     troughcolor=PANEL, bordercolor=PANEL, arrowcolor=DIM,
                     gripcount=0)
        st.map("Vertical.TScrollbar", background=[("active", FAINT)])
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT_DIM)
        self.option_add("*TCombobox*Listbox.selectForeground", FG)
        self.option_add("*TCombobox*Listbox.font", font(9))

    # ---------------- kerangka ----------------
    def _build_shell(self):
        self.grid_columnconfigure(0, minsize=196)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        side = tk.Frame(self, bg=SIDEBAR, width=196)
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)

        brand = tk.Frame(side, bg=SIDEBAR)
        brand.pack(fill="x", padx=16, pady=(18, 16))
        logo = tk.Canvas(brand, width=30, height=30, bg=SIDEBAR,
                         highlightthickness=0, bd=0)
        logo.pack(side="left")
        logo.create_polygon(round_rect_points(1, 1, 29, 29, 8), smooth=True,
                            fill=ACCENT, outline="")
        logo.create_text(15, 15, text="PB", fill="#ffffff", font=font(9, "bold"))
        bt = tk.Frame(brand, bg=SIDEBAR)
        bt.pack(side="left", padx=(10, 0))
        tk.Label(bt, text="PBMobile", bg=SIDEBAR, fg=FG,
                 font=font(11, "bold")).pack(anchor="w")
        tk.Label(bt, text="Headless client", bg=SIDEBAR, fg=FAINT,
                 font=font(8)).pack(anchor="w")

        tk.Label(side, text="MENU", bg=SIDEBAR, fg=FAINT,
                 font=font(8, "bold")).pack(anchor="w", padx=18, pady=(8, 6))
        self.nav = {}
        for key, text in (("overview", "Ringkasan"), ("bot", "Jalankan Bot"),
                          ("accounts", "Akun"), ("dummy", "Akun Dummy")):
            self.nav[key] = self._nav_item(side, key, text)

        bottom = tk.Frame(side, bg=SIDEBAR)
        bottom.pack(side="bottom", fill="x", padx=16, pady=14)
        tk.Label(bottom, text="server", bg=SIDEBAR, fg=FAINT,
                 font=font(8, "bold")).pack(anchor="w")
        tk.Label(bottom, text="pbmobile.ch", bg=SIDEBAR, fg=DIM,
                 font=mfont(9)).pack(anchor="w", pady=(1, 8))
        self.lbl_status = tk.Label(bottom, text="", bg=SIDEBAR, fg=FAINT,
                                   font=font(8), wraplength=164,
                                   justify="left", anchor="w")
        self.lbl_status.pack(fill="x", pady=(0, 8))
        make_button(bottom, "Buka situs", lambda: webbrowser.open(SITE),
                    kind="ghost", small=True).pack(anchor="w")

        main = tk.Frame(self, bg=BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        head = tk.Frame(main, bg=BG)
        head.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 10))
        hl = tk.Frame(head, bg=BG)
        hl.pack(side="left")
        self.lbl_page_title = tk.Label(hl, text="Ringkasan", bg=BG, fg=FG,
                                       font=font(16, "bold"))
        self.lbl_page_title.pack(anchor="w")
        self.lbl_page_sub = tk.Label(hl, text="", bg=BG, fg=DIM, font=font(9))
        self.lbl_page_sub.pack(anchor="w", pady=(2, 0))
        hr = tk.Frame(head, bg=BG)
        hr.pack(side="right")
        self.spin_arc = tk.Canvas(hr, width=18, height=18, bg=BG,
                                  highlightthickness=0, bd=0)
        self.spin_arc.pack(side="right", padx=(10, 0))
        self.dot_status = tk.Canvas(hr, width=12, height=12, bg=BG,
                                    highlightthickness=0, bd=0)
        self.dot_status.pack(side="right", padx=(8, 0))
        self.lbl_state = tk.Label(hr, text="Siap", bg=BG, fg=DIM,
                                  font=font(9, "bold"))
        self.lbl_state.pack(side="right")

        self.content = tk.Frame(main, bg=BG)
        self.content.grid(row=1, column=0, sticky="nsew", padx=20)
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)
        self.pages = {}
        for key, builder in (("overview", self._build_overview_page),
                             ("bot", self._build_bot_page),
                             ("accounts", self._build_accounts_page),
                             ("dummy", self._build_dummy_page)):
            page = ScrollPage(self.content)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = page
            builder(page.body)

        self._build_log_panel(main)
        self._build_style_state()

    def _build_style_state(self):
        self._draw_dot(FAINT)
        self._draw_spinner(0.0, BORDER)

    def _nav_item(self, parent, key, text):
        item = tk.Frame(parent, bg=SIDEBAR, cursor="hand2")
        item.pack(fill="x", pady=1)
        bar = tk.Frame(item, width=3, bg=SIDEBAR)
        bar.pack(side="left", fill="y")
        lb = tk.Label(item, text=text, bg=SIDEBAR, fg=DIM, font=font(10),
                      anchor="w", padx=14, pady=8)
        lb.pack(side="left", fill="x", expand=True)
        for w in (item, bar, lb):
            w.bind("<Button-1>", lambda _e, k=key: self._show_page(k))
            w.bind("<Enter>", lambda _e, k=key: self._nav_hover(k, True))
            w.bind("<Leave>", lambda _e, k=key: self._nav_hover(k, False))
        return {"frame": item, "bar": bar, "label": lb}

    def _nav_hover(self, key, on):
        if key == getattr(self, "_page", None):
            return
        it = self.nav[key]
        bg = PANEL if on else SIDEBAR
        it["frame"].configure(bg=bg)
        it["label"].configure(bg=bg, fg=FG if on else DIM)

    def _show_page(self, key):
        self._page = key
        titles = {
            "overview": ("Ringkasan", "Status akun dan sesi bot"),
            "bot": ("Jalankan Bot", "Konfigurasi mode dan monitor sesi"),
            "accounts": ("Akun", "Login, detail akun, dan peran"),
            "dummy": ("Akun Dummy", "Buat dan daftarkan akun dummy"),
        }
        title, sub = titles.get(key, ("", ""))
        self.lbl_page_title.configure(text=title)
        self.lbl_page_sub.configure(text=sub)
        for k, it in self.nav.items():
            active = (k == key)
            bg = PANEL_HI if active else SIDEBAR
            it["frame"].configure(bg=bg)
            it["bar"].configure(bg=ACCENT if active else SIDEBAR)
            it["label"].configure(bg=bg, fg=FG if active else DIM,
                                  font=font(10, "bold") if active else font(10))
        self.pages[key].tkraise()

    def _card(self, parent, title=None, sub=None):
        outer = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER,
                         highlightthickness=1, bd=0)
        inner = tk.Frame(outer, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=14, pady=12)
        if title:
            hd = tk.Frame(inner, bg=PANEL)
            hd.pack(fill="x", pady=(0, 10))
            tk.Label(hd, text=title, bg=PANEL, fg=FG,
                     font=font(11, "bold")).pack(side="left")
            if sub:
                tk.Label(hd, text=sub, bg=PANEL, fg=FAINT,
                         font=font(9)).pack(side="left", padx=(8, 0), pady=(2, 0))
        return outer, inner

    def _bar(self, parent, height=6, color=ACCENT):
        b = ProgressBar(parent, height=height, color=color)
        self._bars.append(b)
        return b

    def _metric_tile(self, parent, title, color=FG, bg=PANEL_HI):
        f = tk.Frame(parent, bg=bg, highlightbackground=BORDER,
                     highlightthickness=1)
        tk.Label(f, text=title, bg=bg, fg=DIM,
                 font=font(8, "bold")).pack(anchor="w", padx=10, pady=(8, 0))
        val = tk.Label(f, text="0", bg=bg, fg=color, font=font(19, "bold"))
        val.pack(anchor="w", padx=10)
        sub = tk.Label(f, text="", bg=bg, fg=FAINT, font=font(8))
        sub.pack(anchor="w", padx=10, pady=(0, 8))
        return f, val, sub

    def _bind_tree(self, widget, fn):
        try:
            widget.configure(cursor="hand2")
        except Exception:
            pass
        widget.bind("<Button-1>", lambda _e: fn())
        for ch in widget.winfo_children():
            self._bind_tree(ch, fn)

    # ---------------- halaman: Ringkasan ----------------
    def _build_overview_page(self, f):
        f.grid_columnconfigure(0, weight=1, uniform="ov")
        f.grid_columnconfigure(1, weight=1, uniform="ov")
        f.grid_columnconfigure(2, weight=1, uniform="ov")
        f.grid_rowconfigure(1, weight=1)
        f.grid_rowconfigure(2, weight=1)

        # akun utama
        card, inner = self._card(f, "Akun utama")
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 8))
        self.ov_main_name = tk.Label(inner, text="Belum ada akun utama", bg=PANEL,
                                     fg=FG, font=font(13, "bold"), anchor="w")
        self.ov_main_name.pack(fill="x")
        self.ov_main_sub = tk.Label(inner, text="-", bg=PANEL, fg=DIM,
                                    font=font(9), anchor="w")
        self.ov_main_sub.pack(fill="x", pady=(2, 10))
        self.ov_main_rank = tk.Label(inner, text="-", bg=PANEL, fg=ACCENT,
                                     font=font(9, "bold"), anchor="w")
        self.ov_main_rank.pack(fill="x")
        self.ov_main_bar = self._bar(inner, height=6)
        self.ov_main_bar.pack(fill="x", pady=(6, 4))
        self.ov_main_exp = tk.Label(inner, text="EXP 0 (0%)", bg=PANEL, fg=DIM,
                                    font=font(9), anchor="w")
        self.ov_main_exp.pack(fill="x")
        row = tk.Frame(inner, bg=PANEL)
        row.pack(fill="x", pady=(10, 0))
        self.ov_main_gold = tk.Label(row, text="Gold 0", bg=PANEL, fg=DIM,
                                     font=font(8))
        self.ov_main_gold.pack(side="left")
        self.ov_main_cash = tk.Label(row, text="Cash 0", bg=PANEL, fg=DIM,
                                     font=font(8))
        self.ov_main_cash.pack(side="left", padx=(12, 0))
        self.ov_main_weapon = tk.Label(row, text="Senjata -", bg=PANEL, fg=DIM,
                                       font=font(8))
        self.ov_main_weapon.pack(side="right")
        self._bind_tree(card, lambda: self._show_page("accounts"))

        # akun dummy
        card, inner = self._card(f, "Akun dummy")
        card.grid(row=0, column=1, sticky="nsew", padx=4, pady=(0, 8))
        self.ov_dummy_big = tk.Label(inner, text="0 / 0", bg=PANEL, fg=FG,
                                     font=font(19, "bold"), anchor="w")
        self.ov_dummy_big.pack(fill="x")
        tk.Label(inner, text="terdaftar / total", bg=PANEL, fg=DIM,
                 font=font(9), anchor="w").pack(fill="x", pady=(0, 10))
        self.ov_dummy_bar = self._bar(inner, height=6, color=GREEN)
        self.ov_dummy_bar.pack(fill="x", pady=(0, 6))
        self.ov_dummy_hint = tk.Label(inner, text="0 belum terdaftar", bg=PANEL,
                                      fg=FAINT, font=font(9), anchor="w")
        self.ov_dummy_hint.pack(fill="x")
        self._bind_tree(card, lambda: self._show_page("dummy"))

        # sesi bot
        card, inner = self._card(f, "Sesi bot")
        card.grid(row=0, column=2, sticky="nsew", padx=(8, 0), pady=(0, 8))
        self.ov_sess_state = tk.Label(inner, text="Siap", bg=PANEL, fg=FG,
                                      font=font(13, "bold"), anchor="w")
        self.ov_sess_state.pack(fill="x")
        self.ov_sess_time = tk.Label(inner, text="00:00", bg=PANEL, fg=FG,
                                     font=mfont(19, "bold"), anchor="w")
        self.ov_sess_time.pack(fill="x", pady=(2, 6))
        self.ov_sess_metrics = tk.Label(inner, text="Hit 0 · Kill 0 · EXP +0",
                                        bg=PANEL, fg=DIM, font=font(9), anchor="w")
        self.ov_sess_metrics.pack(fill="x")
        self.ov_sess_account = tk.Label(inner, text="Belum ada sesi", bg=PANEL,
                                        fg=FAINT, font=font(8), anchor="w")
        self.ov_sess_account.pack(fill="x", pady=(6, 0))
        self._bind_tree(card, lambda: self._show_page("bot"))

        # aktivitas
        card, inner = self._card(f, "Aktivitas terakhir")
        card.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=(0, 8),
                  pady=(0, 8))
        self.activity_box = tk.Text(inner, height=9, bg=PANEL, fg=FG,
                                    relief="flat", bd=0, highlightthickness=0,
                                    wrap="word", font=mfont(9), cursor="arrow")
        self.activity_box.pack(fill="both", expand=True)
        self.activity_box.configure(state="disabled")
        self.activity_box.tag_configure("time", foreground=FAINT)
        self.activity_box.tag_configure("info", foreground=DIM)
        self.activity_box.tag_configure("ok", foreground=GREEN)
        self.activity_box.tag_configure("err", foreground=RED)
        self.activity_box.tag_configure("kill", foreground=YELLOW)

        # aksi cepat
        card, inner = self._card(f, "Aksi cepat")
        card.grid(row=1, column=2, sticky="nsew", padx=(0, 0), pady=(0, 8))
        tk.Label(inner, text="Pilih preset, lalu jalankan di halaman Bot.",
                 bg=PANEL, fg=FAINT, font=font(8), anchor="w",
                 justify="left", wraplength=250).pack(fill="x", pady=(0, 10))
        for text, fn in (("GB 1v1", self.preset_gb),
                         ("GB 4v4", self.preset_gb44),
                         ("Room AI 60s", self.preset_ai),
                         ("Room publik", self.preset_public),
                         ("Latihan akun", self.preset_training)):
            make_button(inner, text, lambda f=fn: self._quick_preset(f),
                        kind="secondary", small=True).pack(fill="x", pady=2)
        make_button(inner, "Buka halaman Bot",
                    lambda: self._show_page("bot"),
                    kind="primary", small=True).pack(fill="x", pady=(10, 0))

    def _quick_preset(self, fn):
        fn()
        self._show_page("bot")

    # ---------------- halaman: Jalankan Bot ----------------
    def _build_bot_page(self, f):
        f.grid_columnconfigure(0, weight=1, uniform="bot")
        f.grid_columnconfigure(1, weight=1, uniform="bot")
        f.grid_rowconfigure(0, weight=1)

        left = tk.Frame(f, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = tk.Frame(f, bg=BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        # --- akun ---
        card, inner = self._card(left, "Akun")
        card.pack(fill="x")
        grid = tk.Frame(inner, bg=PANEL)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)
        self.var_bot_account = tk.StringVar(value="(ketik manual)")
        tk.Label(grid, text="Pilih akun", bg=PANEL, fg=DIM,
                 font=font(8)).grid(row=0, column=0, columnspan=4, sticky="w")
        self.cmb_bot_account = ttk.Combobox(grid, textvariable=self.var_bot_account,
                                            state="readonly", width=38)
        self.cmb_bot_account.grid(row=1, column=0, columnspan=4, sticky="ew",
                                  pady=(2, 8))
        self.cmb_bot_account.bind("<<ComboboxSelected>>", self._on_pick_bot_account)
        tk.Label(grid, text="ID", bg=PANEL, fg=DIM,
                 font=font(8)).grid(row=2, column=0, sticky="w")
        tk.Label(grid, text="Password", bg=PANEL, fg=DIM,
                 font=font(8)).grid(row=2, column=1, sticky="w", padx=(8, 0))
        tk.Label(grid, text="Nick (opsional)", bg=PANEL, fg=DIM,
                 font=font(8)).grid(row=2, column=2, columnspan=2, sticky="w",
                                    padx=(8, 0))
        self.ent_bot_user = ttk.Entry(grid, width=14)
        self.ent_bot_user.grid(row=3, column=0, sticky="ew", pady=(2, 0))
        self.ent_bot_pass = ttk.Entry(grid, width=14, show="*")
        self.ent_bot_pass.grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=(2, 0))
        self.ent_bot_nick = ttk.Entry(grid, width=14)
        self.ent_bot_nick.grid(row=3, column=2, columnspan=2, sticky="ew",
                               padx=(8, 0), pady=(2, 0))

        # --- mode ---
        card, inner = self._card(left, "Mode bot")
        card.pack(fill="x", pady=(8, 0))
        self.var_bot_mode = tk.StringVar(value="ai")
        self._mode_options = {}
        for val, title, desc in (
            ("gb", "GB", "Farm EXP di room terkunci dengan akun dummy"),
            ("ai", "Room AI", "Lawan bot di room sendiri"),
            ("auto", "Room publik", "Masuk room publik yang sedang menunggu"),
            ("room", "Room tertentu", "Masuk ke ID room tertentu"),
            ("training", "Latihan akun", "Buka gerbang latihan akun baru"),
        ):
            opt = ModeOption(inner, val, title, desc, self.var_bot_mode,
                             self._update_bot_mode)
            opt.pack(fill="x", pady=2)
            self._mode_options[val] = opt
        roomrow = tk.Frame(inner, bg=PANEL)
        roomrow.pack(fill="x", pady=(6, 0))
        tk.Label(roomrow, text="ID room", bg=PANEL, fg=DIM,
                 font=font(8)).pack(side="left")
        self.ent_bot_room = ttk.Entry(roomrow, width=16)
        self.ent_bot_room.pack(side="left", padx=(8, 0))

        # --- parameter ---
        card, inner = self._card(left, "Parameter")
        card.pack(fill="x", pady=(8, 0))
        pf = tk.Frame(inner, bg=PANEL)
        pf.pack(fill="x")
        for c in range(4):
            pf.columnconfigure(c, weight=1)
        self.var_ai = tk.StringVar(value="4")
        self.var_seconds = tk.StringVar(value="60")
        self.var_delay = tk.StringVar(value="0.08")
        self.var_range = tk.StringVar(value="80")
        self.var_dmg = tk.StringVar(value="")
        self.var_kills = tk.StringVar(value="20")
        self.var_minutes = tk.StringVar(value="10")
        self.var_map = tk.StringVar(value="Construction")
        self.var_room_mode = tk.StringVar(value=MODE_LABELS[0])
        self.var_head = tk.BooleanVar(value=False)
        self.var_gb_enemies = tk.StringVar(value="1")
        self.var_gb_teammates = tk.StringVar(value="0")

        def cell(label, widget, r, c, pad=0):
            tk.Label(pf, text=label, bg=PANEL, fg=DIM,
                     font=font(8)).grid(row=r, column=c, sticky="w",
                                        padx=(pad, 6), pady=(0, 2))
            widget.grid(row=r + 1, column=c, sticky="ew", padx=(pad, 6), pady=(0, 8))

        self.sp_ai = ttk.Spinbox(pf, from_=1, to=8, width=6,
                                 textvariable=self.var_ai)
        cell("Jumlah bot", self.sp_ai, 0, 0)
        self.sp_seconds = ttk.Spinbox(pf, from_=10, to=900, increment=10,
                                      width=6, textvariable=self.var_seconds)
        cell("Lama (detik)", self.sp_seconds, 0, 1)
        self.ent_dmg = ttk.Entry(pf, width=8, textvariable=self.var_dmg)
        cell("Damage (auto)", self.ent_dmg, 0, 2)
        self.ent_delay = ttk.Entry(pf, width=8, textvariable=self.var_delay)
        cell("Jeda hit (dtk)", self.ent_delay, 0, 3)

        self.ent_range = ttk.Entry(pf, width=8, textvariable=self.var_range)
        cell("Jarak maks (m)", self.ent_range, 2, 0)
        self.sp_kills = ttk.Spinbox(pf, from_=10, to=200, increment=10,
                                    width=6, textvariable=self.var_kills)
        cell("Kills", self.sp_kills, 2, 1)
        self.sp_minutes = ttk.Spinbox(pf, from_=1, to=20, width=6,
                                      textvariable=self.var_minutes)
        cell("Menit match", self.sp_minutes, 2, 2)
        self.cmb_map = ttk.Combobox(pf, values=MAPS, textvariable=self.var_map,
                                    state="readonly", width=12)
        cell("Map", self.cmb_map, 2, 3)

        self.cmb_room_mode = ttk.Combobox(pf, values=MODE_LABELS,
                                          textvariable=self.var_room_mode,
                                          state="readonly", width=14)
        cell("Mode room", self.cmb_room_mode, 4, 0)
        self.cmb_room_mode.bind("<<ComboboxSelected>>", self._on_room_mode_change)
        self.sp_gb_enemies = ttk.Spinbox(pf, from_=1, to=8, width=6,
                                         textvariable=self.var_gb_enemies)
        cell("Dummy musuh", self.sp_gb_enemies, 4, 1)
        self.sp_gb_teammates = ttk.Spinbox(pf, from_=0, to=7, width=6,
                                           textvariable=self.var_gb_teammates)
        cell("Dummy teman", self.sp_gb_teammates, 4, 2)
        self.chk_head = ttk.Checkbutton(pf, text="Sisipkan headshot",
                                        variable=self.var_head,
                                        style="Card.TCheckbutton")
        self.chk_head.grid(row=5, column=3, sticky="w", pady=(10, 0))

        # --- aksi ---
        act = tk.Frame(left, bg=BG)
        act.pack(fill="x", pady=(10, 0))
        self.btn_run = make_button(act, "Jalankan Bot", self.on_run_bot,
                                   kind="primary")
        self.btn_run.pack(side="left")
        self.btn_stop = make_button(act, "Stop", self.on_stop_bot,
                                    kind="danger")
        self.btn_stop.configure(state="disabled")
        self.btn_stop.pack(side="left", padx=(8, 0))
        tk.Label(act, text="Preset", bg=BG, fg=FAINT,
                 font=font(8)).pack(side="left", padx=(14, 6))
        for text, fn in (("GB 1v1", self.preset_gb), ("GB 4v4", self.preset_gb44),
                         ("AI 60s", self.preset_ai), ("Publik", self.preset_public),
                         ("Latihan", self.preset_training)):
            make_button(act, text, fn, kind="ghost", small=True).pack(
                side="left", padx=2)

        # --- monitor ---
        card, inner = self._card(right, "Monitor")
        card.pack(fill="x")
        strow = tk.Frame(inner, bg=PANEL)
        strow.pack(fill="x")
        self.lbl_bot_phase = tk.Label(strow, text="Belum ada sesi berjalan",
                                      bg=PANEL, fg=FG, font=font(9, "bold"),
                                      anchor="w")
        self.lbl_bot_phase.pack(side="left", fill="x", expand=True)
        self.lbl_remain = tk.Label(strow, text="Sisa -", bg=PANEL, fg=DIM,
                                   font=font(9), anchor="e")
        self.lbl_remain.pack(side="right")
        self.prog = self._bar(inner, height=8)
        self.prog.pack(fill="x", pady=(8, 4))
        brow = tk.Frame(inner, bg=PANEL)
        brow.pack(fill="x")
        self.lbl_elapsed = tk.Label(brow, text="Berjalan 00:00", bg=PANEL,
                                    fg=DIM, font=font(8))
        self.lbl_elapsed.pack(side="left")
        self.lbl_pct = tk.Label(brow, text="0%", bg=PANEL, fg=DIM,
                                font=font(8))
        self.lbl_pct.pack(side="right")

        tiles = tk.Frame(inner, bg=PANEL)
        tiles.pack(fill="x", pady=(10, 0))
        for c in range(2):
            tiles.columnconfigure(c, weight=1, uniform="tile")
        tf, self.lbl_hits, self.sub_hits = self._metric_tile(
            tiles, "HIT", color="#7ee787")
        tf.grid(row=0, column=0, sticky="nsew", padx=(0, 4), pady=4)
        tf, self.lbl_kills, self.sub_kills = self._metric_tile(
            tiles, "KILL", color=YELLOW)
        tf.grid(row=0, column=1, sticky="nsew", padx=(4, 0), pady=4)
        tf, self.lbl_exp, self.sub_exp = self._metric_tile(
            tiles, "EXP SESI", color=ACCENT)
        tf.grid(row=1, column=0, sticky="nsew", padx=(0, 4), pady=4)
        tf, self.lbl_bots, self.sub_bots = self._metric_tile(
            tiles, "PESERTA", color=FG)
        tf.grid(row=1, column=1, sticky="nsew", padx=(4, 0), pady=4)

        tk.Label(inner, text="Laju hit", bg=PANEL, fg=FAINT,
                 font=font(8)).pack(anchor="w", pady=(6, 2))
        self.spark = Sparkline(inner, height=34)
        self.spark.pack(fill="x")

        # --- proses ---
        card, inner = self._card(right, "Proses akun")
        card.pack(fill="x", pady=(8, 0))
        self.steps = StepList(inner)
        self.steps.pack(fill="x")
        self.steps.set_phase("login")

        # --- peserta ---
        card, inner = self._card(right, "Peserta")
        card.pack(fill="both", expand=True, pady=(8, 0))
        self.participants_box = tk.Frame(inner, bg=PANEL)
        self.participants_box.pack(fill="both", expand=True)
        tk.Label(self.participants_box, text="Belum ada sesi.", bg=PANEL,
                 fg=FAINT, font=font(9), anchor="w").pack(fill="x")

        self._update_bot_mode()

    # ---------------- halaman: Akun ----------------
    def _build_accounts_page(self, f):
        f.grid_columnconfigure(0, weight=3)
        f.grid_columnconfigure(1, weight=2)
        f.grid_rowconfigure(1, weight=1)

        # login manual
        card, inner = self._card(f, "Login manual")
        card.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        g = tk.Frame(inner, bg=PANEL)
        g.pack(fill="x")
        for c in range(6):
            g.columnconfigure(c, weight=1 if c in (1, 3) else 0)
        tk.Label(g, text="ID akun", bg=PANEL, fg=DIM,
                 font=font(8)).grid(row=0, column=0, sticky="w")
        self.ent_login_id = ttk.Entry(g, width=26)
        self.ent_login_id.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        tk.Label(g, text="Password", bg=PANEL, fg=DIM,
                 font=font(8)).grid(row=0, column=1, sticky="w")
        self.ent_login_pw = ttk.Entry(g, width=22, show="*")
        self.ent_login_pw.grid(row=1, column=1, sticky="ew", padx=(0, 10))
        self.var_role = tk.StringVar(value=ROLE_UTAMA)
        rolef = tk.Frame(g, bg=PANEL)
        rolef.grid(row=1, column=2, sticky="w", padx=(0, 10))
        ttk.Radiobutton(rolef, text="Utama", value=ROLE_UTAMA,
                        variable=self.var_role,
                        style="Card.TRadiobutton").pack(side="left")
        ttk.Radiobutton(rolef, text="Dummy", value=ROLE_DUMMY,
                        variable=self.var_role,
                        style="Card.TRadiobutton").pack(side="left", padx=(10, 0))
        self.var_save = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Simpan ke daftar", variable=self.var_save,
                        style="Card.TCheckbutton").grid(row=1, column=3,
                                                        sticky="w", padx=(0, 10))
        btns = tk.Frame(g, bg=PANEL)
        btns.grid(row=1, column=4, columnspan=2, sticky="e")
        self.btn_login = make_button(btns, "Login", self.on_login, kind="primary",
                                     small=True)
        self.btn_login.pack(side="left")
        make_button(btns, "Atur nick", self.on_set_nick, kind="secondary",
                    small=True).pack(side="left", padx=(6, 0))
        make_button(btns, "Isi utama", self.fill_utama, kind="ghost",
                    small=True).pack(side="left", padx=(6, 0))
        self.lbl_login_result = tk.Label(inner, text="Belum login.", bg=PANEL,
                                         fg=DIM, font=font(9), anchor="w",
                                         justify="left")
        self.lbl_login_result.pack(fill="x", pady=(10, 0))

        # daftar akun
        left = tk.Frame(f, bg=BG)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        bar = tk.Frame(left, bg=BG)
        bar.pack(fill="x", pady=(0, 8))
        make_button(bar, "Jadikan utama",
                    lambda: self.on_set_role(ROLE_UTAMA), small=True).pack(side="left")
        make_button(bar, "Jadikan dummy",
                    lambda: self.on_set_role(ROLE_DUMMY), small=True).pack(
            side="left", padx=(6, 0))
        make_button(bar, "Salin ID", self.on_copy_selected, small=True).pack(
            side="left", padx=(6, 0))
        make_button(bar, "Jalankan bot", self.on_run_bot_selected, small=True).pack(
            side="left", padx=(6, 0))
        make_button(bar, "Hapus", self.on_delete_selected, kind="danger",
                    small=True).pack(side="left", padx=(6, 0))
        make_button(bar, "Muat ulang", self.refresh_accounts, kind="ghost",
                    small=True).pack(side="right")
        tcard, tinner = self._card(left)
        tcard.pack(fill="both", expand=True)
        cols = ("id", "role", "exp", "status")
        self.accounts_view = ttk.Treeview(tinner, columns=cols, show="headings",
                                          height=12, style="Accounts.Treeview")
        for c, title, w in (("id", "ID", 170), ("role", "Peran", 90),
                            ("exp", "EXP", 120), ("status", "Status", 110)):
            self.accounts_view.heading(c, text=title)
            self.accounts_view.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(tinner, orient="vertical",
                           command=self.accounts_view.yview)
        self.accounts_view.configure(yscrollcommand=sb.set)
        self.accounts_view.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.accounts_view.bind("<<TreeviewSelect>>", self._on_select_account)
        self.accounts_view.bind("<Double-1>", lambda _e: self.on_login_selected())

        # detail akun
        dcard, dinner = self._card(f, "Detail akun")
        dcard.grid(row=1, column=1, sticky="nsew")
        top = tk.Frame(dinner, bg=PANEL)
        top.pack(fill="x")
        self.detail_name = tk.Label(top, text="-", bg=PANEL, fg=FG,
                                    font=font(14, "bold"), anchor="w")
        self.detail_name.pack(fill="x")
        self.detail_id = tk.Label(top, text="Pilih akun di daftar.", bg=PANEL,
                                  fg=DIM, font=font(9), anchor="w")
        self.detail_id.pack(fill="x", pady=(2, 0))
        self.detail_role = tk.Label(top, text="", bg=PANEL, fg=ACCENT,
                                    font=font(8, "bold"), anchor="w")
        self.detail_role.pack(fill="x", pady=(4, 0))

        expf = tk.Frame(dinner, bg=PANEL_HI, highlightbackground=BORDER,
                        highlightthickness=1)
        expf.pack(fill="x", pady=(10, 8))
        exin = tk.Frame(expf, bg=PANEL_HI)
        exin.pack(fill="x", padx=12, pady=10)
        self.detail_rank = tk.Label(exin, text="Pangkat -", bg=PANEL_HI, fg=ACCENT,
                                    font=font(10, "bold"), anchor="w")
        self.detail_rank.pack(fill="x")
        self.detail_exp_bar = self._bar(exin, height=8)
        self.detail_exp_bar.configure(bg=PANEL_HI)
        self.detail_exp_bar.pack(fill="x", pady=(6, 4))
        self.detail_exp = tk.Label(exin, text="EXP -", bg=PANEL_HI, fg=DIM,
                                   font=font(9), anchor="w")
        self.detail_exp.pack(fill="x")

        self.detail_fields = {}
        fields = tk.Frame(dinner, bg=PANEL)
        fields.pack(fill="x")
        fields.columnconfigure(1, weight=1)
        for i, (key, label) in enumerate((
            ("email", "Email"), ("status", "Status"), ("last", "Terakhir login"),
            ("gold", "Gold"), ("cash", "Cash"), ("weapon", "Senjata"),
            ("kd", "Kills / deaths"), ("matches", "Match / menang"),
            ("device", "Perangkat"), ("note", "Catatan"),
        )):
            tk.Label(fields, text=label, bg=PANEL, fg=FAINT,
                     font=font(8)).grid(row=i, column=0, sticky="w", pady=2)
            val = tk.Label(fields, text="-", bg=PANEL, fg=FG, font=font(9),
                           anchor="w", justify="left")
            val.grid(row=i, column=1, sticky="w", padx=(12, 0), pady=2)
            self.detail_fields[key] = val

    # ---------------- halaman: Dummy ----------------
    def _build_dummy_page(self, f):
        f.grid_columnconfigure(0, weight=1)
        f.grid_rowconfigure(2, weight=1)

        # statistik
        card, inner = self._card(f, "Ringkasan akun dummy")
        card.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        row = tk.Frame(inner, bg=PANEL)
        row.pack(fill="x")
        for c in range(3):
            row.columnconfigure(c, weight=1, uniform="dstat")
        for i, (title, attr, color) in enumerate((
            ("TOTAL", "dummy_total", FG),
            ("TERDAFTAR", "dummy_reg", GREEN),
            ("BELUM DAFTAR", "dummy_unreg", YELLOW),
        )):
            tf, val, _sub = self._metric_tile(row, title, color=color)
            tf.grid(row=0, column=i, sticky="nsew",
                    padx=(0, 4) if i == 0 else (4, 4) if i == 1 else (4, 0))
            setattr(self, attr, val)
            val.configure(text="0")
        self.dummy_bar = self._bar(inner, height=6, color=GREEN)
        self.dummy_bar.pack(fill="x", pady=(10, 4))
        self.dummy_bar_lbl = tk.Label(inner, text="0 / 0 terdaftar (0%)",
                                      bg=PANEL, fg=DIM, font=font(9), anchor="w")
        self.dummy_bar_lbl.pack(fill="x")

        # aksi
        card, inner = self._card(f, "Buat & daftar")
        card.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        tk.Label(inner, text=(
            "Email dummy tidak perlu verifikasi. Pendaftaran butuh captcha "
            "Cloudflare: otomatis lewat Playwright, atau manual di browser."),
            bg=PANEL, fg=FAINT, font=font(8), anchor="w", justify="left",
            wraplength=900).pack(fill="x", pady=(0, 10))
        row = tk.Frame(inner, bg=PANEL)
        row.pack(fill="x")
        tk.Label(row, text="Jumlah", bg=PANEL, fg=DIM,
                 font=font(8)).pack(side="left", padx=(0, 6))
        self.var_count = tk.StringVar(value="1")
        ttk.Spinbox(row, from_=1, to=100, width=6,
                    textvariable=self.var_count).pack(side="left", padx=(0, 12))
        self.btn_gen = make_button(row, "Buat akun", self.on_generate,
                                   kind="primary", small=True)
        self.btn_gen.pack(side="left")
        self.btn_auto = make_button(row, "Daftar otomatis", self.on_auto_register,
                                    small=True)
        self.btn_auto.pack(side="left", padx=(6, 0))
        self.btn_manual = make_button(row, "Daftar manual", self.on_manual_register,
                                      small=True)
        self.btn_manual.pack(side="left", padx=(6, 0))
        self.btn_check = make_button(row, "Cek login & simpan",
                                     self.on_check_selected, small=True)
        self.btn_check.pack(side="left", padx=(6, 0))
        self.dummy_prog = self._bar(inner, height=6, color=ACCENT)
        self.dummy_prog.pack(fill="x", pady=(12, 4))
        self.lbl_dummy = tk.Label(inner, text="", bg=PANEL, fg=DIM,
                                  font=font(9), anchor="w", justify="left")
        self.lbl_dummy.pack(fill="x")

        # kredensial
        card, inner = self._card(f, "Kredensial terakhir")
        card.grid(row=2, column=0, sticky="nsew")
        self.txt_dummy = tk.Text(inner, height=8, bg=FIELD, fg=FG,
                                 insertbackground=FG, relief="flat", bd=0,
                                 highlightthickness=0, font=mfont(9),
                                 padx=8, pady=6)
        self.txt_dummy.pack(fill="both", expand=True)

    # ---------------- log panel ----------------
    def _build_log_panel(self, main):
        wrap = tk.Frame(main, bg=PANEL, highlightbackground=BORDER,
                        highlightthickness=1, bd=0)
        wrap.grid(row=2, column=0, sticky="ew", padx=20, pady=(8, 14))
        bar = tk.Frame(wrap, bg=PANEL)
        bar.pack(fill="x", padx=10, pady=(6, 4))
        self.dot_live = tk.Canvas(bar, width=10, height=10, bg=PANEL,
                                  highlightthickness=0, bd=0)
        self.dot_live.pack(side="left")
        self.lbl_live = tk.Label(bar, text="IDLE", bg=PANEL, fg=FAINT,
                                 font=font(8, "bold"))
        self.lbl_live.pack(side="left", padx=(6, 12))
        tk.Label(bar, text="Log", bg=PANEL, fg=FG,
                 font=font(10, "bold")).pack(side="left", padx=(0, 12))
        self.var_show_proto = tk.BooleanVar(value=False)
        self.var_autoscroll = tk.BooleanVar(value=True)
        for text, var, cmd in (("Protokol", self.var_show_proto, self._apply_log_filter),
                               ("Auto-scroll", self.var_autoscroll, None)):
            ttk.Checkbutton(bar, text=text, variable=var, command=cmd,
                            style="Card.TCheckbutton").pack(side="left", padx=(0, 10))
        make_button(bar, "Bersihkan", self.clear_log, kind="ghost",
                    small=True).pack(side="right")
        make_button(bar, "Salin", self.copy_log, kind="ghost",
                    small=True).pack(side="right", padx=(0, 6))
        self.btn_log_size = make_button(bar, "Perbesar", self.toggle_log_size,
                                        kind="ghost", small=True)
        self.btn_log_size.pack(side="right", padx=(0, 6))

        self.logbox = tk.Text(wrap, height=8, bg=FIELD, fg=FG, relief="flat",
                              bd=0, highlightthickness=0, insertbackground=FG,
                              wrap="word", font=mfont(9), padx=10, pady=8)
        self.logbox.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        for tag, color in TAG_COLORS.items():
            self.logbox.tag_configure(tag, foreground=color,
                                      font=mfont(9, "bold") if tag in TAG_BOLD
                                      else mfont(9))
        self.logbox.tag_configure("time", foreground=FAINT, font=mfont(8))
        self.logbox.tag_configure("flash", background="#1b2d45")
        self.logbox.tag_configure("cat_proto", elide=True)
        self.logbox.configure(state="disabled")

    def _apply_log_filter(self):
        hide = not self.var_show_proto.get()
        try:
            self.logbox.tag_configure("cat_proto", elide=hide)
        except Exception:
            pass

    def toggle_log_size(self):
        self._log_expanded = not self._log_expanded
        self.logbox.configure(height=22 if self._log_expanded else 8)
        self.btn_log_size.configure(
            text="Perkecil" if self._log_expanded else "Perbesar")

    # ---------------- thread & queue ----------------
    def log(self, tag, text):
        self.q.put(("log", tag, str(text)))

    def botsink(self, tag, text):
        """Logger yang dipakai bot.run_bot (dipanggil dari thread bot)."""
        self.q.put(("log", tag, str(text)))

    def botstats(self, stats):
        self.q.put(("stats", stats))

    def set_status(self, text):
        self.q.put(("status", text))

    def _set_status(self, text):
        self.lbl_status.configure(text=text)

    def _set_state(self, text, kind="idle"):
        self._state_text = text
        self._state_kind = kind
        self.lbl_state.configure(
            text=text,
            fg={"running": GREEN, "busy": ACCENT, "error": RED,
                "ok": GREEN}.get(kind, DIM))
        self._draw_state_dot()
        if kind == "running":
            self.ov_sess_state.configure(text="Berjalan", fg=GREEN)
        elif kind == "busy":
            self.ov_sess_state.configure(text="Memproses", fg=ACCENT)
        elif kind == "error":
            self.ov_sess_state.configure(text="Gagal", fg=RED)
        else:
            self.ov_sess_state.configure(text="Siap", fg=FG)

    def _draw_state_dot(self, pulse=0.5):
        c = self.dot_status
        c.delete("all")
        base = {"running": GREEN, "busy": ACCENT, "error": RED,
                "ok": GREEN}.get(self._state_kind, FAINT)
        if self._state_kind in ("running", "busy"):
            col = blend(BORDER, base, 0.35 + 0.65 * pulse)
        else:
            col = base
        c.create_oval(2, 2, 10, 10, fill=col, outline="")

    def _draw_dot(self, color):
        self.dot_status.delete("all")
        self.dot_status.create_oval(2, 2, 10, 10, fill=color, outline="")

    def _draw_spinner(self, angle, color):
        c = self.spin_arc
        c.delete("all")
        c.create_arc(2, 2, 16, 16, start=angle, extent=260, style="arc",
                     outline=color, width=2)

    def _pump(self):
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == "log":
                    self._append_log(item[1], item[2])
                elif kind == "status":
                    self._set_status(item[1])
                elif kind == "refresh":
                    self.refresh_accounts()
                elif kind == "login_ok":
                    self._login_done(item[1], item[2] if len(item) > 2 else None)
                elif kind == "info":
                    messagebox.showinfo(item[1], item[2])
                elif kind == "error":
                    messagebox.showerror(item[1], item[2])
                elif kind == "busy":
                    self._set_busy(item[1])
                elif kind == "label":
                    self.lbl_dummy.configure(text=item[1])
                elif kind == "dummy_progress":
                    i, n = item[1], max(1, item[2])
                    self.dummy_prog.configure(value=100.0 * i / n)
                elif kind == "stats":
                    self._apply_stats(item[1])
                elif kind == "bot_done":
                    self._bot_done()
        except queue.Empty:
            pass
        self.after(80, self._pump)

    def _tick(self):
        self._spin_angle = (self._spin_angle + 36) % 360
        if self.busy or self.bot_running:
            self._draw_spinner(self._spin_angle, ACCENT)
        else:
            self._draw_spinner(0, BORDER)
        self._pulse = (self._pulse + 0.09) % 1.0
        pulse = 0.5 - 0.5 * math.cos(self._pulse * 2.0 * math.pi)
        self._draw_state_dot(pulse)
        self._animate()
        for b in list(self._bars):
            try:
                b.step_anim()
            except Exception:
                pass
        if self.bot_running or self._session_alive():
            self.steps.pulse(pulse)
        # indikator LIVE di log
        c = self.dot_live
        c.delete("all")
        if self.bot_running:
            col = blend(BORDER, GREEN, 0.35 + 0.65 * pulse)
            c.create_oval(1, 1, 9, 9, fill=col, outline="")
            self.lbl_live.configure(text="LIVE", fg=GREEN)
        else:
            c.create_oval(1, 1, 9, 9, fill=FAINT, outline="")
            self.lbl_live.configure(text="IDLE", fg=FAINT)
        self.after(50, self._tick)

    def _session_alive(self):
        return bool(self.session.get("running"))

    def _set_text(self, widget, text):
        if self._label_text.get(widget) != text:
            self._label_text[widget] = text
            try:
                widget.configure(text=text)
            except Exception:
                pass

    def _set_sub(self, widget, text):
        if self._label_text.get(widget) != text:
            self._label_text[widget] = text
            try:
                widget.configure(text=text)
            except Exception:
                pass

    def _animate(self):
        t, s = self._target, self._shown
        for k in t:
            cur = s.get(k, 0.0)
            diff = t[k] - cur
            if abs(diff) < 0.05:
                cur = t[k]
            else:
                cur += diff * 0.32
            s[k] = cur
        hits = int(round(s.get("hits", 0.0)))
        kills = int(round(s.get("kills", 0.0)))
        exp_gain = int(round(s.get("exp_gain", 0.0)))
        exp_total = int(round(s.get("exp_total", 0.0)))
        bots = int(round(s.get("bots", 0.0)))
        rem = max(0.0, s.get("remaining", 0.0))
        total = s.get("total", 0.0)
        elapsed = max(0.0, total - rem) if total > 0 else 0.0
        self._set_text(self.lbl_hits, str(hits))
        self._set_text(self.lbl_kills, str(kills))
        self._set_text(self.lbl_exp, "+" + fmt_num(exp_gain))
        self._set_text(self.sub_exp, "total " + fmt_num(exp_total))
        self._set_text(self.lbl_bots, str(bots))
        self._set_text(self.sub_hits, "%.1f /dtk" % (hits / max(elapsed, 1.0)))
        self._set_text(self.sub_kills, "%.2f /mnt" % (kills / max(elapsed, 1.0) * 60.0))
        self._set_text(self.sub_bots, "dalam sesi")
        self._set_text(self.lbl_remain, "Sisa " + (fmt_time(rem) if total > 0 else "-"))
        self._set_text(self.lbl_elapsed, "Berjalan " + fmt_time(elapsed))
        pct = 0
        if total > 0:
            pct = int(round(max(0.0, min(100.0, 100.0 * (1.0 - rem / total)))))
        self._set_text(self.lbl_pct, "%d%%" % pct)
        # kartu ringkasan
        self._set_text(self.ov_sess_time, fmt_time(elapsed))
        self._set_text(self.ov_sess_metrics, "Hit %d · Kill %d · EXP +%s"
                       % (hits, kills, fmt_num(exp_gain)))
        acct = self.session.get("account") or ""
        self._set_text(self.ov_sess_account,
                       ("Akun " + acct) if acct else "Belum ada sesi")
        if self.bot_running:
            st = self.session.get("phase") or "idle"
            self._set_text(self.ov_sess_state, "Berjalan · " + st)
            self._set_text(self.sub_bots, "peserta sesi")
        # sparkline laju hit
        now = time.time()
        if self.bot_running and now - self._last_spark_time >= 0.5:
            rate = (hits - self._last_hits_for_spark) / max(now - self._last_spark_time, 0.1)
            self._last_hits_for_spark = hits
            self._last_spark_time = now
            self.spark.add(rate)

    # ---------------- stats ----------------
    def _apply_stats(self, st):
        self.stats = st
        acct = st.get("account") or "-"
        phase = st.get("phase") or "-"
        msg = st.get("message") or ""
        self.lbl_bot_phase.configure(
            text="%s · %s%s" % (acct, phase, (" · " + msg) if msg else ""))
        self.steps.set_phase(phase)
        self._set_active_participant(acct)
        shots = int(st.get("shots") or 0)
        kills = int(st.get("kills") or 0)
        bots = int(st.get("bots") or 0)
        if "exp" in st and st.get("exp") is not None:
            self._target["exp_total"] = float(st.get("exp") or 0)
        if "exp_gain" in st:
            self._target["exp_gain"] = float(st.get("exp_gain") or 0)
        self._target["hits"] = float(shots)
        self._target["kills"] = float(kills)
        self._target["bots"] = float(bots)
        total = float(st.get("total") or 0)
        rem = float(st.get("remaining") or 0)
        self._target["remaining"] = rem
        self._target["total"] = total
        if total > 0:
            pct = max(0.0, min(100.0, 100.0 * (1.0 - rem / total)))
            self.prog.configure(value=pct)
        self.session.update({
            "phase": phase, "account": acct, "shots": shots, "kills": kills,
            "exp": int(st.get("exp") or 0), "exp_gain": int(st.get("exp_gain") or 0),
            "total": total, "remaining": rem,
        })
        if self.bot_running:
            self._set_state("Berjalan · " + phase, "running")
        self._update_overview_session()

    def _flash(self, widget, color=YELLOW):
        try:
            widget.configure(foreground=color)
            self.after(220, lambda w=widget: w.winfo_exists() and w.configure(foreground=FG))
        except Exception:
            pass

    # ---------------- log ----------------
    def _append_log(self, tag, text):
        ts = time.strftime("%H:%M:%S")
        if len(text) > 420:
            text = text[:420] + "…"
        cat = CATEGORY.get(tag, "bot")
        tag_style = tag if tag in TAG_COLORS else "BOT"
        self._log_entries.append((ts, tag, text, cat))
        if len(self._log_entries) > 900:
            self._log_entries = self._log_entries[-900:]
        self.logbox.configure(state="normal")
        start = self.logbox.index("end-1c")
        self.logbox.insert("end", "%s " % ts, ("time", "cat_" + cat))
        self.logbox.insert("end", "%s " % tag.rjust(3), (tag_style, "cat_" + cat))
        self.logbox.insert("end", text + "\n", (tag_style, "cat_" + cat))
        if tag in ("KILL", "HIT", "OK", "ERR"):
            end = self.logbox.index("end-1c")
            self.logbox.tag_add("flash", start, end)
            self.after(260, lambda s=start, e=end: self._unflash(s, e))
        if int(self.logbox.index("end-1c").split(".")[0]) > 900:
            self.logbox.delete("1.0", "120.0")
        if self.var_autoscroll.get():
            self.logbox.see("end")
        self.logbox.configure(state="disabled")
        self._push_activity(tag, text)

    def _push_activity(self, tag, text):
        kind = None
        if tag == "KILL":
            kind = "kill"
        elif tag == "OK":
            kind = "ok"
        elif tag in ("ERR", "!"):
            kind = "err"
        elif tag == "BOT" and any(k in text for k in (
                "GB mulai", "GB selesai", "room GB", "match mulai", "room dibuat",
                "latihan selesai", "login OK")):
            kind = "info"
        if not kind:
            return
        if len(text) > 160:
            text = text[:160] + "…"
        box = self.activity_box
        try:
            box.configure(state="normal")
            if int(box.index("end-1c").split(".")[0]) > 80:
                box.delete("1.0", "20.0")
            box.insert("end", "%s  " % time.strftime("%H:%M:%S"), ("time",))
            box.insert("end", text + "\n", (kind,))
            box.see("end")
            box.configure(state="disabled")
        except Exception:
            pass

    def _unflash(self, start, end):
        try:
            self.logbox.tag_remove("flash", start, end)
        except Exception:
            pass

    def copy_log(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(self.logbox.get("1.0", "end"))
            self._append_log("SYS", "log disalin ke clipboard")
        except Exception:
            pass

    def clear_log(self):
        self._log_entries = []
        self.logbox.configure(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.configure(state="disabled")

    def _set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for w in (self.btn_login, self.btn_gen, self.btn_auto, self.btn_manual,
                  self.btn_check):
            try:
                w.configure(state=state)
            except Exception:
                pass
        if busy:
            self._set_state("Memproses", "busy")
        elif not self.bot_running:
            self._set_state("Siap", "idle")

    def run_bg(self, fn, on_error_title="Error"):
        if self.busy:
            return
        self.q.put(("busy", True))

        def runner():
            try:
                fn()
            except AuthError as exc:
                self.error(on_error_title, exc.text)
            except Exception as exc:
                self.error(on_error_title, str(exc))
            finally:
                self.q.put(("busy", False))
                self.q.put(("refresh",))

        threading.Thread(target=runner, daemon=True).start()

    def error(self, title, msg):
        self.q.put(("error", title, msg))

    # ---------------- akun & profil ----------------
    def _profile_of(self, login, acc=None):
        if login in self.profiles:
            return self.profiles[login]
        acc = acc or self.store.find(login)
        return (acc or {}).get("profile")

    def refresh_accounts(self):
        view = getattr(self, "accounts_view", None)
        if view is None:
            return
        sel_id = None
        try:
            sel = view.selection()
            if sel:
                sel_id = view.item(sel[0], "values")[0]
        except Exception:
            pass
        for i in view.get_children():
            view.delete(i)
        for acc in self.store.accounts:
            prof = acc.get("profile") or self.profiles.get(acc["id"]) or {}
            view.insert("", "end", values=(
                acc.get("id"),
                "Utama" if acc.get("role") == ROLE_UTAMA else "Dummy",
                fmt_num(prof.get("exp")) if prof else "-",
                "Terdaftar" if acc.get("registered") else "Belum",
            ))
        if sel_id:
            for i in view.get_children():
                vals = view.item(i, "values")
                if vals and vals[0] == sel_id:
                    view.selection_set(i)
                    break
        vals = ["(ketik manual)", "Semua akun dummy (batch)"]
        for acc in self.store.accounts:
            mark = "utama" if acc.get("role") == ROLE_UTAMA else "dummy"
            vals.append("%s — %s%s" % (
                acc.get("id"), mark, "" if acc.get("registered") else " (belum daftar)"))
        if hasattr(self, "cmb_bot_account"):
            self.cmb_bot_account.configure(values=vals)
            if self.var_bot_account.get() not in vals:
                self.var_bot_account.set(vals[0])
        utama = self.store.utama()
        self.set_status("Akun utama: %s | total: %d akun\n%s" % (
            utama.get("id") if utama else "(belum ada)", len(self.store.accounts),
            self.store.path))
        self._update_overview()
        self._update_dummy_stats()
        acc = self.selected_account()
        self._update_detail(acc)

    def selected_account(self):
        sel = self.accounts_view.selection() if getattr(self, "accounts_view", None) else ()
        if not sel:
            return None
        vals = self.accounts_view.item(sel[0], "values")
        return self.store.find(vals[0]) if vals else None

    def _on_select_account(self, _ev=None):
        self._update_detail(self.selected_account())

    def _update_overview_session(self):
        pass

    def _update_overview(self):
        utama = self.store.utama()
        if utama:
            prof = self._profile_of(utama["id"], utama) or {}
            name = prof.get("name") or utama["id"]
            self.ov_main_name.configure(text=name)
            self.ov_main_sub.configure(text="%s · %s" % (
                utama["id"], utama.get("email") or "-"))
            self.ov_main_rank.configure(
                text=rank_label(prof.get("rank")) if prof else "Data akun belum dimuat")
            self.ov_main_exp.configure(text="EXP %s (%d%%)" % (
                fmt_num(prof.get("exp") or 0), int(round(exp_percent(prof)))))
            self.ov_main_bar.configure(value=exp_percent(prof))
            self.ov_main_gold.configure(text="Gold " + fmt_num(prof.get("gold") or 0))
            self.ov_main_cash.configure(text="Cash " + fmt_num(prof.get("cash") or 0))
            wname = prof.get("weapon") or "-"
            self.ov_main_weapon.configure(text="Senjata " + (wname or "-"))
        else:
            self.ov_main_name.configure(text="Belum ada akun utama")
            self.ov_main_sub.configure(text="Pilih akun di halaman Akun")
            self.ov_main_rank.configure(text="-")
            self.ov_main_exp.configure(text="EXP 0 (0%)")
            self.ov_main_bar.configure(value=0)
            self.ov_main_gold.configure(text="Gold 0")
            self.ov_main_cash.configure(text="Cash 0")
            self.ov_main_weapon.configure(text="Senjata -")
        dummies = self.store.dummies()
        reg = len([d for d in dummies if d.get("registered")])
        total = len(dummies)
        pct = 100.0 * reg / total if total else 0.0
        self.ov_dummy_big.configure(text="%d / %d" % (reg, total))
        self.ov_dummy_bar.configure(value=pct)
        self.ov_dummy_hint.configure(text="%d belum terdaftar" % (total - reg))
        self._update_dummy_stats()

    def _update_dummy_stats(self):
        if not hasattr(self, "dummy_total"):
            return
        dummies = self.store.dummies()
        reg = len([d for d in dummies if d.get("registered")])
        total = len(dummies)
        pct = 100.0 * reg / total if total else 0.0
        self.dummy_total.configure(text=str(total))
        self.dummy_reg.configure(text=str(reg))
        self.dummy_unreg.configure(text=str(total - reg))
        self.dummy_bar.configure(value=pct)
        self.dummy_bar_lbl.configure(
            text="%d / %d terdaftar (%d%%)" % (reg, total, int(round(pct))))

    def _update_detail(self, acc):
        if not hasattr(self, "detail_name"):
            return
        if not acc:
            self.detail_name.configure(text="-")
            self.detail_id.configure(text="Pilih akun di daftar.")
            self.detail_role.configure(text="")
            self.detail_rank.configure(text="Pangkat -")
            self.detail_exp.configure(text="EXP -")
            self.detail_exp_bar.configure(value=0)
            for k in self.detail_fields:
                self.detail_fields[k].configure(text="-")
            return
        prof = self._profile_of(acc["id"], acc) or {}
        role = "AKUN UTAMA" if acc.get("role") == ROLE_UTAMA else "DUMMY"
        self.detail_name.configure(text=prof.get("name") or acc["id"])
        self.detail_id.configure(text="%s · %s" % (
            acc["id"], "akun utama" if acc.get("role") == ROLE_UTAMA else "dummy"))
        self.detail_role.configure(text=role,
                                   fg=ACCENT if acc.get("role") == ROLE_UTAMA else DIM)
        if prof:
            self.detail_rank.configure(text=rank_label(prof.get("rank")))
            next_exp = prof.get("next") or 0
            exp_txt = fmt_num(prof.get("exp") or 0)
            if next_exp:
                exp_txt += " / " + fmt_num(next_exp)
            self.detail_exp.configure(text="EXP %s (%d%%)" % (
                exp_txt, int(round(exp_percent(prof)))))
            self.detail_exp_bar.configure(value=exp_percent(prof))
        else:
            self.detail_rank.configure(text="Data akun belum dimuat")
            self.detail_exp.configure(text="Login akun ini untuk memuat EXP dan rank.")
            self.detail_exp_bar.configure(value=0)
        wname = prof.get("weapon") or ""
        if wname:
            try:
                dmg = weapon_damage({"equip": {"1": wname}})
                wtext = "%s (dmg %s)" % (wname, dmg)
            except Exception:
                wtext = wname
        else:
            wtext = "-"
        kd = "-"
        if prof:
            k = prof.get("kills") or 0
            d = prof.get("deaths") or 0
            hs = int(round(100.0 * (prof.get("heads") or 0) / k)) if k else 0
            kd = "%s / %s · HS %d%%" % (fmt_num(k), fmt_num(d), hs)
        matches = "-"
        if prof:
            matches = "%s / %s menang" % (
                fmt_num(prof.get("matches") or 0), fmt_num(prof.get("wins") or 0))
        dev = acc.get("device") or ""
        vals = {
            "email": acc.get("email") or "-",
            "status": "Terdaftar" if acc.get("registered") else "Belum terdaftar",
            "last": acc.get("last_login") or "-",
            "gold": fmt_num(prof.get("gold") or 0) if prof else "-",
            "cash": fmt_num(prof.get("cash") or 0) if prof else "-",
            "weapon": wtext,
            "kd": kd,
            "matches": matches,
            "device": (dev[:12] + "…") if len(dev) > 12 else (dev or "-"),
            "note": acc.get("note") or "-",
        }
        for k, v in vals.items():
            self.detail_fields[k].configure(text=v)

    def fill_utama(self):
        acc = self.store.utama()
        if not acc:
            messagebox.showinfo("Akun utama", "Belum ada akun utama di daftar.")
            return
        self.ent_login_id.delete(0, "end")
        self.ent_login_id.insert(0, acc["id"])
        self.ent_login_pw.delete(0, "end")
        self.ent_login_pw.insert(0, acc.get("password", ""))
        self.var_role.set(ROLE_UTAMA)

    # ---------------- login ----------------
    def on_login(self):
        login = self.ent_login_id.get().strip()
        pw = self.ent_login_pw.get()
        if not login or not pw:
            messagebox.showwarning("Login", "Isi ID dan password dulu.")
            return
        role = self.var_role.get()
        save = self.var_save.get()
        existing = self.store.find(login)

        def job():
            device = (existing.get("device") if existing else "") or make_device()
            fp = (existing.get("fp") if existing else "") or make_fp()
            self.log("GUI", "login %s sebagai %s..." % (login, role))
            client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
            client.connect_lobby()
            try:
                client.login(login, pw)
            finally:
                acct = client.acct
                client.close()
            if save:
                self.store.upsert(
                    login, pw, role=role, registered=True, device=device, fp=fp,
                    email=(existing.get("email") if existing else "") or "",
                    last_login=time.strftime("%Y-%m-%d %H:%M:%S"),
                )
                self.store.set_role(login, role)
                if acct:
                    self.store.save_profile(login, acct)
            self.q.put(("login_ok", acct, login))

        self.run_bg(job, "Login gagal")

    def _login_done(self, acct, login=None):
        if login and acct:
            prof = profile_from_acct(acct, login)
            if prof:
                self.profiles[login] = prof
            try:
                self.store.save_profile(login, acct)
            except Exception:
                pass
        self.lbl_login_result.configure(text="Login berhasil: " + short_acct(acct))
        self.log("OK", "login sukses: " + short_acct(acct))
        self._set_state("Login berhasil", "ok")
        self.refresh_accounts()

    def on_set_nick(self):
        login = self.ent_login_id.get().strip()
        pw = self.ent_login_pw.get()
        if not login or not pw:
            messagebox.showwarning("Atur nick", "Isi ID dan password dulu.")
            return
        nick = simpledialog.askstring("Atur nick", "Nick baru (2-16 huruf/angka/spasi):",
                                      parent=self)
        if not nick:
            return
        nick = nick.strip()
        existing = self.store.find(login)

        def job():
            device = (existing.get("device") if existing else "") or make_device()
            fp = (existing.get("fp") if existing else "") or make_fp()
            client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
            client.connect_lobby()
            try:
                client.login(login, pw)
                chk = client.check_nick(nick)
                if chk and chk.get("err"):
                    raise RuntimeError(chk["err"])
                client.set_nick(nick)
                acct = client.acct
            finally:
                client.close()
            self.q.put(("login_ok", acct, login))
            self.log("OK", "nick %s tersimpan untuk %s" % (nick, login))

        self.run_bg(job, "Atur nick gagal")

    def on_login_selected(self):
        acc = self.selected_account()
        if not acc:
            messagebox.showinfo("Login", "Pilih akun di daftar dulu.")
            return
        login, pw = acc["id"], acc.get("password", "")

        def job():
            device = acc.get("device") or make_device()
            fp = acc.get("fp") or make_fp()
            client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
            client.connect_lobby()
            try:
                client.login(login, pw)
            finally:
                acct = client.acct
                client.close()
            self.store.upsert(login, pw, device=device, fp=fp, registered=True,
                              last_login=time.strftime("%Y-%m-%d %H:%M:%S"))
            if acct:
                self.store.save_profile(login, acct)
            self.q.put(("login_ok", acct, login))

        self.run_bg(job, "Login gagal")

    # ---------------- dummy ----------------
    def _count(self):
        try:
            return max(1, min(100, int(self.var_count.get())))
        except Exception:
            return 1

    def on_generate(self):
        n = self._count()
        rows = []
        for _ in range(n):
            acc = self.store.generate_dummy()
            rows.append("%s | %s | %s" % (acc["id"], acc["password"], acc["email"]))
        self._set_dummy_text("\n".join(rows))
        self.q.put(("label", "%d akun dummy dibuat (belum didaftarkan)." % n))
        self.log("GUI", "%d kredensial dummy dibuat" % n)
        self.refresh_accounts()

    def _set_dummy_text(self, text):
        self.txt_dummy.delete("1.0", "end")
        self.txt_dummy.insert("1.0", text)

    def _unregistered(self):
        return [a for a in self.store.dummies() if not a.get("registered")]

    def on_auto_register(self):
        pending = self._unregistered()
        if not pending:
            messagebox.showinfo("Akun dummy", "Tidak ada akun dummy yang belum terdaftar.\n"
                                              "Klik 'Buat akun' dulu.")
            return
        try:
            from . import captcha
            if not captcha.have_playwright():
                raise RuntimeError("BELUM")
        except Exception:
            messagebox.showinfo(
                "Playwright belum ada",
                "Daftar otomatis butuh Playwright untuk captcha Turnstile:\n\n"
                "    pip install playwright\n    playwright install chromium\n\n"
                "Atau pakai tombol 'Daftar manual'.")
            return

        def job():
            from . import captcha
            ok = 0
            gagal = 0
            total = len(pending)
            self.q.put(("dummy_progress", 0, total))
            with captcha.TurnstileSession() as sess:
                for i, acc in enumerate(pending, 1):
                    self.q.put(("label", "Mendaftarkan %d/%d: %s..." % (i, total, acc["id"])))
                    device = acc.get("device") or make_device()
                    fp = acc.get("fp") or make_fp()
                    try:
                        token = sess.token(timeout=60)
                        self._register_once(acc, token, device, fp)
                        ok += 1
                        self.log("OK", "dummy %s terdaftar" % acc["id"])
                    except AuthError as exc:
                        if exc.need_captcha:
                            try:
                                token = sess.token(timeout=60)
                                self._register_once(acc, token, device, fp)
                                ok += 1
                                self.q.put(("dummy_progress", i, total))
                                continue
                            except Exception as exc2:
                                exc = exc2
                        gagal += 1
                        self.log("ERR", "dummy %s gagal: %s" % (acc["id"], exc))
                        self.store.upsert(acc["id"], note="gagal daftar: %s" % exc)
                    except Exception as exc:
                        gagal += 1
                        self.log("ERR", "dummy %s gagal: %s" % (acc["id"], exc))
                        self.store.upsert(acc["id"], note="gagal daftar: %s" % exc)
                    self.q.put(("dummy_progress", i, total))
            self.q.put(("label", "Selesai: %d berhasil, %d gagal." % (ok, gagal)))
            self.q.put(("info", "Akun dummy", "Selesai: %d berhasil, %d gagal." % (ok, gagal)))

        self.run_bg(job, "Gagal daftar otomatis")

    def _register_once(self, acc, token, device, fp):
        client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
        client.connect_lobby()
        try:
            client.register(acc["id"], acc["password"], acc["email"], ts=token)
        finally:
            acct = client.acct
            client.close()
        self.store.upsert(
            acc["id"], acc["password"], email=acc["email"], role=ROLE_DUMMY,
            device=device, fp=fp, registered=True, note="",
            last_login=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
        if acct:
            prof = self.store.save_profile(acc["id"], acct)
            if prof:
                self.profiles[acc["id"]] = prof
        self.log("OK", "daftar OK %s -> %s" % (acc["id"], short_acct(acct)))
        return acct

    def on_manual_register(self):
        pending = self._unregistered()
        if not pending:
            pending = [self.store.generate_dummy()]
            self.refresh_accounts()
        acc = pending[0]
        text = "ID: %s\nEmail: %s\nPassword: %s" % (acc["id"], acc["email"], acc["password"])
        self._set_dummy_text(text)
        try:
            self.clipboard_clear()
            self.clipboard_append("%s\n%s\n%s" % (acc["id"], acc["email"], acc["password"]))
        except Exception:
            pass
        self.q.put(("label", "Kredensial disalin ke clipboard. Daftar di browser, "
                             "lalu klik 'Cek login & simpan'."))
        webbrowser.open(SITE)

    def on_check_selected(self):
        acc = self.selected_account() or (self._unregistered() or [None])[0]
        if not acc:
            messagebox.showinfo("Cek login", "Pilih akun di halaman Akun dulu.")
            return
        login, pw = acc["id"], acc.get("password", "")

        def job():
            device = acc.get("device") or make_device()
            fp = acc.get("fp") or make_fp()
            client = PMClient(device=device, fp=fp, platform="pc", log=self.log)
            client.connect_lobby()
            try:
                client.login(login, pw)
            finally:
                acct = client.acct
                client.close()
            self.store.upsert(login, pw, role=acc.get("role") or ROLE_DUMMY,
                              device=device, fp=fp, registered=True, note="",
                              last_login=time.strftime("%Y-%m-%d %H:%M:%S"))
            if acct:
                self.store.save_profile(login, acct)
            self.q.put(("login_ok", acct, login))
            self.q.put(("label", "Akun %s valid & tersimpan." % login))

        self.run_bg(job, "Cek login gagal")

    # ---------------- daftar akun ----------------
    def on_set_role(self, role):
        acc = self.selected_account()
        if not acc:
            return
        self.store.set_role(acc["id"], role)
        self.refresh_accounts()

    def on_copy_selected(self):
        acc = self.selected_account()
        if not acc:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append("%s\n%s" % (acc["id"], acc.get("password", "")))
            self.set_status("ID & password %s disalin." % acc["id"])
        except Exception:
            pass

    def on_delete_selected(self):
        acc = self.selected_account()
        if not acc:
            return
        if messagebox.askyesno("Hapus akun",
                               "Hapus %s dari daftar? (akun di server tidak terhapus)"
                               % acc["id"]):
            self.store.remove(acc["id"])
            self.profiles.pop(acc["id"], None)
            self.refresh_accounts()

    # ---------------- bot tab ----------------
    def _update_bot_mode(self):
        mode = self.var_bot_mode.get()
        is_ai = mode == "ai"
        is_gb = mode == "gb"
        room_opts = mode in ("ai", "gb")
        for val, opt in getattr(self, "_mode_options", {}).items():
            opt.set_state(val == mode)
        self.sp_ai.configure(state="normal" if is_ai else "disabled")
        for w in (self.sp_kills, self.sp_minutes):
            w.configure(state="normal" if room_opts else "disabled")
        for w in (self.cmb_map, self.cmb_room_mode):
            w.configure(state="readonly" if room_opts else "disabled")
        for w in (self.sp_gb_enemies, self.sp_gb_teammates):
            w.configure(state="normal" if is_gb else "disabled")
        self.ent_bot_room.configure(state="normal" if mode == "room" else "disabled")

    def _on_pick_bot_account(self, _ev=None):
        val = self.var_bot_account.get()
        if val.startswith("(") or val.startswith("Semua akun dummy"):
            return
        acc_id = val.split(" ")[0]
        acc = self.store.find(acc_id)
        if acc:
            self.ent_bot_user.delete(0, "end")
            self.ent_bot_user.insert(0, acc["id"])
            self.ent_bot_pass.delete(0, "end")
            self.ent_bot_pass.insert(0, acc.get("password", ""))

    def _on_room_mode_change(self, _ev=None):
        """Sesuaikan kills/menit/map ke default mode (seperti di game)."""
        mid = mode_id(self.var_room_mode.get())
        m = ROOM_MODES.get(mid)
        if not m:
            return
        self.var_kills.set(str(m["win"]))
        self.var_minutes.set(str(m["time"]))
        if m["def"] in MAPS:
            self.var_map.set(m["def"])

    def preset_gb(self):
        # default seperti farm GB: Kill Confirmed 50 kill, Construction, 5 menit, 1v1
        self.var_bot_mode.set("gb")
        self.var_room_mode.set("kconf — Kill Confirmed")
        self.var_kills.set("50")
        self.var_minutes.set("5")
        self.var_map.set("Construction")
        self.var_seconds.set("360")
        self.var_gb_enemies.set("1")
        self.var_gb_teammates.set("0")
        self._update_bot_mode()

    def preset_gb44(self):
        # 4v4: 1 utama + 3 teman vs 4 musuh (butuh 7 akun dummy terdaftar)
        self.preset_gb()
        self.var_gb_enemies.set("4")
        self.var_gb_teammates.set("3")
        self._update_bot_mode()

    def preset_ai(self):
        self.var_bot_mode.set("ai")
        self.var_ai.set("4")
        self.var_seconds.set("60")
        self._update_bot_mode()

    def preset_public(self):
        self.var_bot_mode.set("auto")
        self.var_seconds.set("60")
        self._update_bot_mode()

    def preset_training(self):
        self.var_bot_mode.set("training")
        self.var_seconds.set("200")
        self._update_bot_mode()

    def on_run_bot_selected(self):
        acc = self.selected_account()
        if not acc:
            messagebox.showinfo("Jalankan bot", "Pilih akun di daftar dulu.")
            return
        self.ent_bot_user.delete(0, "end")
        self.ent_bot_user.insert(0, acc["id"])
        self.ent_bot_pass.delete(0, "end")
        self.ent_bot_pass.insert(0, acc.get("password", ""))
        self.var_bot_account.set("(ketik manual)")
        self._show_page("bot")
        self.on_run_bot()

    def _registered_dummies(self, exclude=None):
        out = []
        for a in self.store.dummies():
            if not a.get("registered"):
                continue
            if exclude and a.get("id") == exclude:
                continue
            out.append({
                "user": a["id"], "password": a.get("password", ""),
                "device": a.get("device") or None, "fp": a.get("fp") or None,
            })
        return out

    def _room_opts(self):
        try:
            kills = max(10, int(self.var_kills.get()))
            minutes = max(1, int(self.var_minutes.get()))
        except Exception:
            messagebox.showerror("Opsi", "Kills / menit harus angka.")
            return None
        return kills, minutes

    def _bot_jobs(self):
        """Susun job dari form. Balikkan dict {'kind': 'bot'|'gb', ...} atau None."""
        try:
            seconds = max(5.0, float(self.var_seconds.get()))
        except Exception:
            messagebox.showerror("Opsi", "Lama bot (detik) harus angka.")
            return None
        head = bool(self.var_head.get())
        try:
            delay = max(0.01, float(self.var_delay.get() or "0.08"))
            rng = max(1.0, float(self.var_range.get() or "80"))
        except Exception:
            messagebox.showerror("Opsi", "Jeda hit / jarak harus angka.")
            return None
        dmg = None
        if self.var_dmg.get().strip():
            try:
                dmg = float(self.var_dmg.get())
            except Exception:
                messagebox.showerror("Opsi", "Damage harus angka (atau kosong).")
                return None

        mode = self.var_bot_mode.get()
        kw = dict(
            nick=self.ent_bot_nick.get().strip(), seconds=seconds, dmg=dmg,
            delay=delay, range=rng, head=head, platform="pc", auto_start=True,
        )

        # ---- mode GB: akun utama + semua akun dummy di 1 room terkunci ----
        if mode == "gb":
            user = self.ent_bot_user.get().strip()
            pw = self.ent_bot_pass.get()
            if not user:
                utama = self.store.utama()
                if utama:
                    user, pw = utama["id"], pw or utama.get("password", "")
            if not user or not pw:
                messagebox.showwarning("GB", "Pilih/isi akun utama dulu (ID + password).")
                return None
            ro = self._room_opts()
            if ro is None:
                return None
            kills, minutes = ro
            avail = self._registered_dummies(exclude=user)
            try:
                n_enemy = max(1, int(self.var_gb_enemies.get() or "1"))
            except Exception:
                n_enemy = 1
            try:
                n_team = max(0, int(self.var_gb_teammates.get() or "0"))
            except Exception:
                n_team = 0
            if len(avail) < n_enemy:
                messagebox.showinfo(
                    "GB", "Butuh minimal %d akun dummy musuh (tim lawan), tersedia %d.\n"
                          "Buat + daftar akun dummy dulu di halaman Akun Dummy."
                          % (n_enemy, len(avail)))
                return None
            picked = avail[:n_enemy + n_team]
            dummies = []
            for i, d in enumerate(picked):
                dd = dict(d)
                dd["side"] = "enemy" if i < n_enemy else "team"
                dummies.append(dd)
            if len(picked) < n_enemy + n_team:
                self._append_log("SYS", "dummy tersedia %d, diminta %d musuh + %d teman (pakai yang ada)"
                                 % (len(avail), n_enemy, n_team))
            main_kw = dict(kw)
            main_kw.update(
                user=user, password=pw, gb=True, gb_max=0,
                gb_enemies=n_enemy, gb_teammates=n_team,
                title="GB EXP", map=self.var_map.get(), mode=mode_id(self.var_room_mode.get()),
                kills=kills, time_min=minutes,
                training_seconds=max(200.0, seconds),
            )
            return {"kind": "gb", "main": main_kw, "dummies": dummies}

        if mode == "ai":
            try:
                ai = max(1, min(8, int(self.var_ai.get())))
            except Exception:
                messagebox.showerror("Opsi", "Jumlah bot harus angka.")
                return None
            ro = self._room_opts()
            if ro is None:
                return None
            kills, minutes = ro
            kw.update(create=True, ai=ai, title="Bot GUI", map=self.var_map.get(),
                      mode=mode_id(self.var_room_mode.get()), kills=kills,
                      time_min=minutes)
        elif mode == "auto":
            kw.update(create=False, room="auto")
        elif mode == "room":
            rid = self.ent_bot_room.get().strip()
            if not rid:
                messagebox.showwarning("Mode room", "Isi ID room dulu (lihat daftar room di game).")
                return None
            kw.update(create=False, room=rid)
        elif mode == "training":
            kw.update(create=False, room="auto", training_only=True,
                      training_seconds=max(200.0, seconds))

        sel = self.var_bot_account.get()
        jobs = []
        if sel.startswith("Semua akun dummy"):
            accs = [a for a in self.store.dummies() if a.get("registered")]
            if not accs:
                messagebox.showinfo("Batch", "Belum ada akun dummy terdaftar.")
                return None
            for acc in accs:
                job = dict(kw)
                job["user"] = acc["id"]
                job["password"] = acc.get("password", "")
                jobs.append(job)
        else:
            user = self.ent_bot_user.get().strip()
            pw = self.ent_bot_pass.get()
            if not user or not pw:
                messagebox.showwarning("Akun", "Pilih akun atau isi ID dan password dulu.")
                return None
            job = dict(kw)
            job["user"] = user
            job["password"] = pw
            jobs.append(job)
        return {"kind": "bot", "jobs": jobs}

    # ---------------- peserta & sesi ----------------
    def _build_participants(self, spec):
        for w in self.participants_box.winfo_children():
            w.destroy()
        self._participants = {}
        self._active_participant = None
        rows = []
        if spec["kind"] == "gb":
            rows.append((spec["main"]["user"], "Utama", ACCENT))
            for d in spec["dummies"]:
                if d.get("side") == "team":
                    rows.append((d["user"], "Teman", GREEN))
                else:
                    rows.append((d["user"], "Musuh", RED))
        else:
            jobs = spec["jobs"]
            role = "Akun" if len(jobs) == 1 else "Antrean"
            for j in jobs:
                rows.append((j["user"], role, DIM))
        if not rows:
            tk.Label(self.participants_box, text="Belum ada sesi.", bg=PANEL,
                     fg=FAINT, font=font(9), anchor="w").pack(fill="x")
            return
        for user, role, color in rows:
            row = ParticipantRow(self.participants_box, user, role, color)
            row.pack(fill="x", pady=1)
            self._participants[user] = row

    def _set_active_participant(self, account):
        if account == self._active_participant:
            return
        self._active_participant = account
        for user, row in self._participants.items():
            row.set_active(user == account)

    def on_run_bot(self):
        if self.bot_running:
            return
        spec = self._bot_jobs()
        if not spec:
            return
        self.bot_running = True
        self.stop_event = threading.Event()
        self.stats = {}
        self._target.update({"hits": 0.0, "kills": 0.0, "exp_gain": 0.0,
                             "bots": 0.0, "remaining": 0.0, "total": 0.0})
        self._shown.update({"hits": 0.0, "kills": 0.0, "exp_gain": 0.0,
                            "bots": 0.0, "remaining": 0.0, "total": 0.0})
        self._label_text = {}
        self.prog.configure(value=0)
        self.spark.clear()
        self._last_spark_time = time.time()
        self._last_hits_for_spark = 0
        self.lbl_bot_phase.configure(text="Menyiapkan bot...")
        self.steps.set_phase("login")
        self._build_participants(spec)
        self.btn_run.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.session.update({
            "running": True, "started": time.time(), "phase": "login",
            "account": "", "shots": 0, "kills": 0, "exp": 0, "exp_gain": 0,
            "total": 0.0, "remaining": 0.0,
        })
        self._set_state("Berjalan", "running")
        if spec["kind"] == "gb":
            self._append_log("SYS", "mulai GB: utama %s + %d dummy (%s)" % (
                spec["main"]["user"],
                len(spec["dummies"]),
                ", ".join(d["user"] for d in spec["dummies"])))
            self._push_activity("SYS", "Mulai GB: %s + %d dummy" % (
                spec["main"]["user"], len(spec["dummies"])))
        else:
            self._append_log("SYS", "mulai bot: %d job, mode=%s" % (
                len(spec["jobs"]), self.var_bot_mode.get()))
            self._push_activity("SYS", "Mulai bot: %d job, mode %s" % (
                len(spec["jobs"]), self.var_bot_mode.get()))

        def worker():
            codes = []
            try:
                if spec["kind"] == "gb":
                    args = botmod.make_args(**spec["main"])
                    try:
                        code = botmod.run_gb(args, dummies=spec["dummies"],
                                             logger=self.botsink, stop_event=self.stop_event,
                                             on_stats=self.botstats)
                    except Exception as exc:
                        self.q.put(("log", "ERR", "GB error: %s" % exc))
                        code = 99
                    codes.append(code)
                else:
                    jobs = spec["jobs"]
                    for idx, job in enumerate(jobs, 1):
                        if self.stop_event.is_set():
                            break
                        if len(jobs) > 1:
                            self.q.put(("log", "SYS", "=== akun %d/%d: %s ===" % (
                                idx, len(jobs), job["user"])))
                        args = botmod.make_args(**job)
                        try:
                            code = botmod.run_bot(args, logger=self.botsink,
                                                  stop_event=self.stop_event,
                                                  on_stats=self.botstats)
                        except Exception as exc:
                            self.q.put(("log", "ERR", "bot error: %s" % exc))
                            code = 99
                        codes.append(code)
                        if code not in (0,):
                            self.q.put(("log", "ERR", "akun %s selesai dengan kode %s" % (
                                job["user"], code)))
                        if self.stop_event.is_set():
                            break
                        time.sleep(0.5)
            finally:
                self.q.put(("bot_done", codes))

        self.bot_thread = threading.Thread(target=worker, daemon=True)
        self.bot_thread.start()

    def on_stop_bot(self):
        if not self.bot_running:
            return
        self.stop_event.set()
        self._append_log("SYS", "menghentikan bot...")
        self.lbl_bot_phase.configure(text="Menghentikan...")

    def _bot_done(self):
        self.bot_running = False
        stopped = self.stop_event.is_set()
        self.session["running"] = False
        self.btn_run.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.prog.configure(value=100.0 if not stopped else self.prog["value"])
        if stopped:
            self.lbl_bot_phase.configure(text="Dihentikan.")
            self._set_state("Dihentikan", "idle")
        else:
            self.lbl_bot_phase.configure(text="Selesai.")
            self.steps.set_phase("selesai")
            self._set_state("Selesai", "ok")
        self._set_active_participant(None)
        self._append_log("SYS", "bot selesai")
        self._push_activity("SYS", "Sesi bot berakhir")
        # ambil profil terbaru yang ditulis bot ke accounts.json
        try:
            self.store.load()
        except Exception:
            pass
        self.profiles.clear()
        self.refresh_accounts()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
