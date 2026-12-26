"""Cek live ke pbmobile.ch (butuh internet) — diagnostik handshake & auth.

Jalankan manual:  python tests/live_check.py
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import AuthError, LOBBY_URL, PMClient, make_fp  # noqa: E402
from pbmobile.ws import UA, UA_MOBILE, WS  # noqa: E402

UA_OLD = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def probe(label, ua=UA, bv=None, dev=None, fp=None, register=False):
    c = PMClient(silent=True, device=dev or str(uuid.uuid4()), fp=fp or make_fp())
    c.ws = WS(LOBBY_URL, on_text=c._on_text, on_binary=c._on_binary, on_close=c._on_close,
              user_agent=ua)
    c.ws.connect()
    login = "tidakada%d" % (100000 + os.getpid())
    try:
        if bv is not None:
            c.build = bv
            if register:
                c._hello("hello", nick=login, login=login, pw="rahasia123", register=True,
                         email=login + "@mailinator.com", ts="", src="direto")
            else:
                c._hello("hello", nick=login, login=login, pw="salah123", register=False)
            c._await_auth()
        elif register:
            c.register(login, "rahasia123", login + "@mailinator.com", ts="")
        else:
            c.login(login, "salah123")
        print("[%s] OK tanpa authfail" % label)
    except AuthError as exc:
        print("[%s] %s (captcha=%s)" % (label, exc.text, exc.need_captcha))
    except Exception as exc:
        print("[%s] ERROR %s" % (label, exc))
    finally:
        c.close()


def main():
    print("lobby:", LOBBY_URL)
    print("--- UA ---")
    for label, ua in (("chrome-baru", UA), ("chrome-131", UA_OLD), ("iphone", UA_MOBILE),
                      ("undici", "undici"), ("kosong", "")):
        probe(label, ua=ua)
    print("--- konsistensi UA default (dev/fp acak) ---")
    for i in range(4):
        probe("default-%d" % (i + 1))
    print("--- device sama 3x ---")
    dev, fp = str(uuid.uuid4()), make_fp()
    for i in range(3):
        probe("same-dev-%d" % (i + 1), dev=dev, fp=fp)
    print("--- register tanpa captcha ---")
    probe("register", register=True)
    print("DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
