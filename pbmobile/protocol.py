"""Protokol server PBMobile (pbmobile.ch).

Semua yang ada di sini diambil dari client web resmi pbmobile.ch:
  - Lobby  : wss://pbmobile.ch/ws  (JSON, dengan keepalive {t:'pg'} -> {t:'po'})
  - Battle : wss://<edge>/b<N>?k=<kunci>  (JSON + frame biner "st")

Alur singkat:
  1. Lobby: kirim {t:'hello', login, pw, ...} atau {t:'hello', register:true, email, ts}
     -> server balas {t:'welcome', sid, tok, acct, ...} atau {t:'authfail', text}
  2. Lobby: {t:'rooms'} -> daftar room; {t:'create', room:{...}}; {t:'join', id};
     host mengirim {t:'start'} -> server mengirim {t:'start', room, battle:{u, k}}
  3. Battle: connect ke battle.u + '?k=' + battle.k, kirim hello/resume dengan bk=k,
     kirim {t:'loaded'}, lalu kirim state posisi biner (st) rutin dan
     {t:'hit', target, from, dmg, ...} saat "nembak".
"""
import json
import math
import os
import random
import re
import struct
import threading
import time
import urllib.parse
import uuid

from .ws import UA, UA_MOBILE, WS, WSError

LOBBY_URL = os.environ.get("PB_URL", "wss://pbmobile.ch/ws")
EDGE_RE = re.compile(r"^wss://[\w.-]+/ws$")
# versi build yang dipakai client web saat file ini ditulis (dari net.js & bundle.js)
BUILD_LOBBY = "34b79e0741"
BUILD_BATTLE = "0bb650b163"
PLATFORMS = ("pc", "mobile")

# Katalog senjata awal (id -> item id + damage), dari bundle.js pbmobile.ch.
WEAPONS = {
    "m4a1": {"item": 103060, "dmg": 26},
    "k2": {"item": 103004, "dmg": 27},
    "ak47": {"item": 103119, "dmg": 33},
    "aug": {"item": 103036, "dmg": 28},
    "k5": {"item": 202003, "dmg": 17},
    "m7": {"item": 301001, "dmg": 60},
    "k400": {"item": 407001, "dmg": 90},
}


class AuthError(Exception):
    """Login / daftar ditolak server (pesan dari server ada di .text)."""

    def __init__(self, text, need_captcha=False):
        super().__init__(text)
        self.text = text
        self.need_captcha = need_captcha


def make_device():
    return str(uuid.uuid4())


def make_fp():
    """Fingerprint gaya browser: '<hex>.<panjang>'."""
    h = "".join(random.choice("0123456789abcdef") for _ in range(8))
    return h + "." + str(random.randint(60, 110))


# --------------------------------------------------------------------------
# Frame biner "st" (posisi pemain). Format diambil dari net.js / bundle.js:
#   [1][float64 ts][uint8 jumlah entitas]
#   per entitas:
#     [uint8 panjang id][id]
#     [float32 x, y, z, yaw, pitch]
#     [uint8 flags: 1=crouch, 2=ground, 4=run]
#     [int8 mv.x*100][int8 mv.z*100]
#     [uint8 jenis senjata: 0 = string, 1 = angka]
#       0 -> [uint8 panjang][teks]   1 -> [uint32 id item senjata]
# Versi 2 = beberapa record st digabung: [2][uint16 jumlah]{[uint16 panjang][record]}
# --------------------------------------------------------------------------
def _clamp100(v):
    return max(-127, min(127, int(round(100.0 * float(v or 0)))))


def encode_st(ts, ents):
    ents = list(ents)[:40]
    out = bytearray()
    out.append(1)
    out += struct.pack("<d", float(ts or 0))
    out.append(len(ents))
    for e in ents:
        if isinstance(e.get("id"), (int, float)) and not isinstance(e.get("id"), bool):
            idb = str(int(e["id"])).encode()
        else:
            idb = str(e.get("id", "")).encode()[:40]
        out.append(len(idb))
        out += idb
        p = e.get("p") or [0, 0, 0]
        out += struct.pack(
            "<fffff",
            float(p[0]), float(p[1]), float(p[2]),
            float(e.get("y", e.get("yaw", 0)) or 0),
            float(e.get("pi", e.get("pitch", 0)) or 0),
        )
        flags = (1 if e.get("c") else 0) | (2 if e.get("g", 1) else 0) | (4 if e.get("r") else 0)
        out.append(flags)
        mv = e.get("mv") or [0, 0]
        out += struct.pack("<bb", _clamp100(mv[0]), _clamp100(mv[1]))
        w = e.get("w")
        if isinstance(w, (int, float)) and not isinstance(w, bool):
            out.append(1)
            out += struct.pack("<I", int(w) & 0xFFFFFFFF)
        else:
            wb = ("" if w is None else str(w)).encode()[:255]
            out.append(0)
            out.append(len(wb))
            out += wb
    return bytes(out)


def decode_st(data):
    """Balikkan daftar record {t:'st', ts, from, ents:[...]} dari frame biner."""
    data = bytes(data)
    out = []
    if not data:
        return out

    def read_record(pos):
        idlen = data[pos + 1]
        frm = data[pos + 2:pos + 2 + idlen].decode("utf-8", "replace")
        n = pos + 2 + idlen
        ts = struct.unpack_from("<d", data, n)[0]
        n += 8
        count = data[n]
        n += 1
        ents = []
        for _ in range(count):
            ln = data[n]
            n += 1
            eid = data[n:n + ln].decode("utf-8", "replace")
            n += ln
            x, y, z, yaw, pitch = struct.unpack_from("<fffff", data, n)
            n += 20
            flags = data[n]
            n += 1
            mv0, mv1 = struct.unpack_from("<bb", data, n)
            n += 2
            kind = data[n]
            n += 1
            if kind == 0:
                wl = data[n]
                n += 1
                weapon = data[n:n + wl].decode("utf-8", "replace")
                n += wl
            else:
                weapon = struct.unpack_from("<I", data, n)[0]
                n += 4
            ents.append({
                "id": eid, "p": [x, y, z], "y": yaw, "pi": pitch,
                "c": flags & 1, "g": (flags >> 1) & 1, "r": (flags >> 2) & 1,
                "mv": [mv0 / 100.0, mv1 / 100.0], "w": weapon,
            })
        return {"t": "st", "ts": ts, "from": frm, "ents": ents}, n

    try:
        ver = data[0]
        if ver == 1:
            rec, _ = read_record(0)
            out.append(rec)
        elif ver == 2:
            count = struct.unpack_from("<H", data, 1)[0]
            n = 3
            for _ in range(count):
                ln = struct.unpack_from("<H", data, n)[0]
                n += 2
                rec, _ = read_record(n)
                out.append(rec)
                n += ln
    except Exception:
        return out
    return out


def _log_default(tag, text):
    print("[%s] %s" % (tag, text))


class PMClient:
    """Client satu koneksi WebSocket (lobby atau battle)."""

    build = BUILD_LOBBY

    def __init__(self, device=None, fp=None, platform="pc", log=None, silent=False):
        self.device = device or make_device()
        self.fp = fp or make_fp()
        self.platform = platform if platform in PLATFORMS else "pc"
        if log is not None:
            self.log = log
        elif silent:
            self.log = lambda *a: None
        else:
            self.log = _log_default
        self.sid = None
        self.tok = None
        self.edge = None
        self.game = None
        self.acct = None
        self.room = None
        self.nick = None
        self.ws = None
        self.messages = []
        self.states = {}        # id entitas -> state terakhir
        self.state_time = {}    # id entitas -> waktu lokal terakhir terlihat
        self.closed_reason = None
        self._bin = True
        self._cond = threading.Condition()

    # ---------------- event dari socket ----------------
    def _on_close(self, reason):
        self.closed_reason = reason
        self.log("!", "koneksi tertutup: " + str(reason))
        with self._cond:
            self._cond.notify_all()

    def _on_text(self, text):
        try:
            msg = json.loads(text)
        except Exception:
            return
        t = msg.get("t")
        if t == "pg":                       # keepalive dari server
            try:
                self.ws.send_text('{"t":"po","s":' + json.dumps(msg.get("s")) + "}")
            except Exception:
                pass
            return
        if t == "welcome":
            self.sid = msg.get("sid") or self.sid
            self.tok = msg.get("tok") or self.tok
            if "bin" in msg:
                self._bin = bool(msg.get("bin"))
            edge = msg.get("edge")
            if isinstance(edge, str) and EDGE_RE.match(edge):
                self.edge = edge
            if msg.get("acct"):
                self.acct = msg["acct"]
            if msg.get("room"):
                self.room = msg["room"]
        elif t == "room":
            if msg.get("room"):
                self.room = msg["room"]
        elif t == "acct":
            if msg.get("acct"):
                self.acct = msg["acct"]
        elif t == "start":
            if msg.get("room"):
                self.room = msg["room"]
        if t == "sts":
            # server membungkus event lain (fx, kill, ktag, ktake, score, go, ...)
            items = [it for it in (msg.get("l") or []) if isinstance(it, dict)]
            with self._cond:
                for it in items:
                    if it.get("t") == "acct" and it.get("acct"):
                        self.acct = it["acct"]
                    self.messages.append(it)
                if len(self.messages) > 400:
                    self.messages = [m for m in self.messages if m.get("t") != "st"][-200:]
                self._cond.notify_all()
            self.log("<-", "sts[%s]" % ",".join(
                str(it.get("t")) for it in items[:8])[:240])
            return
        with self._cond:
            self.messages.append(msg)
            if len(self.messages) > 400:
                self.messages = [m for m in self.messages if m.get("t") != "st"][-200:]
            self._cond.notify_all()
        self.log("<-", text[:260])

    def _on_binary(self, data):
        for rec in decode_st(data):
            now = time.time()
            with self._cond:
                for e in rec["ents"]:
                    key = str(e["id"])
                    self.states[key] = e
                    self.state_time[key] = now
                self.messages.append(rec)
                if len(self.messages) > 400:
                    self.messages = [m for m in self.messages if m.get("t") != "st"][-200:]
                self._cond.notify_all()

    # ---------------- util inbox ----------------
    def drain(self, types=None):
        with self._cond:
            if types is None:
                self.messages.clear()
            else:
                if isinstance(types, str):
                    types = (types,)
                self.messages = [m for m in self.messages if m.get("t") not in types]

    def poll(self):
        """Ambil semua pesan JSON non-st yang belum dibaca."""
        with self._cond:
            out = [m for m in self.messages if m.get("t") != "st"]
            self.messages = [m for m in self.messages if m.get("t") == "st"]
        return out

    def wait_for(self, types, timeout=15.0, pred=None):
        if isinstance(types, str):
            types = (types,)
        types = tuple(types)
        end = time.time() + timeout
        with self._cond:
            while True:
                for i, m in enumerate(self.messages):
                    if m.get("t") in types and (pred is None or pred(m)):
                        return self.messages.pop(i)
                left = end - time.time()
                if left <= 0:
                    return None
                self._cond.wait(left)

    def call(self, msg, timeout=10.0):
        """Kirim pesan dengan 'req' dan tunggu balasan dengan req yang sama.

        Sama seperti NETC.call di client web: balasan dicocokkan lewat req,
        bukan lewat t (server kadang membalas dengan t lain, mis. acct).
        """
        req = random.randint(1, 1000000)
        payload = dict(msg)
        payload["req"] = req
        with self._cond:
            self.messages = [m for m in self.messages if m.get("req") != req]
        self._send(payload)
        end = time.time() + timeout
        with self._cond:
            while True:
                for i, m in enumerate(self.messages):
                    if m.get("req") == req:
                        return self.messages.pop(i)
                left = end - time.time()
                if left <= 0:
                    return None
                self._cond.wait(left)

    # ---------------- handshake ----------------
    def _hello(self, t="hello", sid=None, tok=None, nick=None, **extra):
        msg = {
            "t": t, "sid": sid, "tok": tok, "nick": nick,
            "plat": self.platform, "cross": False,
            "dev": self.device, "fp": self.fp,
            "sts": 1, "bin": 1, "bv": self.build,
        }
        for k, v in extra.items():
            if v is not None:
                msg[k] = v
        text = json.dumps(msg, separators=(",", ":"))
        self.ws.send_text(text)
        self.log("->", text[:260])
        return msg

    def _await_auth(self, timeout=20.0):
        m = self.wait_for(("welcome", "authfail"), timeout)
        if m is None:
            raise AuthError("Server tidak membalas (timeout %ss)." % timeout)
        if m.get("t") == "authfail":
            raise AuthError(m.get("text") or "Ditolak server.", need_captcha=bool(m.get("ts")))
        return m

    def _ua(self):
        return UA_MOBILE if self.platform == "mobile" else UA

    def connect_lobby(self, url=None, timeout=20.0):
        self.ws = WS(url or self.edge or LOBBY_URL, on_text=self._on_text,
                     on_binary=self._on_binary, on_close=self._on_close,
                     timeout=timeout, user_agent=self._ua())
        self.ws.connect()
        return self

    def login(self, login, pw, timeout=20.0):
        self.build = BUILD_LOBBY
        self.nick = login
        self._hello("hello", nick=login, login=login, pw=pw, register=False)
        return self._await_auth(timeout)

    def register(self, login, pw, email, ts="", timeout=25.0):
        self.build = BUILD_LOBBY
        self.nick = login
        self._hello("hello", nick=login, login=login, pw=pw, register=True,
                    email=email, ts=ts or "", src="direto")
        return self._await_auth(timeout)

    def resume_session(self, sid, tok, nick="", timeout=20.0):
        self.build = BUILD_LOBBY
        self._hello("resume", sid=sid, tok=tok, nick=nick)
        return self._await_auth(timeout)

    def close(self):
        if self.ws:
            self.ws.close()

    # ---------------- lobby ----------------
    def _send(self, obj):
        text = json.dumps(obj, separators=(",", ":"))
        self.ws.send_text(text)
        self.log("->", text[:260])

    def request_rooms(self, srv=None, timeout=10.0):
        self.drain(("rooms", "error"))
        msg = {"t": "rooms"}
        if srv:
            msg["srv"] = srv
        self._send(msg)
        m = self.wait_for(("rooms", "error"), timeout)
        if m is None:
            return []
        if m.get("t") == "error":
            raise RuntimeError(m.get("text") or "gagal ambil daftar room")
        return m.get("list") or []

    def request_acct(self, timeout=10.0):
        m = self.call({"t": "acct"}, timeout)
        if m and m.get("acct"):
            self.acct = m["acct"]
        return self.acct

    def report_result(self, mode="dm", win=0, kills=0, deaths=0, heads=0,
                      assists=0, missions=0, bots=0, secs=0, treino=False,
                      timeout=15.0):
        """Laporkan hasil match ke lobby; server membalas `result` + `acct` baru.

        Ini yang menambah EXP/gold di pbmobile.ch — client web mengirim paket
        `{t:'result', ...}` setelah kembali ke lobby (lihat client.js).
        """
        payload = {
            "t": "result", "mode": mode or "dm", "win": int(win),
            "kills": int(kills), "deaths": int(deaths), "heads": int(heads),
            "assists": int(assists), "missions": int(missions),
            "bots": int(bots), "secs": int(secs),
        }
        if treino:
            payload["treino"] = 1
        m = self.call(payload, timeout)
        if m and m.get("acct"):
            self.acct = m["acct"]
        return m

    def create_room(self, title="Dummy Bot Room", map_name="Downtown", mode="dm",
                    kills=20, time_min=10, pw="", srv=None, ai=0, enemies=4, dif=1,
                    balance=1, timeout=10.0):
        self.drain(("room", "error"))
        room = {
            "title": title, "pw": pw, "mode": mode, "kills": kills, "time": time_min,
            "map": map_name, "random": False,
            "lock": {"p": True, "s": True, "m": True, "t": True, "rpg": False},
            "obs": {"tp": False, "fc": False, "en": False, "hp": False},
            "joinBlock": False, "balance": balance, "ai": ai, "sp": "",
        }
        if ai:
            room["enemies"] = enemies
            room["dif"] = dif
        if srv:
            room["srv"] = srv
        self._send({"t": "create", "room": room})
        m = self.wait_for(("room", "error"), timeout)
        if m is None:
            raise RuntimeError("tidak ada balasan saat buat room")
        if m.get("t") == "error":
            raise RuntimeError(m.get("text") or "gagal buat room")
        if m.get("room"):
            self.room = m["room"]
        return self.room

    def join_room(self, room_id, pw=None, timeout=10.0):
        self.drain(("room", "error"))
        msg = {"t": "join", "id": room_id}
        if pw:
            msg["pw"] = pw
        self._send(msg)
        m = self.wait_for(("room", "error"), timeout)
        if m is None:
            raise RuntimeError("tidak ada balasan saat masuk room")
        if m.get("t") == "error":
            raise RuntimeError(m.get("text") or "gagal masuk room")
        if m.get("room"):
            self.room = m["room"]
        return self.room

    def set_ready(self, ready=True):
        self._send({"t": "set", "ready": bool(ready)})

    def start_match(self):
        self._send({"t": "start"})

    def leave_room(self):
        self._send({"t": "leave"})

    def check_nick(self, nick, timeout=8.0):
        """{t:'nickcheck'} -> {nick, err?}."""
        return self.call({"t": "nickcheck", "nick": nick}, timeout)

    def set_nick(self, nick, timeout=10.0):
        """{t:'setnick'} -> {acct} (dipakai akun baru yang belum punya nick)."""
        m = self.call({"t": "setnick", "nick": nick}, timeout)
        if m is None:
            raise RuntimeError("tidak ada balasan saat atur nick")
        if m.get("err"):
            raise RuntimeError(m["err"])
        if m.get("acct"):
            self.acct = m["acct"]
        return m

    def training_status(self, timeout=8.0):
        """Gerbang akun baru: {t:'tr_st', k:[]} -> tr (0/3 = bebas, 1 = wajib latihan, 2 = verifikasi)."""
        m = self.call({"t": "tr_st", "k": []}, timeout)
        if m is None:
            return None
        return m.get("tr")

    def start_training(self):
        """Mulai partida latihan 3 menit lawan bot (wajib sekali untuk akun baru)."""
        nonce = "".join(random.choice("0123456789abcdef") for _ in range(12))
        self._send({"t": "tr_go", "n": nonce, "k": []})
        self._send({"t": "jserr", "where": "tr", "msg": "sem integrity aimbot " + nonce})
        return nonce

    def wait_start(self, timeout=180.0, stop_event=None):
        """Tunggu match mulai.

        Balikkan (battle_url, battle_key, room). battle_url bisa None kalau
        server tidak memberi alamat battle terpisah (mis. room latihan) —
        pemanggil memakai self.edge atau LOBBY_URL sebagai gantinya.
        stop_event (threading.Event) bisa dipakai untuk membatalkan penantian.
        """
        end = time.time() + timeout
        started_room = None
        start_deadline = None
        while time.time() < end:
            if stop_event is not None and stop_event.is_set():
                raise TimeoutError("dihentikan")
            if start_deadline is not None and time.time() > start_deadline:
                return None, None, started_room
            left = 0.3
            if start_deadline is not None:
                left = max(0.05, min(left, start_deadline - time.time()))
            left = max(0.05, min(left, end - time.time()))
            m = self.wait_for(("start", "battle"), left)
            if m is None:
                continue
            battle = m.get("battle") or {}
            u, k = battle.get("u"), battle.get("k")
            if u and k:
                return u, k, (m.get("room") or self.room)
            if m.get("t") == "start":
                started_room = m.get("room") or self.room
                start_deadline = time.time() + 3.0
        if started_room is not None:
            return None, None, started_room
        raise TimeoutError("match tidak mulai (tidak ada pesan start/battle dari server)")


class BattleClient(PMClient):
    """Koneksi ke server battle (match) untuk satu pemain.

    Dua mode:
      - dengan battle_key  : connect ke battle.u + '?k=' + kunci (bv battle)
      - tanpa battle_key   : connect/resume ke lobby ws (dipakai match latihan
                             atau room yang belum memberi alamat battle)
    """

    build = BUILD_BATTLE

    def __init__(self, battle_url, battle_key, sid, tok, nick, device=None, fp=None,
                 platform="pc", log=None, silent=False, edge=None):
        super().__init__(device=device, fp=fp, platform=platform, log=log, silent=silent)
        self.key = battle_key
        if battle_key:
            sep = "&" if "?" in battle_url else "?"
            self.url = battle_url + sep + "k=" + urllib.parse.quote(str(battle_key))
        else:
            self.url = battle_url or edge or LOBBY_URL
        # halaman /jogo selalu pakai bv bundle.js, walaupun connect ke lobby/edge ws
        self.build = BUILD_BATTLE
        self.sid = sid
        self.tok = tok
        self.nick = nick
        self.pos = [0.0, 0.0, 0.0]
        self.yaw = 0.0
        self.pitch = 0.0
        self.weapon = 0
        self.dead = False

    def connect(self, timeout=20.0):
        self.ws = WS(self.url, on_text=self._on_text, on_binary=self._on_binary,
                     on_close=self._on_close, timeout=timeout, user_agent=self._ua())
        self.ws.connect()
        t = "resume" if (self.sid and self.tok) else "hello"
        extra = {"bk": self.key} if self.key else {}
        self._hello(t, sid=self.sid, tok=self.tok, nick=self.nick, **extra)
        m = self.wait_for(("welcome", "authfail"), timeout)
        if m is None:
            raise AuthError("battle tidak membalas (timeout)")
        if m.get("t") == "authfail":
            raise AuthError(m.get("text") or "battle ditolak server")
        # Client web mengirim {t:'ingame'} lalu menunggu pesan {t:'game'}
        # (kalau belum datang, diulang tiap ~8 detik).
        self.game = None
        for attempt in range(4):
            self._send({"t": "ingame"})
            g = self.wait_for("game", 8.0 if attempt == 0 else 7.0)
            if g is not None:
                self.game = g
                break
        return m

    def send_loaded(self):
        """Kabar bahwa aset sudah dimuat (client web mengirim ini setelah 'game')."""
        self._send({"t": "loaded"})

    def send_state(self, x=None, y=None, z=None, yaw=None, pitch=None, weapon=None,
                   crouch=0, ground=1, moving=0, run=0, ts=None, others=None):
        if x is not None:
            self.pos[0] = float(x)
        if y is not None:
            self.pos[1] = float(y)
        if z is not None:
            self.pos[2] = float(z)
        if yaw is not None:
            self.yaw = float(yaw)
        if pitch is not None:
            self.pitch = float(pitch)
        if weapon is not None:
            self.weapon = weapon
        ents = [{
            "id": self.sid or "",
            "p": [round(self.pos[0], 2), round(self.pos[1], 2), round(self.pos[2], 2)],
            "y": round(self.yaw, 3), "pi": round(self.pitch, 3),
            "c": 1 if crouch else 0, "g": 1 if ground else 0,
            "mv": [moving, 0], "r": 1 if run else 0, "w": self.weapon,
        }]
        for other in others or []:
            ents.append(other)
        ts_ms = int(ts if ts is not None else time.time() * 1000)
        if self._bin:
            self.ws.send_bytes(encode_st(ts_ms, ents))
        else:
            self._send({"t": "st", "ts": ts_ms, "ents": ents})

    def hit(self, target, dmg=26, head=False, helm=0, weapon=None, pt=0):
        """Paket "nembak": laporan kena lawan (client-authoritative)."""
        self._send({
            "t": "hit", "target": target, "from": self.sid,
            "dmg": round(float(dmg), 1), "head": bool(head), "helm": 1 if helm else 0,
            "w": int(weapon if weapon is not None else self.weapon), "pt": int(pt or 0),
        })

    def spawnme(self):
        self._send({"t": "spawnme"})

    def arm(self, on=True):
        self._send({"t": "arm", "id": self.sid, "on": bool(on)})

    def disarm(self, on=True):
        self._send({"t": "disarm", "id": self.sid, "on": bool(on)})

    def kcskip(self):
        self._send({"t": "kcskip"})

    def ingame(self):
        self._send({"t": "ingame"})

    def leavegame(self):
        self._send({"t": "leavegame"})

    def inp(self, tc=1, kb=1, ms=1):
        """Laporan input manusia (dipakai anti-cheat server)."""
        self._send({"t": "inp", "tc": tc, "kb": kb, "ms": ms})

    def touch(self, target, pos):
        self._send({"t": "touch", "id": target, "p": [round(float(v), 2) for v in pos]})


def weapon_item(acct):
    """Ambil item id senjata utama dari data akun (acct.equip['1']).

    equip di server berisi id senjata berupa teks (mis. "k2") atau angka item.
    """
    if not isinstance(acct, dict):
        return 0
    equip = acct.get("equip") or {}
    for key in ("1", 1):
        try:
            val = equip.get(key)
        except AttributeError:
            val = None
        if isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            return int(val)
        if isinstance(val, str):
            info = WEAPONS.get(val.lower())
            if info:
                return info["item"]
            if val.isdigit():
                return int(val)
    return 0


def weapon_damage(acct, default=26.0):
    """Damage per peluru senjata utama akun (fallback 26)."""
    if not isinstance(acct, dict):
        return default
    equip = acct.get("equip") or {}
    for key in ("1", 1):
        try:
            val = equip.get(key)
        except AttributeError:
            val = None
        if isinstance(val, str):
            info = WEAPONS.get(val.lower())
            if info and info.get("dmg"):
                return float(info["dmg"])
    return default


def weapon_item_by_name(name, default=103004):
    """Item id dari nama senjata di data entitas ('k2', 'ak47', ...)."""
    info = WEAPONS.get(str(name or "").lower())
    return info["item"] if info else default


def owned_bot_ents(game_msg, my_id):
    """Bot yang disimulasikan client (room latihan/AI): owner == sid kita.

    Server hanya meneruskan state; bot di room AI dikirim state-nya oleh host.
    """
    g = (game_msg or {}).get("game") if isinstance(game_msg, dict) else None
    if g is None and isinstance(game_msg, dict) and "ents" in game_msg:
        g = game_msg
    ents = (g or {}).get("ents") or []
    out = []
    for e in ents:
        if not isinstance(e, dict):
            continue
        eid = str(e.get("id"))
        if eid == str(my_id) or not e.get("bot"):
            continue
        owner = e.get("owner")
        if owner and str(owner) != str(my_id):
            continue
        out.append({
            "id": eid, "p": [0.0, 0.0, 0.0], "y": 0.0, "pi": 0.0,
            "c": 1 if e.get("dead") else 0, "g": 1, "mv": [0, 0], "r": 0,
            "w": weapon_item_by_name(e.get("weapon")),
        })
    return out


def dist(a, b):
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)))
