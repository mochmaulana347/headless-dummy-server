"""Probe live: atur tim pemain di room (balance & {t:'set', team}) untuk GB.

Membuktikan apakah dummy bisa dijadikan satu tim dengan akun utama (teman)
atau tim lawan (musuh).
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile import bot as botmod  # noqa: E402
from pbmobile.protocol import PMClient  # noqa: E402


def log(tag, text):
    print("[%s] %s" % (tag, str(text)[:300]), flush=True)


def teams_of(room):
    if not room:
        return None
    return [(m.get("id") and str(m.get("id"))[-6:], m.get("nick"), m.get("team"),
             m.get("ready")) for m in room.get("members") or []]


def main():
    mu = os.environ.get("PB_TEST_USER")
    mp = os.environ.get("PB_TEST_PASS")
    du = os.environ.get("PB_GB_DUMMY_USER")
    dp = os.environ.get("PB_GB_DUMMY_PASS")
    print("akun:", mu, du)
    main_c = PMClient(platform="pc", log=log)
    main_c.connect_lobby()
    main_c.login(mu, mp)
    dum_c = PMClient(platform="pc", log=log)
    dum_c.connect_lobby()
    dum_c.login(du, dp)
    print("main sid:", main_c.sid, "dummy sid:", dum_c.sid)

    for balance in (0, 1):
        try:
            main_c.drain()
            room = main_c.create_room(title="Tes tim %d" % balance, map_name="Construction",
                                      mode="kconf", kills=50, time_min=5, ai=0, pw="tim1",
                                      balance=balance)
            rid = room["id"]
            print("== balance=%d room #%s ==" % (balance, rid))
            print("  setelah create:", teams_of(main_c.room))
            dum_c.drain()
            room = dum_c.join_room(rid, pw="tim1")
            time.sleep(0.5)
            # ambil room terbaru dari kedua sisi
            for ev in main_c.poll():
                if ev.get("t") == "room":
                    main_c.room = ev.get("room")
            print("  setelah dummy join (main):", teams_of(main_c.room))
            print("  setelah dummy join (dummy):", teams_of(dum_c.room))
            # coba pindahkan dummy ke tim main
            main_team = None
            for m in main_c.room.get("members") or []:
                if str(m.get("id")) == str(main_c.sid):
                    main_team = m.get("team")
            print("  tim main:", main_team)
            dum_c.drain()
            dum_c._send({"t": "set", "team": main_team, "chara": "redbulls" if main_team == 0 else "acidpol"})
            time.sleep(0.6)
            for ev in main_c.poll():
                if ev.get("t") == "room":
                    main_c.room = ev.get("room")
            print("  setelah dummy set tim main:", teams_of(main_c.room))
            # pindahkan lagi ke tim lawan
            other = 1 - (main_team or 0)
            dum_c._send({"t": "set", "team": other, "chara": "redbulls" if other == 0 else "acidpol"})
            time.sleep(0.6)
            for ev in main_c.poll():
                if ev.get("t") == "room":
                    main_c.room = ev.get("room")
            print("  setelah dummy set tim lawan:", teams_of(main_c.room))
            main_c.leave_room()
            time.sleep(0.4)
            dum_c.leave_room()
            time.sleep(0.4)
        except Exception as exc:
            print("  ERROR balance=%d: %s" % (balance, exc))
    main_c.close()
    dum_c.close()
    print("DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
