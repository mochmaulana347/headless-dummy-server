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
    print("resume (/jogo) OK. welcome keys:", sorted(w.keys()), "edge:", w.get("edge"),
          "room:", json.dumps(w.get("room"))[:160])
    print("game msg:", json.dumps(battle.game)[:400] if battle.game else None)
    battle.weapon = weapon_item(acct)

    # fase 1: tunggu pesan awal permainan (round/go/spawn/st/battle/srly)
    t_end = time.time() + 8
    while time.time() < t_end:
        for ev in battle.poll():
            print("event:", ev.get("t"), json.dumps(ev)[:200])
        if battle.states:
            break
        time.sleep(0.05)
    print("entitas st setelah 8s:", len(battle.states), list(battle.states.keys())[:10])

    # fase 2: kirim posisi + nembak bot selama 25 detik
    my_id = str(battle.sid)
    end = time.time() + 25
    next_state = 0
    next_shot = 0
    shots = 0
    kills = 0
    while time.time() < end:
        now = time.time()
        for ev in battle.poll():
            t = ev.get("t")
            if t == "kill":
                if str(ev.get("killer")) == my_id:
                    kills += 1
                print("event:", t, json.dumps(ev)[:200])
            elif t in ("round", "go", "end", "hp", "error", "battle", "srly", "room"):
                print("event:", t, json.dumps(ev)[:200])
            elif t == "spawn":
                if str(ev.get("id")) == my_id:
                    battle.dead = False
        if now >= next_state:
            battle.send_state()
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
    print("selesai loop: entitas=%d, shots=%d, kills=%d" % (len(battle.states), shots, kills))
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
