"""Tes live penuh: login -> latihan 3 menit (tr_go) -> verifikasi akun lepas gerbang.

Pakai env PB_TEST_USER / PB_TEST_PASS. Lama latihan: env PB_TRAIN_SECONDS (default 195).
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
    print("[%s] %s" % (tag, str(text)[:300]), flush=True)


def main():
    user = os.environ.get("PB_TEST_USER")
    pw = os.environ.get("PB_TEST_PASS")
    if not user or not pw:
        print("PB_TEST_USER/PB_TEST_PASS belum diisi")
        return 1
    train_seconds = float(os.environ.get("PB_TRAIN_SECONDS", "195"))

    c = PMClient(platform="pc", log=log)
    c.connect_lobby()
    try:
        c.login(user, pw)
    except Exception as exc:
        print("LOGIN GAGAL:", exc)
        return 1
    acct = c.acct or {}
    print("login OK: %s | weapon=%s dmg=%s | edge=%s" % (
        acct.get("name"), weapon_item(acct), weapon_damage(acct), c.edge))
    sid, tok, dev, fp, edge = c.sid, c.tok, c.device, c.fp, c.edge

    tr = c.training_status()
    print("tr_st awal ->", tr)
    if tr not in (1, 2):
        print("akun sudah lepas gerbang latihan")
        c.close()
        return 0

    c.drain(("room", "start", "battle", "error"))
    c.start_training()
    started = False
    deadline = time.time() + 15
    while time.time() < deadline:
        ev = c.wait_for(("start", "room", "error"), 3)
        if ev is None:
            continue
        print("lobby event:", ev.get("t"), json.dumps(ev)[:160])
        if ev.get("t") == "start":
            started = True
            break
    if not started:
        print("latihan tidak mulai")
        c.close()
        return 1
    c.close()
    time.sleep(0.3)

    battle = BattleClient(None, None, sid, tok, user, device=dev, fp=fp, log=log, edge=edge)
    battle.connect()
    game_msg = battle.game or {}
    g = game_msg.get("game") or {}
    print("game: map=%s kills=%s time=%s start=%.1f ends=%.1f ents=%d" % (
        g.get("map"), g.get("kills"), g.get("time"), g.get("start", 0), g.get("ends", 0),
        len(g.get("ents") or [])))
    bots = owned_bot_ents(game_msg, battle.sid)
    print("bot milik host:", [b["id"] for b in bots])
    target_ids = [b["id"] for b in bots]
    witem = weapon_item(acct)
    dmg = weapon_damage(acct)

    t0 = time.time()
    now_srv = float(game_msg.get("now") or 0)
    if g.get("ends") and now_srv:
        remain = max(5.0, float(g["ends"]) - now_srv)
    else:
        remain = train_seconds
    print("sisa waktu match (dari server): %.0fs" % remain)
    end = t0 + min(train_seconds, remain + 6)
    next_state = 0.0
    next_shot = 0.0
    next_loaded = t0 + 1.5
    next_q8 = t0 + 0.5
    loaded_sent = 0
    shots = 0
    seen = set()
    ended = False
    while time.time() < end:
        now = time.time()
        for ev in battle.poll():
            t = ev.get("t")
            if t not in seen or t in ("round", "go", "end", "kill", "error"):
                seen.add(t)
                print("event:", t, json.dumps(ev)[:220])
            if t == "end":
                ended = True
                end = min(end, now + 2.0)
        if now >= next_q8:
            battle._send({"t": "jserr", "where": "q8",
                          "msg": "".join(random.choice("0123456789abcdef") for _ in range(16))})
            next_q8 = now + 1.0
        if loaded_sent < 3 and now >= next_loaded:
            battle.send_loaded()
            loaded_sent += 1
            next_loaded = now + 2.5
            print("kirim loaded #%d" % loaded_sent)
        if now >= next_state:
            battle.send_state(others=bots)
            next_state = now + 0.05
        if now >= next_shot and target_ids:
            battle.hit(random.choice(target_ids), dmg=dmg, weapon=witem)
            shots += 1
            next_shot = now + 0.5
        time.sleep(0.01)
    print("loop selesai: %.0fs, shots=%d, ended=%s, events=%s" % (
        time.time() - t0, shots, ended, sorted(seen)))
    try:
        battle.leavegame()
    except Exception:
        pass
    battle.close()
    time.sleep(1.0)

    c2 = PMClient(platform="pc", log=log, device=dev, fp=fp)
    c2.connect_lobby(edge)
    c2.login(user, pw)
    tr2 = c2.training_status()
    print("tr_st sesudah latihan ->", tr2)
    c2.close()
    print("TRAINING:", "PASS (akun lepas)" if tr2 in (0, 3) else "BELUM (tr=%s)" % tr2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
