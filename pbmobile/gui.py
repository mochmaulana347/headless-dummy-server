"""GUI Python (Tkinter) untuk PBMobile Headless.

Fitur:
  - Login manual ke pbmobile.ch, pilih peran akun utama / dummy
  - Buat akun dummy (ID + email acak tanpa verifikasi) dan daftar (otomatis
    lewat Playwright atau manual lewat browser)
  - Jalankan bot dengan beberapa mode (room AI vs bot, room publik, room
    tertentu, latihan akun baru, atau batch semua akun dummy) + tombol Stop
  - Log interaktif berwarna + animasi (spinner, pulse, progress bar, kilat
    saat hit/kill)

Jalankan dari folder repo:
    python -m pbmobile.gui
"""
import queue
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, simpledialog, ttk

from . import bot as botmod
from .accounts import AccountStore, ROLE_DUMMY, ROLE_UTAMA
from .protocol import AuthError, PMClient, make_device, make_fp, weapon_damage, weapon_item

SITE = "https://pbmobile.ch/"
SPINNER = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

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

# warna tema gelap
BG = "#0d1117"
PANEL = "#161b22"
FIELD = "#010409"
FG = "#e6edf3"
DIM = "#8b949e"
ACCENT = "#58a6ff"
GREEN = "#3fb950"
YELLOW = "#ffd166"
RED = "#ff7b72"

# warna per jenis baris log
TAG_COLORS = {
    "->": "#58a6ff",     # paket dikirim
    "<-": "#8b949e",     # paket diterima
    "!": RED,
    "BOT": "#c9d1d9",
    "KILL": YELLOW,
    "HIT": "#7ee787",
    "OK": GREEN,
    "GUI": "#79c0ff",
    "SYS": DIM,
    "ERR": RED,
}
TAG_BOLD = ("KILL", "ERR", "OK")
PROTO_TAGS = ("->", "<-")


def short_acct(acct):
    if not acct:
        return "(data akun kosong)"
    stats = acct.get("stats") or {}
    equip = acct.get("equip") or {}
    wname = equip.get("1") or "-"
    parts = [
        "nama: %s" % (acct.get("name") or acct.get("login") or "-"),
        "gold: %s" % acct.get("gold", 0),
        "cash: %s" % acct.get("cash", 0),
        "rank: %s" % stats.get("rank", 0),
        "exp: %s" % stats.get("exp", 0),
        "senjata: %s (%s, dmg %s)" % (wname, weapon_item(acct), weapon_damage(acct)),
    ]
    if acct.get("needNick"):
        parts.append("nick belum dipilih")
    return " | ".join(parts)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PBMobile Headless — Bot & Login")
        self.geometry("980x760")
        self.minsize(880, 640)
        self.configure(bg=BG)
        self.store = AccountStore()
        self.q = queue.Queue()
        self.busy = False              # proses login/daftar
        self.bot_running = False
        self.bot_thread = None
        self.stop_event = threading.Event()
        self.stats = {}
        self._last_hits = 0
        self._last_kills = 0
        self._spin_i = 0
        self._pulse_i = 0
        self._live_i = 0
        self._build_style()
        self._build_ui()
        self.refresh_accounts()
        self.after(80, self._pump)
        self.after(100, self._tick)
        self._set_status("Siap. Akun disimpan di: %s" % self.store.path)

    # ---------------- style ----------------
    def _build_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(".", background=BG, foreground=FG, fieldbackground=FIELD,
                     bordercolor="#30363d", darkcolor=BG, lightcolor=BG)
        st.configure("TFrame", background=BG)
        st.configure("Card.TFrame", background=PANEL)
        st.configure("TLabel", background=BG, foreground=FG)
        st.configure("Dim.TLabel", background=BG, foreground=DIM)
        st.configure("Head.TLabel", background=BG, foreground="#f0f6fc",
                     font=("TkDefaultFont", 15, "bold"))
        st.configure("TLabelframe", background=BG, foreground=ACCENT, relief="solid")
        st.configure("TLabelframe.Label", background=BG, foreground=ACCENT,
                     font=("TkDefaultFont", 10, "bold"))
        st.configure("TButton", background="#21262d", foreground=FG, padding=(10, 5),
                     borderwidth=1, focuscolor=BG)
        st.map("TButton",
               background=[("active", "#30363d"), ("disabled", "#161b22")],
               foreground=[("disabled", "#6e7681")])
        st.configure("Accent.TButton", background="#238636", foreground="#ffffff",
                     font=("TkDefaultFont", 11, "bold"), padding=(14, 7))
        st.map("Accent.TButton",
               background=[("active", "#2ea043"), ("disabled", "#1b4721")],
               foreground=[("disabled", "#8b949e")])
        st.configure("Danger.TButton", background="#a83232", foreground="#ffffff",
                     font=("TkDefaultFont", 11, "bold"), padding=(14, 7))
        st.map("Danger.TButton",
               background=[("active", "#c93c3c"), ("disabled", "#3d1d1d")],
               foreground=[("disabled", "#7d5a5a")])
        st.configure("TEntry", fieldbackground=FIELD, foreground=FG,
                     insertcolor=FG, bordercolor="#30363d")
        st.configure("TCombobox", fieldbackground=FIELD, foreground=FG,
                     background="#21262d", arrowcolor=FG, bordercolor="#30363d")
        st.map("TCombobox", fieldbackground=[("readonly", FIELD)],
               foreground=[("readonly", FG)])
        st.configure("TSpinbox", fieldbackground=FIELD, foreground=FG,
                     arrowcolor=FG, bordercolor="#30363d")
        st.configure("TRadiobutton", background=BG, foreground=FG)
        st.map("TRadiobutton", background=[("active", BG)])
        st.configure("TCheckbutton", background=BG, foreground=FG)
        st.map("TCheckbutton", background=[("active", BG)])
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background="#161b22", foreground=DIM,
                     padding=(14, 7), font=("TkDefaultFont", 10))
        st.map("TNotebook.Tab",
               background=[("selected", "#21262d")],
               foreground=[("selected", "#f0f6fc")])
        st.configure("Treeview", background=FIELD, fieldbackground=FIELD,
                     foreground=FG, rowheight=24, bordercolor="#30363d")
        st.configure("Treeview.Heading", background="#21262d", foreground=FG)
        st.map("Treeview", background=[("selected", "#1f6feb")],
               foreground=[("selected", "#ffffff")])
        st.configure("Horizontal.TProgressbar", background=GREEN,
                     troughcolor=PANEL, bordercolor="#30363d", lightcolor=GREEN,
                     darkcolor=GREEN)
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", "#1f6feb")

    # ---------------- UI ----------------
    def _build_ui(self):
        head = ttk.Frame(self, padding=(12, 8))
        head.pack(fill="x")
        ttk.Label(head, text="PBMobile Headless", style="Head.TLabel").pack(side="left")
        ttk.Label(head, text="  bot & akun untuk pbmobile.ch", style="Dim.TLabel").pack(side="left", pady=(4, 0))
        right = ttk.Frame(head)
        right.pack(side="right")
        self.lbl_status = ttk.Label(right, text="", style="Dim.TLabel")
        self.lbl_status.pack(side="right", padx=(8, 0))
        self.lbl_spin = tk.Label(right, text="", bg=BG, fg=ACCENT, font=("TkDefaultFont", 13))
        self.lbl_spin.pack(side="right")
        self.lbl_dot = tk.Label(right, text="●", bg=BG, fg="#484f58", font=("TkDefaultFont", 10))
        self.lbl_dot.pack(side="right")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(0, 4))
        self.tab_login = ttk.Frame(self.nb, padding=12)
        self.tab_dummy = ttk.Frame(self.nb, padding=12)
        self.tab_bot = ttk.Frame(self.nb, padding=12)
        self.tab_list = ttk.Frame(self.nb, padding=12)
        self.nb.add(self.tab_login, text="Login")
        self.nb.add(self.tab_dummy, text="Akun Dummy")
        self.nb.add(self.tab_bot, text="▶ Jalankan Bot")
        self.nb.add(self.tab_list, text="Daftar Akun")
        self._build_login_tab()
        self._build_dummy_tab()
        self._build_bot_tab()
        self._build_list_tab()
        self._build_log_panel()

    def _build_login_tab(self):
        f = self.tab_login
        ttk.Label(f, text="Login manual ke server pbmobile.ch",
                  font=("TkDefaultFont", 11, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        ttk.Label(f, text="ID akun").grid(row=1, column=0, sticky="w", pady=4)
        self.ent_login_id = ttk.Entry(f, width=34)
        self.ent_login_id.grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(f, text="Password").grid(row=2, column=0, sticky="w", pady=4)
        self.ent_login_pw = ttk.Entry(f, width=34, show="*")
        self.ent_login_pw.grid(row=2, column=1, sticky="w", pady=4)

        ttk.Label(f, text="Peran akun").grid(row=3, column=0, sticky="w", pady=4)
        rolef = ttk.Frame(f)
        rolef.grid(row=3, column=1, sticky="w", pady=4)
        self.var_role = tk.StringVar(value=ROLE_UTAMA)
        ttk.Radiobutton(rolef, text="Akun utama", value=ROLE_UTAMA, variable=self.var_role).pack(side="left")
        ttk.Radiobutton(rolef, text="Dummy", value=ROLE_DUMMY, variable=self.var_role).pack(side="left", padx=(12, 0))

        self.var_save = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Simpan ke daftar akun", variable=self.var_save).grid(
            row=4, column=1, sticky="w", pady=4)

        btns = ttk.Frame(f)
        btns.grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 6))
        self.btn_login = ttk.Button(btns, text="Login ke pbmobile.ch", command=self.on_login)
        self.btn_login.pack(side="left")
        ttk.Button(btns, text="Atur nick", command=self.on_set_nick).pack(side="left", padx=8)
        ttk.Button(btns, text="Buka pbmobile.ch", command=lambda: webbrowser.open(SITE)).pack(side="left", padx=8)
        ttk.Button(btns, text="Isi dari akun utama", command=self.fill_utama).pack(side="left")

        self.lbl_login_result = ttk.Label(f, text="Belum login.", wraplength=820, justify="left")
        self.lbl_login_result.grid(row=6, column=0, columnspan=3, sticky="w", pady=8)
        ttk.Label(f, text=(
            "Login cukup ID + password lewat WebSocket (tanpa browser). Peran 'utama' hanya satu —\n"
            "akun utama lama otomatis jadi dummy. Akun baru perlu pilih nick dan selesai latihan 3 menit\n"
            "(bisa lewat tab Jalankan Bot → mode Latihan)."
        ), style="Dim.TLabel", justify="left").grid(row=7, column=0, columnspan=3, sticky="w", pady=(8, 0))

    def _build_dummy_tab(self):
        f = self.tab_dummy
        ttk.Label(f, text="Buat akun dummy (email tidak perlu verifikasi)",
                  font=("TkDefaultFont", 11, "bold")).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        ttk.Label(f, text=(
            "Server pbmobile.ch mewajibkan captcha Cloudflare Turnstile saat pendaftaran.\n"
            "Mode otomatis memakai Playwright (opsional):  pip install playwright  lalu  playwright install chromium\n"
            "Kalau belum ada Playwright, pakai mode manual: kredensial disalin, daftar lewat browser, lalu cek login."
        ), style="Dim.TLabel", justify="left").grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 10))

        ttk.Label(f, text="Jumlah akun dummy").grid(row=2, column=0, sticky="w", pady=4)
        self.var_count = tk.StringVar(value="1")
        ttk.Spinbox(f, from_=1, to=100, width=6, textvariable=self.var_count).grid(row=2, column=1, sticky="w", pady=4)

        btns = ttk.Frame(f)
        btns.grid(row=3, column=0, columnspan=4, sticky="w", pady=10)
        self.btn_gen = ttk.Button(btns, text="Generate kredensial dummy", command=self.on_generate)
        self.btn_gen.pack(side="left")
        self.btn_auto = ttk.Button(btns, text="Daftar otomatis (Playwright)", command=self.on_auto_register)
        self.btn_auto.pack(side="left", padx=8)
        self.btn_manual = ttk.Button(btns, text="Daftar manual lewat browser", command=self.on_manual_register)
        self.btn_manual.pack(side="left", padx=8)
        self.btn_check = ttk.Button(btns, text="Cek login & simpan", command=self.on_check_selected)
        self.btn_check.pack(side="left", padx=8)

        self.lbl_dummy = ttk.Label(f, text="", wraplength=820, justify="left", foreground=GREEN)
        self.lbl_dummy.grid(row=4, column=0, columnspan=4, sticky="w", pady=8)

        self.txt_dummy = tk.Text(f, height=12, width=100, bg=FIELD, fg=FG,
                                 insertbackground=FG, relief="flat", font=("Consolas", 9))
        self.txt_dummy.grid(row=5, column=0, columnspan=4, sticky="nsew", pady=6)
        f.rowconfigure(5, weight=1)
        f.columnconfigure(3, weight=1)

    def _build_bot_tab(self):
        f = self.tab_bot
        f.columnconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)

        # --- pilih akun ---
        accf = ttk.LabelFrame(f, text="1. Akun", padding=8)
        accf.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(accf, text="Pilih akun").grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.var_bot_account = tk.StringVar(value="(ketik manual)")
        self.cmb_bot_account = ttk.Combobox(accf, textvariable=self.var_bot_account,
                                            state="readonly", width=42)
        self.cmb_bot_account.grid(row=0, column=1, sticky="w")
        self.cmb_bot_account.bind("<<ComboboxSelected>>", self._on_pick_bot_account)
        ttk.Label(accf, text="ID").grid(row=0, column=2, sticky="e", padx=(14, 4))
        self.ent_bot_user = ttk.Entry(accf, width=18)
        self.ent_bot_user.grid(row=0, column=3, sticky="w")
        ttk.Label(accf, text="Password").grid(row=0, column=4, sticky="e", padx=(10, 4))
        self.ent_bot_pass = ttk.Entry(accf, width=18, show="*")
        self.ent_bot_pass.grid(row=0, column=5, sticky="w")
        ttk.Label(accf, text="Nick (opsional)").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.ent_bot_nick = ttk.Entry(accf, width=18)
        self.ent_bot_nick.grid(row=1, column=1, sticky="w", pady=(6, 0))

        # --- mode bot ---
        modef = ttk.LabelFrame(f, text="2. Mode bot", padding=8)
        modef.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.var_bot_mode = tk.StringVar(value="ai")
        modes = [
            ("gb", "GB — room khusus: akun utama nembak akun dummy (cari EXP, tanpa orang random)"),
            ("ai", "Room AI — bikin room sendiri lalu main lawan bot"),
            ("auto", "Room publik — otomatis masuk room yang sedang menunggu"),
            ("room", "Room tertentu — masuk ke ID room yang diisi"),
            ("training", "Latihan akun baru — partida 3 menit lawan bot untuk buka gerbang akun"),
        ]
        for i, (val, label) in enumerate(modes):
            ttk.Radiobutton(modef, text=label, value=val, variable=self.var_bot_mode,
                            command=self._update_bot_mode).grid(row=i, column=0, sticky="w", padx=(0, 12), pady=1)
        self.ent_bot_room = ttk.Entry(modef, width=12)
        ttk.Label(modef, text="ID room").grid(row=5, column=0, sticky="w", pady=(6, 0))
        self.ent_bot_room.grid(row=5, column=0, sticky="w", padx=(64, 0), pady=(6, 0))

        # --- opsi ---
        optf = ttk.LabelFrame(f, text="3. Opsi", padding=8)
        optf.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        for c in range(6):
            optf.columnconfigure(c, weight=1)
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

        ttk.Label(optf, text="Jumlah bot lawan").grid(row=0, column=0, sticky="w")
        self.sp_ai = ttk.Spinbox(optf, from_=1, to=8, width=6, textvariable=self.var_ai)
        self.sp_ai.grid(row=1, column=0, sticky="w", pady=(0, 6))
        ttk.Label(optf, text="Lama bot (detik)").grid(row=0, column=1, sticky="w")
        self.sp_seconds = ttk.Spinbox(optf, from_=10, to=900, increment=10, width=6, textvariable=self.var_seconds)
        self.sp_seconds.grid(row=1, column=1, sticky="w", pady=(0, 6))
        ttk.Label(optf, text="Map").grid(row=0, column=2, sticky="w")
        self.cmb_map = ttk.Combobox(optf, values=MAPS, textvariable=self.var_map, state="readonly", width=14)
        self.cmb_map.grid(row=1, column=2, sticky="w", pady=(0, 6))
        ttk.Label(optf, text="Mode main").grid(row=0, column=3, sticky="w")
        self.cmb_room_mode = ttk.Combobox(optf, values=MODE_LABELS, textvariable=self.var_room_mode,
                                          state="readonly", width=18)
        self.cmb_room_mode.grid(row=1, column=3, sticky="w", pady=(0, 6))
        self.cmb_room_mode.bind("<<ComboboxSelected>>", self._on_room_mode_change)
        ttk.Label(optf, text="Kills").grid(row=0, column=4, sticky="w")
        self.sp_kills = ttk.Spinbox(optf, from_=10, to=200, increment=10, width=6, textvariable=self.var_kills)
        self.sp_kills.grid(row=1, column=4, sticky="w", pady=(0, 6))
        ttk.Label(optf, text="Menit match").grid(row=0, column=5, sticky="w")
        self.sp_minutes = ttk.Spinbox(optf, from_=1, to=20, width=6, textvariable=self.var_minutes)
        self.sp_minutes.grid(row=1, column=5, sticky="w", pady=(0, 6))

        ttk.Label(optf, text="Damage (kosong = auto)").grid(row=2, column=0, sticky="w")
        self.ent_dmg = ttk.Entry(optf, width=8, textvariable=self.var_dmg)
        self.ent_dmg.grid(row=3, column=0, sticky="w", pady=(0, 4))
        ttk.Label(optf, text="Jeda hit (detik)").grid(row=2, column=1, sticky="w")
        self.ent_delay = ttk.Entry(optf, width=8, textvariable=self.var_delay)
        self.ent_delay.grid(row=3, column=1, sticky="w", pady=(0, 4))
        ttk.Label(optf, text="Jarak maks (m)").grid(row=2, column=2, sticky="w")
        self.ent_range = ttk.Entry(optf, width=8, textvariable=self.var_range)
        self.ent_range.grid(row=3, column=2, sticky="w", pady=(0, 4))
        self.chk_head = ttk.Checkbutton(optf, text="Sisipkan headshot", variable=self.var_head)
        self.chk_head.grid(row=3, column=3, columnspan=2, sticky="w", pady=(0, 4))
        self.var_gb_enemies = tk.StringVar(value="1")
        self.var_gb_teammates = tk.StringVar(value="0")
        ttk.Label(optf, text="Dummy musuh (min 1)").grid(row=2, column=5, sticky="w")
        self.sp_gb_enemies = ttk.Spinbox(optf, from_=1, to=8, width=6, textvariable=self.var_gb_enemies)
        self.sp_gb_enemies.grid(row=3, column=5, sticky="w", pady=(0, 4))
        ttk.Label(optf, text="Dummy teman (se tim utama)").grid(row=4, column=0, sticky="w")
        self.sp_gb_teammates = ttk.Spinbox(optf, from_=0, to=7, width=6, textvariable=self.var_gb_teammates)
        self.sp_gb_teammates.grid(row=4, column=1, sticky="w")
        ttk.Label(optf, text="GB: akun utama bikin room terkunci (sandi acak), dummy masuk sesuai peran — "
                             "musuh di tim lawan (dihitung kill-nya), teman di tim utama (buat penuhi syarat "
                             "minimal pemain, mis. 4v4 = 3 teman + 4 musuh). Tidak ada pemain random.\n"
                             "Room AI/GB memakai map, mode, kills, menit. Latihan memakai durasi ±200 detik.",
                  style="Dim.TLabel", justify="left").grid(row=5, column=0, columnspan=6, sticky="w", pady=(2, 0))

        # --- tombol + preset ---
        actf = ttk.Frame(f)
        actf.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.btn_run = ttk.Button(actf, text="▶  Jalankan Bot", style="Accent.TButton", command=self.on_run_bot)
        self.btn_run.pack(side="left")
        self.btn_stop = ttk.Button(actf, text="■  Stop", style="Danger.TButton", command=self.on_stop_bot,
                                   state="disabled")
        self.btn_stop.pack(side="left", padx=8)
        ttk.Label(actf, text="Preset cepat:", style="Dim.TLabel").pack(side="left", padx=(16, 6))
        ttk.Button(actf, text="💰 GB 1v1", command=self.preset_gb).pack(side="left", padx=3)
        ttk.Button(actf, text="💰 GB 4v4", command=self.preset_gb44).pack(side="left", padx=3)
        ttk.Button(actf, text="⚡ AI 60s", command=self.preset_ai).pack(side="left", padx=3)
        ttk.Button(actf, text="🌐 Publik", command=self.preset_public).pack(side="left", padx=3)
        ttk.Button(actf, text="🎓 Latihan", command=self.preset_training).pack(side="left", padx=3)

        # --- status live ---
        statf = ttk.LabelFrame(f, text="Status bot", padding=8)
        statf.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.lbl_bot_phase = ttk.Label(statf, text="Belum jalan.")
        self.lbl_bot_phase.grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
        self.lbl_hits = ttk.Label(statf, text="Hit: 0")
        self.lbl_hits.grid(row=1, column=0, sticky="w")
        self.lbl_kills = ttk.Label(statf, text="Kill: 0")
        self.lbl_kills.grid(row=1, column=1, sticky="w", padx=16)
        self.lbl_bots = ttk.Label(statf, text="Bot host: 0")
        self.lbl_bots.grid(row=1, column=2, sticky="w", padx=16)
        self.lbl_remain = ttk.Label(statf, text="sisa -", style="Dim.TLabel")
        self.lbl_remain.grid(row=1, column=3, sticky="w", padx=16)
        self.prog = ttk.Progressbar(statf, mode="determinate", maximum=100)
        self.prog.grid(row=2, column=0, columnspan=5, sticky="ew", pady=(8, 0))
        statf.columnconfigure(3, weight=1)
        self._update_bot_mode()

    def _build_list_tab(self):
        f = self.tab_list
        cols = ("id", "role", "email", "status", "last")
        self.accounts_view = ttk.Treeview(f, columns=cols, show="headings", height=14)
        for c, title, w in (
            ("id", "ID", 150), ("role", "Peran", 80), ("email", "Email", 260),
            ("status", "Terdaftar", 90), ("last", "Terakhir login", 150),
        ):
            self.accounts_view.heading(c, text=title)
            self.accounts_view.column(c, width=w, anchor="w")
        self.accounts_view.pack(fill="both", expand=True)
        self.accounts_view.bind("<Double-1>", lambda e: self.on_login_selected())

        btns = ttk.Frame(f)
        btns.pack(fill="x", pady=(10, 0))
        ttk.Button(btns, text="Login akun terpilih", command=self.on_login_selected).pack(side="left")
        ttk.Button(btns, text="Jadikan akun utama", command=lambda: self.on_set_role(ROLE_UTAMA)).pack(side="left", padx=8)
        ttk.Button(btns, text="Jadikan dummy", command=lambda: self.on_set_role(ROLE_DUMMY)).pack(side="left")
        ttk.Button(btns, text="Salin ID & password", command=self.on_copy_selected).pack(side="left", padx=8)
        ttk.Button(btns, text="Jalankan bot akun ini", command=self.on_run_bot_selected).pack(side="left", padx=8)
        ttk.Button(btns, text="Hapus akun", command=self.on_delete_selected).pack(side="left")
        ttk.Button(btns, text="Muat ulang", command=self.refresh_accounts).pack(side="right")

    def _build_log_panel(self):
        logf = ttk.LabelFrame(self, text="Log (interaktif)", padding=6)
        logf.pack(fill="both", expand=False, padx=10, pady=(0, 10))
        bar = ttk.Frame(logf)
        bar.pack(fill="x", pady=(0, 4))
        self.lbl_live = tk.Label(bar, text="○ idle", bg=BG, fg="#484f58",
                                 font=("Consolas", 9, "bold"))
        self.lbl_live.pack(side="left")
        self.var_autoscroll = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Auto-scroll", variable=self.var_autoscroll).pack(side="left", padx=(12, 4))
        self.var_show_proto = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Tampilkan paket protokol", variable=self.var_show_proto).pack(side="left", padx=4)
        ttk.Button(bar, text="Salin log", command=self.copy_log).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="Bersihkan", command=self.clear_log).pack(side="right")

        wrap = ttk.Frame(logf)
        wrap.pack(fill="both", expand=True)
        self.logbox = tk.Text(wrap, height=13, bg=FIELD, fg=FG, relief="flat",
                              insertbackground=FG, wrap="word", font=("Consolas", 9),
                              padx=8, pady=6)
        self.logbox.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(wrap, command=self.logbox.yview)
        sb.pack(side="right", fill="y")
        self.logbox.configure(yscrollcommand=sb.set)
        for tag, color in TAG_COLORS.items():
            self.logbox.tag_configure(tag, foreground=color,
                                      font=("Consolas", 9, "bold") if tag in TAG_BOLD else ("Consolas", 9))
        self.logbox.tag_configure("time", foreground="#484f58", font=("Consolas", 9))
        self.logbox.tag_configure("flash", background="#1f3350")
        self.logbox.configure(state="disabled")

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
                    self._login_done(item[1])
                elif kind == "info":
                    messagebox.showinfo(item[1], item[2])
                elif kind == "error":
                    messagebox.showerror(item[1], item[2])
                elif kind == "busy":
                    self._set_busy(item[1])
                elif kind == "label":
                    self.lbl_dummy.configure(text=item[1])
                elif kind == "stats":
                    self._apply_stats(item[1])
                elif kind == "bot_done":
                    self._bot_done()
        except queue.Empty:
            pass
        self.after(80, self._pump)

    def _tick(self):
        """Animasi: spinner, titik berdenyut, indikator LIVE, progress."""
        if self.bot_running:
            self._spin_i = (self._spin_i + 1) % len(SPINNER)
            self.lbl_spin.configure(text=SPINNER[self._spin_i], fg=ACCENT)
            self._pulse_i = (self._pulse_i + 1) % 10
            self.lbl_dot.configure(text="●", fg=GREEN if self._pulse_i < 5 else "#1b4721")
            self._live_i ^= 1
            self.lbl_live.configure(text="● LIVE" if self._live_i else "○ LIVE",
                                    fg=GREEN if self._live_i else "#1b4721")
        else:
            self.lbl_spin.configure(text="")
            self.lbl_dot.configure(text="●", fg="#484f58")
            self.lbl_live.configure(text="○ idle", fg="#484f58")
        self.after(100, self._tick)

    def _flash(self, widget, color=YELLOW):
        try:
            widget.configure(foreground=color)
            self.after(220, lambda w=widget: w.winfo_exists() and w.configure(foreground=FG))
        except Exception:
            pass

    def _apply_stats(self, st):
        self.stats = st
        acct = st.get("account") or "-"
        phase = st.get("phase") or "-"
        msg = st.get("message") or ""
        self.lbl_bot_phase.configure(text="Akun %s • %s%s" % (acct, phase, (" • " + msg) if msg else ""))
        shots = int(st.get("shots") or 0)
        kills = int(st.get("kills") or 0)
        bots = int(st.get("bots") or 0)
        if shots != self._last_hits:
            self._last_hits = shots
            self._flash(self.lbl_hits, "#7ee787")
        if kills != self._last_kills:
            self._last_kills = kills
            self._flash(self.lbl_kills, YELLOW)
        self.lbl_hits.configure(text="Hit: %d" % shots)
        self.lbl_kills.configure(text="Kill: %d" % kills)
        self.lbl_bots.configure(text="Bot host: %d" % bots)
        total = float(st.get("total") or 0)
        rem = float(st.get("remaining") or 0)
        if total > 0:
            pct = max(0.0, min(100.0, 100.0 * (1.0 - rem / total)))
            self.prog.configure(value=pct)
            self.lbl_remain.configure(text="sisa %.1fs" % max(0.0, rem))

    def _append_log(self, tag, text):
        if tag in PROTO_TAGS and not self.var_show_proto.get():
            return
        ts = time.strftime("%H:%M:%S")
        if len(text) > 420:
            text = text[:420] + "…"
        self.logbox.configure(state="normal")
        start = self.logbox.index("end-1c")
        self.logbox.insert("end", "%s " % ts, ("time",))
        self.logbox.insert("end", "%s " % tag.rjust(3), (tag if tag in TAG_COLORS else "BOT",))
        self.logbox.insert("end", text + "\n", (tag if tag in TAG_COLORS else "BOT",))
        if tag in ("KILL", "HIT", "OK", "ERR"):
            end = self.logbox.index("end-1c")
            self.logbox.tag_add("flash", start, end)
            self.after(260, lambda s=start, e=end: self._unflash(s, e))
        if int(self.logbox.index("end-1c").split(".")[0]) > 700:
            self.logbox.delete("1.0", "120.0")
        if self.var_autoscroll.get():
            self.logbox.see("end")
        self.logbox.configure(state="disabled")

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
        self.logbox.configure(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.configure(state="disabled")

    def _set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for w in (self.btn_login, self.btn_gen, self.btn_auto, self.btn_manual, self.btn_check):
            try:
                w.configure(state=state)
            except Exception:
                pass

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

    # ---------------- akun ----------------
    def refresh_accounts(self):
        if not self.accounts_view:
            return
        for i in self.accounts_view.get_children():
            self.accounts_view.delete(i)
        for acc in self.store.accounts:
            self.accounts_view.insert("", "end", values=(
                acc.get("id"), "UTAMA" if acc.get("role") == ROLE_UTAMA else "dummy",
                acc.get("email", ""), "ya" if acc.get("registered") else "belum",
                acc.get("last_login", ""),
            ))
        # combobox akun di tab bot
        vals = ["(ketik manual)", "★ Semua akun dummy (batch)"]
        for acc in self.store.accounts:
            mark = "★" if acc.get("role") == ROLE_UTAMA else "•"
            vals.append("%s %s [%s]%s" % (mark, acc.get("id"),
                                         "utama" if acc.get("role") == ROLE_UTAMA else "dummy",
                                         "" if acc.get("registered") else " (belum daftar)"))
        if hasattr(self, "cmb_bot_account"):
            self.cmb_bot_account.configure(values=vals)
            if self.var_bot_account.get() not in vals:
                self.var_bot_account.set(vals[0])
        utama = self.store.utama()
        self.set_status("Akun utama: %s | total: %d | %s" % (
            utama.get("id") if utama else "(belum ada)", len(self.store.accounts), self.store.path))

    def selected_account(self):
        sel = self.accounts_view.selection() if self.accounts_view else ()
        if not sel:
            return None
        vals = self.accounts_view.item(sel[0], "values")
        return self.store.find(vals[0]) if vals else None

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
            self.q.put(("login_ok", acct))

        self.run_bg(job, "Login gagal")

    def _login_done(self, acct):
        self.lbl_login_result.configure(text="Login OK — " + short_acct(acct))
        self.log("OK", "login sukses: " + short_acct(acct))

    def on_set_nick(self):
        login = self.ent_login_id.get().strip()
        pw = self.ent_login_pw.get()
        if not login or not pw:
            messagebox.showwarning("Atur nick", "Isi ID dan password dulu.")
            return
        nick = simpledialog.askstring("Atur nick", "Nick baru (2-16 huruf/angka/spasi):", parent=self)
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
            self.q.put(("login_ok", acct))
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
            self.q.put(("login_ok", acct))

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

    def _set_dummy_text(self, text):
        self.txt_dummy.delete("1.0", "end")
        self.txt_dummy.insert("1.0", text)

    def _unregistered(self):
        return [a for a in self.store.dummies() if not a.get("registered")]

    def on_auto_register(self):
        pending = self._unregistered()
        if not pending:
            messagebox.showinfo("Akun dummy", "Tidak ada akun dummy yang belum terdaftar.\n"
                                              "Klik 'Generate kredensial dummy' dulu.")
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
                "Atau pakai tombol 'Daftar manual lewat browser'.")
            return

        def job():
            from . import captcha
            ok = 0
            gagal = 0
            with captcha.TurnstileSession() as sess:
                for i, acc in enumerate(pending, 1):
                    self.q.put(("label", "Mendaftarkan %d/%d: %s..." % (i, len(pending), acc["id"])))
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
        self.log("OK", "daftar OK %s -> %s" % (acc["id"], short_acct(acct)))
        return acct

    def on_manual_register(self):
        pending = self._unregistered()
        if not pending:
            pending = [self.store.generate_dummy()]
        acc = pending[0]
        text = "ID: %s\nEmail: %s\nPassword: %s" % (acc["id"], acc["email"], acc["password"])
        self._set_dummy_text(text)
        try:
            self.clipboard_clear()
            self.clipboard_append("%s\n%s\n%s" % (acc["id"], acc["email"], acc["password"]))
        except Exception:
            pass
        self.q.put(("label", "Kredensial disalin ke clipboard. Daftar di browser (DAFTAR), pakai email bebas — "
                             "tidak perlu verifikasi. Setelah itu klik 'Cek login & simpan'."))
        webbrowser.open(SITE)

    def on_check_selected(self):
        acc = self.selected_account() or (self._unregistered() or [None])[0]
        if not acc:
            messagebox.showinfo("Cek login", "Pilih akun di tab 'Daftar Akun' dulu.")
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
            self.store.upsert(login, pw, role=acc.get("role") or ROLE_DUMMY, device=device, fp=fp,
                              registered=True, note="", last_login=time.strftime("%Y-%m-%d %H:%M:%S"))
            self.q.put(("login_ok", acct))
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
        if messagebox.askyesno("Hapus akun", "Hapus %s dari daftar? (akun di server tidak terhapus)" % acc["id"]):
            self.store.remove(acc["id"])
            self.refresh_accounts()

    # ---------------- bot tab ----------------
    def _update_bot_mode(self):
        mode = self.var_bot_mode.get()
        is_ai = mode == "ai"
        is_gb = mode == "gb"
        room_opts = mode in ("ai", "gb")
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
        if val.startswith("(ketik manual)") or val.startswith("★"):
            return
        parts = val.split()
        if len(parts) >= 2:
            acc = self.store.find(parts[1])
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
        self.var_seconds.set("300")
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
        self.nb.select(self.tab_bot)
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
                          "Buat + daftar akun dummy dulu di tab 'Akun Dummy'."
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
                      mode=mode_id(self.var_room_mode.get()), kills=kills, time_min=minutes)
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
        if sel.startswith("★"):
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

    def on_run_bot(self):
        if self.bot_running:
            return
        spec = self._bot_jobs()
        if not spec:
            return
        self.bot_running = True
        self.stop_event = threading.Event()
        self._last_hits = 0
        self._last_kills = 0
        self.prog.configure(value=0)
        self.lbl_hits.configure(text="Hit: 0")
        self.lbl_kills.configure(text="Kill: 0")
        self.lbl_bots.configure(text="Bot host: 0")
        self.lbl_remain.configure(text="sisa -")
        self.lbl_bot_phase.configure(text="Menyiapkan bot...")
        self.btn_run.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        if spec["kind"] == "gb":
            self._append_log("SYS", "mulai GB: utama %s + %d dummy (%s)" % (
                spec["main"]["user"],
                len(spec["dummies"]),
                ", ".join(d["user"] for d in spec["dummies"])))
        else:
            self._append_log("SYS", "mulai bot: %d job, mode=%s" % (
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
                                                  stop_event=self.stop_event, on_stats=self.botstats)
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
        self.btn_run.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.prog.configure(value=0)
        self.lbl_remain.configure(text="sisa -")
        self.lbl_bot_phase.configure(text="Selesai. Siap dijalankan lagi.")
        self._append_log("SYS", "bot selesai")


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
