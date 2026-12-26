"""Tes live room biasa (setelah akun lepas gerbang latihan):
login -> create room (mode AI) -> start -> main 15s -> selesai.

Pakai env PB_TEST_USER / PB_TEST_PASS.
"""
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import (  # noqa: E402
    BattleClient, PMClient, owned_bot_ents, weapon_damage, weapon_item,
)


def log(tag, text):
    print("[%s] %s" % (tag, str(text)[:260]), flush=True)


def main():
    user = os.environ.get("PB_TEST_USER")
    pw = os.environ.get("PB_TEST_PASS")
    if not user or not pw:
        print("PB_TEST_USER/PB_TEST_PASS belum diisi")
        return 1

    c = PMClient(platform="pc", log=log)
    c.connect_lobby()
    c.login(user, pw)
    print("tr_st:", c.training_status(), "| edge:", c.edge)
    acct = c.acct or {}
    witem, dmg = weapon_item(acct), weapon_damage(acct)

    rooms = c.request_rooms()
    print("rooms:", len(rooms))
    room = c.create_room(title="Tes headless", map_name="Downtown", mode="dm",
                         kills=20, time_min=1, ai=1, enemies=2)
    print("create OK:", json.dumps(room)[:400])
    room_id = room.get("id")
    if not room_id:
        print("create tidak membalas room")
        c.close()
        return 1
    if str(room.get("host")) == str(c.sid):
        c.start_match()
        print("start dikirim (host)")
    try:
        u, k, r2 = c.wait_start(timeout=15)
    except Exception as exc:
        print("start gagal:", exc)
        c.close()
        return 1
    print("start OK: u=%s k=%s" % (u, k))
    sid0, tok0, dev, fp, edge = c.sid, c.tok, c.device, c.fp, c.edge
    c.close()
    time.sleep(0.3)

    battle = BattleClient(u, k, sid0, tok0, user, device=dev, fp=fp, log=log, edge=edge)
    battle.connect()
    game_msg = battle.game or {}
    g = game_msg.get("game") or {}
    bots = owned_bot_ents(game_msg, battle.sid)
    print("game: map=%s kicks... ents=%d bots=%s" % (
        g.get("map"), len(g.get("ents") or []), [b["id"] for b in bots]))
    my_id = str(battle.sid)

    t0 = time.time()
    end = t0 + 15
    nxt_state = nxt_loaded = nxt_hit = 0.0
    loaded = 0
    shots = 0
    seen = set()
    while time.time() < end:
        now = time.time()
        for ev in battle.poll():
            t = ev.get("t")
            if t not in seen or t in ("round", "go", "end", "kill", "error"):
                seen.add(t)
                print("event:", t, json.dumps(ev)[:220])
        if loaded < 3 and now >= nxt_loaded:
            battle.send_loaded()
            loaded += 1
            nxt_loaded = now + 2.5
        if now >= nxt_state:
            battle.send_state(others=bots)
            nxt_state = now + 0.05
        if now >= nxt_hit and bots:
            battle.hit(random.choice(bots)["id"], dmg=dmg, weapon=witem)
            shots += 1
            nxt_hit = now + 0.4
        time.sleep(0.01)
    print("selesai: %.0fs shots=%d events=%s" % (time.time() - t0, shots, sorted(seen)))
    try:
        battle.leavegame()
    except Exception:
        pass
    battle.close()
    print("DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
