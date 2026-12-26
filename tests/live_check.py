"""Cek live ke pbmobile.ch (butuh internet).

Membuktikan client kita bicara format yang sama dengan server asli:
  1. handshake wss://pbmobile.ch/ws berhasil
  2. login akun asal -> server jawab authfail "ID ou senha incorretos."
     (kalau UA dianggap tua, server jawab "Navegador desatualizado...")
  3. daftar tanpa token captcha -> server jawab authfail + ts:1

Jalankan manual:  python tests/live_check.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import AuthError, LOBBY_URL, PMClient  # noqa: E402
from pbmobile.ws import UA, UA_MOBILE, WS  # noqa: E402

UA_OLD = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def try_login(ua, label):
    c = PMClient(silent=True, device="11111111-2222-3333-4444-555555555555", fp="abcdef01.90")
    c.ws = WS(LOBBY_URL, on_text=c._on_text, on_binary=c._on_binary, on_close=c._on_close,
              user_agent=ua)
    c.ws.connect()
    try:
        c.login("tidakada%d" % (100000 + os.getpid()), "salah123")
        print("[%s] UNEXPECTED: login akun asal berhasil" % label)
        return None
    except AuthError as exc:
        print("[%s] login akun asal -> %s (captcha=%s)" % (label, exc.text, exc.need_captcha))
        return exc
    finally:
        c.close()


def main():
    ok = True
    print("lobby:", LOBBY_URL)

    for label, ua in (("chrome-131-lama", UA_OLD), ("chrome-baru", UA), ("iphone", UA_MOBILE),
                      ("undici", "undici"), ("kosong", "")):
        try:
            try_login(ua, label)
        except Exception as exc:
            print("[%s] ERROR: %s" % (label, exc))
            ok = False

    c = PMClient(silent=True)
    c.connect_lobby()
    print("handshake default OK")
    try:
        c.login("tidakada%d" % (100000 + os.getpid()), "salah123")
        ok = False
    except AuthError as exc:
        print("login default ->", exc.text)
        if "incorret" not in (exc.text or "").lower():
            ok = False
    c.close()

    c2 = PMClient(silent=True)
    c2.connect_lobby()
    login = "dmy" + os.urandom(3).hex()
    try:
        c2.register(login, "rahasia123", login + "@mailinator.com", ts="")
        print("3. UNEXPECTED: register tanpa ts berhasil (server berubah?)")
    except AuthError as exc:
        print("register tanpa ts ->", exc.text, "| need_captcha:", exc.need_captcha)
        if not exc.need_captcha:
            ok = False
    c2.close()

    print("LIVE CHECK:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
