"""Cek live ke pbmobile.ch (butuh internet).

Membuktikan client kita bicara format yang sama dengan server asli:
  1. handshake wss://pbmobile.ch/ws berhasil
  2. login akun asal -> server jawab authfail "ID ou senha incorretos."
  3. daftar tanpa token captcha -> server jawab authfail + ts:1

Catatan: kalau server dipakai terlalu banyak koneksi dari satu IP dalam waktu
singkat, server bisa membalas "Seu jogo está desatualizado" / "Navegador
desatualizado" — itu dari sisi server, bukan format paket kita.

Jalankan manual:  python tests/live_check.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import AuthError, LOBBY_URL, PMClient  # noqa: E402


def main():
    ok = True
    print("lobby:", LOBBY_URL)

    c = PMClient(silent=True)
    c.connect_lobby()
    print("1. handshake OK")
    try:
        c.login("tidakada%d" % (100000 + os.getpid()), "salah123")
        print("2. UNEXPECTED: login akun asal berhasil")
        ok = False
    except AuthError as exc:
        print("2. login akun asal ->", exc.text, "| need_captcha:", exc.need_captcha)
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
        print("3. register tanpa ts ->", exc.text, "| need_captcha:", exc.need_captcha)
        if not exc.need_captcha:
            ok = False
    c2.close()

    print("LIVE CHECK:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
