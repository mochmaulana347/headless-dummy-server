"""Cek live login + lobby pakai akun dummy (env PB_TEST_USER / PB_TEST_PASS)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import BattleClient, PMClient, weapon_item  # noqa: E402


def log(tag, text):
    print("[%s] %s" % (tag, text), flush=True)


def main():
    user = os.environ.get("PB_TEST_USER")
    pw = os.environ.get("PB_TEST_PASS")
    if not user or not pw:
        print("PB_TEST_USER/PB_TEST_PASS belum diisi")
        return 1

    c = PMClient(platform="pc", log=log)
    c.connect_lobby()
    try:
        welcome = c.login(user, pw)
    except Exception as exc:
        print("LOGIN GAGAL:", exc, getattr(exc, "need_captcha", None))
        return 1
    print("LOGIN OK. welcome keys:", sorted(welcome.keys()))
    print("sid:", c.sid, "tok:", (c.tok or "")[:10], "...")
    acct = c.acct or {}
    print("acct keys:", sorted(acct.keys()))
    print("acct name=%s login=%s gold=%s cash=%s level?=%s" % (
        acct.get("name"), acct.get("login"), acct.get("gold"), acct.get("cash"),
        (acct.get("stats") or {}).get("rank")))
    print("equip keys:", sorted((acct.get("equip") or {}).keys()))
    print("weapon_item:", weapon_item(acct))

    acct2 = c.request_acct()
    print("request_acct ok:", bool(acct2))

    rooms = c.request_rooms()
    print("rooms:", len(rooms))
    if rooms:
        print("room[0] keys:", sorted(rooms[0].keys()))
        print("room[0]:", json.dumps(rooms[0])[:400])

    # coba buat room lalu keluar (menguji payload create)
    try:
        room = c.create_room(title="Tes headless", map_name="Downtown", mode="dm", kills=20, time_min=10)
        print("create OK:", json.dumps(room)[:300])
        c.leave_room()
    except Exception as exc:
        print("create gagal:", exc)

    c.close()
    print("DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
