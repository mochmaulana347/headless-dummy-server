"""Penyimpanan akun PBMobile (utama / dummy) + generator email dummy.

File default: accounts.json di folder repo (bisa diganti lewat env PB_ACCOUNTS).
Email dummy tidak perlu verifikasi di server PBMobile — cukup format email yang
valid — jadi akun dummy bisa dibuat sebanyak yang diinginkan.
"""
import json
import os
import random
import string
import time

DEFAULT_PATH = os.environ.get("PB_ACCOUNTS") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "accounts.json")

ROLE_UTAMA = "utama"
ROLE_DUMMY = "dummy"
EMAIL_DOMAIN = "mailinator.com"


def _rand(n, chars=string.ascii_lowercase + string.digits):
    return "".join(random.choice(chars) for _ in range(n))


def new_login(prefix="dmy"):
    """ID akun PBMobile maksimal 16 karakter."""
    return prefix + _rand(6, string.digits + string.ascii_lowercase)


def new_password(n=10):
    return _rand(n, string.ascii_letters + string.digits)


def new_email(login, domain=EMAIL_DOMAIN):
    return "%s.%s@%s" % (login, _rand(4), domain)


def _as_int(v, default=0):
    try:
        return int(v)
    except Exception:
        return default


def profile_from_acct(acct, login=None):
    """Ringkasan data akun dari paket `acct` server untuk disimpan/ditampilkan."""
    if not acct:
        return None
    stats = acct.get("stats") or {}
    equip = acct.get("equip") or {}
    return {
        "name": acct.get("name") or acct.get("login") or login or "",
        "rank": _as_int(stats.get("rank")),
        "exp": _as_int(stats.get("exp")),
        "base": _as_int(stats.get("base")),
        "next": _as_int(stats.get("next")),
        "gold": _as_int(acct.get("gold")),
        "cash": _as_int(acct.get("cash")),
        "kills": _as_int(stats.get("kills")),
        "deaths": _as_int(stats.get("deaths")),
        "heads": _as_int(stats.get("heads")),
        "matches": _as_int(stats.get("matches")),
        "wins": _as_int(stats.get("wins")),
        "assists": _as_int(stats.get("assists")),
        "weapon": str(equip.get("1") or ""),
        "need_nick": bool(acct.get("needNick")),
    }


class AccountStore:
    def __init__(self, path=DEFAULT_PATH):
        self.path = path
        self.accounts = []
        self.load()

    # ---- file ----
    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.accounts = list(data.get("accounts") or [])
        except Exception:
            self.accounts = []
        return self.accounts

    def save(self):
        folder = os.path.dirname(os.path.abspath(self.path))
        if folder and not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"accounts": self.accounts}, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)

    # ---- query ----
    def find(self, login):
        if not login:
            return None
        low = str(login).strip().lower()
        for acc in self.accounts:
            if str(acc.get("id", "")).lower() == low:
                return acc
        return None

    def utama(self):
        for acc in self.accounts:
            if acc.get("role") == ROLE_UTAMA:
                return acc
        return None

    def dummies(self):
        return [a for a in self.accounts if a.get("role") != ROLE_UTAMA]

    # ---- ubah ----
    def upsert(self, login, password=None, **fields):
        acc = self.find(login)
        if acc is None:
            acc = {
                "id": login, "password": password or "", "email": fields.get("email", ""),
                "role": fields.get("role", ROLE_DUMMY), "device": fields.get("device") or "",
                "fp": fields.get("fp") or "", "registered": bool(fields.get("registered", False)),
                "last_login": "", "note": "",
            }
            self.accounts.append(acc)
        if password:
            acc["password"] = password
        for k, v in fields.items():
            if v is not None:
                acc[k] = v
        if fields.get("registered") or fields.get("last_login"):
            acc["registered"] = True
        if acc.get("role") == ROLE_UTAMA:
            self._demote_others(acc["id"])
        self.save()
        return acc

    def _demote_others(self, keep_id):
        for acc in self.accounts:
            if acc.get("id") != keep_id and acc.get("role") == ROLE_UTAMA:
                acc["role"] = ROLE_DUMMY

    def set_role(self, login, role):
        acc = self.find(login)
        if acc is None:
            return None
        acc["role"] = ROLE_UTAMA if role == ROLE_UTAMA else ROLE_DUMMY
        if acc["role"] == ROLE_UTAMA:
            self._demote_others(acc["id"])
        self.save()
        return acc

    def mark_login(self, login):
        acc = self.find(login)
        if acc is not None:
            acc["last_login"] = time.strftime("%Y-%m-%d %H:%M:%S")
            acc["registered"] = True
            self.save()
        return acc

    def save_profile(self, login, acct):
        """Simpan ringkasan akun (rank, exp, gold, cash, statistik) dari paket acct."""
        prof = profile_from_acct(acct, login)
        if not prof:
            return None
        acc = self.find(login)
        if acc is None:
            return None
        acc["profile"] = prof
        self.save()
        return prof

    def remove(self, login):
        acc = self.find(login)
        if acc is not None:
            self.accounts.remove(acc)
            self.save()
        return acc

    # ---- buat akun dummy baru (kredensial belum didaftarkan) ----
    def generate_dummy(self):
        login = new_login()
        while self.find(login):
            login = new_login()
        acc = {
            "id": login, "password": new_password(), "email": new_email(login),
            "role": ROLE_DUMMY, "device": "", "fp": "",
            "registered": False, "last_login": "", "note": "belum didaftarkan",
        }
        self.accounts.append(acc)
        self.save()
        return acc
