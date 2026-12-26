"""Tes live: login akun dummy -> set nick -> room -> battle -> st/hit.

Pakai env PB_TEST_USER / PB_TEST_PASS. Menjalankan alur protokol lengkap
seperti client web pbmobile.ch, tanpa membuka game di browser.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import (  # noqa: E402
    BattleClient, PMClient, weapon_damage, weapon_item,
)


def log(tag, text):
    print("[%s] %s" % (tag, str(text)[:400]), flush=True)


def test_battle(url, key, sid, tok, nick, seconds=12):
    battle = BattleClient(url, key, sid, tok, nick, log=log)
    welcome = battle.connect()
    print("battle welcome keys:", sorted(welcome.keys()))
    print("battle sid:", battle.sid)
    end = time.time() + seconds
    next_state = 0.0
    states_seen = 0
    while time.time() < end:
        now = time.time()
        for ev in battle.poll():
            print("battle event:", ev.get("t"), json.dumps(ev)[:200])
        if now >= next_state:
            battle.send_state()
            next_state = now + 0.05
        if battle.states:
            states_seen = len(battle.states)
        time.sleep(0.01)
    print("battle entities seen:", states_seen)
    try:
        battle.leavegame()
    except Exception:
        pass
    battle.close()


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
    print("acct: name=%s needNick=%s gold=%s cash=%s weapon=%s dmg=%s" % (
        acct.get("name"), acct.get("needNick"), acct.get("gold"), acct.get("cash"),
        weapon_item(acct), weapon_damage(acct)))
    print("equip:", json.dumps(acct.get("equip"))[:240])

    if acct.get("needNick"):
        chk = c.check_nick(user)
        print("nickcheck:", json.dumps(chk)[:200] if chk else None)
        try:
            c.set_nick(user)
            print("setnick OK, needNick sekarang:", (c.acct or {}).get("needNick"))
            acct = c.acct or acct
        except Exception as exc:
            print("setnick gagal:", exc)

    rooms = c.request_rooms()
    print("rooms:", len(rooms), "contoh:", json.dumps(rooms[0])[:200] if rooms else None)

    tr = c.training_status()
    print("tr_st ->", tr)
    if tr in (1, 2):
        c.drain(("room", "start", "battle", "srly", "error", "tr_auto"))
        nonce = c.start_training()
        print("tr_go dikirim (nonce %s), tunggu event..." % nonce)
        deadline = time.time() + 12
        started = False
        while time.time() < deadline:
            ev = c.wait_for(("room", "start", "battle", "srly", "error", "tr_auto"), 3)
            if ev is None:
                continue
            print("event:", ev.get("t"), json.dumps(ev)[:250])
            if ev.get("t") == "start":
                started = True
                break
        if started:
            # pesan start tidak berisi battle; client web lalu konek ulang (resume)
            # seperti halaman /jogo. Mari kita tiru dan lihat pesan 'battle'/'srly'.
            print("start diterima. Coba tunggu battle di koneksi yang sama (3s)...")
            ev = c.wait_for(("battle", "srly"), 3)
            if ev:
                print("dapat:", ev.get("t"), json.dumps(ev)[:250])
            else:
                print("tidak ada; buka koneksi kedua (resume sid/tok) seperti /jogo...")
                c2 = PMClient(platform="pc", device=c.device, fp=c.fp, log=log)
                c2.connect_lobby()
                try:
                    w2 = c2.resume_session(c.sid, c.tok, nick=user)
                    print("resume OK keys:", sorted(w2.keys()))
                except Exception as exc:
                    print("resume gagal:", exc)
                deadline2 = time.time() + 15
                battle_info = None
                while time.time() < deadline2:
                    ev = c2.wait_for(("battle", "srly", "start", "room", "error", "welcome"), 3)
                    if ev is None:
                        continue
                    print("c2 event:", ev.get("t"), json.dumps(ev)[:250])
                    b = ev.get("battle") or {}
                    if b.get("u") and b.get("k"):
                        battle_info = (b["u"], b["k"])
                        break
                if battle_info:
                    try:
                        test_battle(battle_info[0], battle_info[1], c2.sid, c2.tok, user, seconds=15)
                    except Exception as exc:
                        print("training battle gagal:", exc)
                        import traceback
                        traceback.print_exc()
                c2.close()
        print("tr_st setelah latihan singkat:", c.training_status())
        try:
            c.leave_room()
        except Exception:
            pass
        c.close()
        print("DONE")
        return 0

    battle_info = None
    try:
        room = c.create_room(title="Tes headless", map_name="Downtown", mode="dm", kills=20, time_min=10)
        print("create OK:", json.dumps(room)[:300])
        time.sleep(1.0)
        for ev in c.poll():
            print("lobby event:", ev.get("t"), json.dumps(ev)[:160])
        c.set_ready(True)
        c.start_match()
        print("start dikirim, tunggu 6s...")
        try:
            u, k, _r = c.wait_start(timeout=6)
            battle_info = (u, k)
            print("START OK battle:", u)
        except Exception as exc:
            print("start tidak diproses (mungkin butuh 2 pemain):", exc)
        if not battle_info:
            c.leave_room()
    except Exception as exc:
        print("create gagal:", exc)

    if not battle_info:
        # coba masuk room publik yang sedang menunggu (butuh 2 pemain dimulai host)
        rooms = c.request_rooms()
        target = None
        for r in rooms:
            if not isinstance(r, dict) or r.get("pw") or r.get("closed"):
                continue
            if r.get("state") == "Esperando" and int(r.get("players") or 0) < 15:
                target = r
                break
        if target:
            try:
                room = c.join_room(target["id"])
                print("join OK room:", json.dumps(room)[:300])
                try:
                    u, k, _r = c.wait_start(timeout=int(os.environ.get("PB_WAIT_START", "30")))
                    battle_info = (u, k)
                    print("START OK (room publik) battle:", u)
                except Exception as exc:
                    print("tidak ada start dalam waktu tunggu:", exc)
                    c.leave_room()
            except Exception as exc:
                print("join gagal:", exc)
        else:
            print("tidak ada room publik Esperando")

    if battle_info:
        try:
            test_battle(battle_info[0], battle_info[1], c.sid, c.tok, user)
        except Exception as exc:
            print("battle gagal:", exc)
            import traceback
            traceback.print_exc()

    c.close()
    print("DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
