"""Tes live: login -> latihan (tr_st/tr_go) -> resume seperti /jogo -> st & hit.

Pakai env PB_TEST_USER / PB_TEST_PASS.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import (  # noqa: E402
    BattleClient, LOBBY_URL, PMClient, weapon_damage, weapon_item,
)


def log(tag, text):
    print("[%s] %s" % (tag, str(text)[:300]), flush=True)


def main():
    user = os.environ.get("PB_TEST_USER")
    pw = os.environ.get("PB_TEST_PASS")
    if not user or not pw:
        print("PB_TEST_USER/PB_TEST_PASS belum diisi")
        return 1

    c = PMClient(platform="pc", log=log)
    c.connect_lobby()
    try:
        c.login(user, pw)
    except Exception as exc:
        print("LOGIN GAGAL:", exc)
        return 1
    acct = c.acct or {}
    print("login OK: %s | weapon=%s dmg=%s | needNick=%s | edge=%s" % (
        acct.get("name"), weapon_item(acct), weapon_damage(acct), acct.get("needNick"), c.edge))
    sid, tok, dev, fp, edge = c.sid, c.tok, c.device, c.fp, c.edge

    tr = c.training_status()
    print("tr_st ->", tr)
    if tr not in (1, 2):
        print("akun sudah lepas dari gerbang latihan; keluar.")
        c.close()
        return 0

    c.drain(("room", "start", "battle", "srly", "error", "tr_auto"))
    nonce = c.start_training()
    print("tr_go terkirim (nonce %s), tunggu start..." % nonce)
    started = False
    deadline = time.time() + 15
    while time.time() < deadline:
        ev = c.wait_for(("start", "room", "error"), 3)
        if ev is None:
            continue
        print("lobby event:", ev.get("t"), json.dumps(ev)[:200])
        if ev.get("t") == "start":
            started = True
            break
    if not started:
        print("tidak ada start latihan")
        c.close()
        return 1

    # Client web pindah ke halaman /jogo: koneksi lobby ditutup, lalu resume.
    c.close()
    time.sleep(0.3)

    battle = BattleClient(None, None, sid, tok, user, device=dev, fp=fp, log=log, edge=edge)
    w = battle.connect()
    print("resume (/jogo) OK. welcome keys:", sorted(w.keys()), "edge:", w.get("edge"))
    game = battle.game or {}
    print("game keys:", sorted(game.keys()))
    print("game full:", json.dumps(game)[:2500])
    roster = game.get("ents") or []
    bots = [e for e in roster if str(e.get("id")) != str(battle.sid)]
    print("roster:", len(roster), "bots:", len(bots), [e.get("id") for e in bots])
    bot_ents = []
    for e in bots:
        wname = str(e.get("weapon") or "k2")
        from pbmobile.protocol import WEAPONS
        witem = (WEAPONS.get(wname.lower()) or {}).get("item", 103004)
        bot_ents.append({"id": str(e.get("id")), "p": [0.0, 0.0, 0.0], "y": 0.0, "pi": 0.0,
                         "c": 0, "g": 1, "mv": [0, 0], "r": 0, "w": witem})
    battle.weapon = weapon_item(acct)

    # fase 1+2: tiru client web: jserr q8 (checksum) + loaded + st + hit ke bot
    my_id = str(battle.sid)
    t0 = time.time()
    end = t0 + 40
    next_state = 0
    next_loaded = t0 + 1.5
    next_q8 = t0 + 0.5
    next_shot = 0
    loaded_sent = 0
    go_seen = False
    shots = 0
    kills = 0
    printed = set()
    import random as _rnd
    while time.time() < end:
        now = time.time()
        for ev in battle.poll():
            t = ev.get("t")
            if t == "kill":
                if str(ev.get("killer")) == my_id:
                    kills += 1
            if t in ("round", "go", "end", "error", "spawn", "kill"):
                print("event:", t, json.dumps(ev)[:220])
            elif t not in printed:
                printed.add(t)
                print("event:", t, json.dumps(ev)[:220])
            if t == "go":
                go_seen = True
            if t == "spawn" and str(ev.get("id")) == my_id:
                battle.dead = False
            if t == "kill" and str(ev.get("victim")) == my_id:
                battle.dead = True
        if now >= next_q8:
            battle._send({"t": "jserr", "where": "q8",
                          "msg": "".join(_rnd.choice("0123456789abcdef") for _ in range(16))})
            next_q8 = now + 1.0
        if not go_seen and now >= next_loaded and loaded_sent < 12:
            battle.send_loaded()
            loaded_sent += 1
            next_loaded = now + 2.5
            print("kirim loaded #%d" % loaded_sent)
        if now >= next_state:
            battle.send_state(others=bot_ents)
            next_state = now + 0.05
        if now >= next_shot:
            target = None
            for eid, ent in battle.states.items():
                if eid != my_id:
                    target = ent
                    break
            if target is not None and not battle.dead:
                battle.hit(target["id"], dmg=weapon_damage(acct), weapon=weapon_item(acct))
                shots += 1
                next_shot = now + 0.15
            else:
                next_shot = now + 0.3
        time.sleep(0.01)
    print("selesai loop: entitas=%d, shots=%d, kills=%d, go=%s" % (
        len(battle.states), shots, kills, go_seen))
    print("tr_st sekarang:", battle.training_status())
    try:
        battle.leavegame()
    except Exception:
        pass
    battle.close()
    print("DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
