"""Bot headless PBMobile: login -> masuk room -> nembak (kirim paket hit).

Contoh:
    python -m pbmobile.bot --user akun_utama --pass rahasia --room auto --seconds 30
    python -m pbmobile.bot --user dmy123456 --pass rahasia --create --ai 4 --seconds 60

Paket yang dikirim saat match (dari client web pbmobile.ch):
    st   : posisi pemain (frame biner, dikirim rutin ~20x/detik)
    hit  : {t:'hit', target, from, dmg, head, helm, w, pt}  <- ini "tembakannya"
    spawnme : minta respawn setelah mati
    inp  : laporan input manusia untuk anti-cheat (tc/kb/ms)

Modul ini juga dipakai GUI (`pbmobile/gui.py`): `run_bot(args, logger=...,
stop_event=..., on_stats=...)` bisa dihentikan dan melaporkan progres.
"""
import argparse
import sys
import time

from .accounts import AccountStore
from .protocol import (
    AuthError, BattleClient, PMClient, dist, owned_bot_ents, weapon_damage, weapon_item,
)


def log(tag, text):
    print("[%s] %s" % (tag, text), flush=True)


def make_args(**kw):
    """Namespace args bot dengan nilai default (dipakai GUI)."""
    defaults = dict(
        user=None, password=None, email=None, register=False, ts="", room="auto",
        create=False, ai=0, title="Dummy Bot Room", map="Downtown", mode="dm",
        kills=20, time_min=10, seconds=30.0, dmg=None, delay=0.08, nick="",
        range=80.0, head=False, weapon=103004, platform="pc", state_interval=0.05,
        wait_players=15.0, min_players=2, wait_start=180.0, auto_start=True,
        accounts=None, training_seconds=200.0, skip_training=False, training_only=False,
    )
    for k, v in kw.items():
        defaults[k] = v
    return argparse.Namespace(**defaults)


def room_players(room):
    try:
        return len(room.get("members") or [])
    except Exception:
        return 0


def room_is_host(room, sid):
    if not room:
        return False
    if room.get("host") == sid or room.get("hostId") == sid:
        return True
    for m in room.get("members") or []:
        if m.get("id") == sid and m.get("host"):
            return True
    return bool(room.get("host") is True)


def pick_room(rooms, sid):
    """Pilih room publik yang masih bisa dimasuki (utamakan yang masih menunggu)."""
    cands = []
    for r in rooms:
        if not isinstance(r, dict):
            continue
        if r.get("pw") or r.get("closed"):
            continue
        if r.get("joinBlock") and r.get("state") != "Esperando":
            continue
        try:
            players = int(r.get("players") or 0)
        except Exception:
            players = 0
        if players >= 15:
            continue
        waiting = 0 if r.get("state") == "Esperando" else 1
        cands.append((waiting, players, r))
    if not cands:
        return None
    cands.sort(key=lambda x: (x[0], x[1]))
    return cands[0][2]


def pick_target(battle, max_dist=80.0):
    """Cari musuh terdekat dari state 'st' yang diterima."""
    me = battle.states.get(str(battle.sid))
    my_pos = me["p"] if me else battle.pos
    now = time.time()
    best = None
    best_d = 1e9
    for eid, ent in list(battle.states.items()):
        if eid == str(battle.sid):
            continue
        if now - battle.state_time.get(eid, 0) > 3.0:
            continue
        d = dist(my_pos, ent["p"])
        if d < best_d and d <= max_dist:
            best_d = d
            best = ent
    return best


def _stopped(stop_event):
    return bool(stop_event is not None and stop_event.is_set())


def run_bot(args, logger=None, stop_event=None, on_stats=None):
    """Jalankan satu akun: login -> (latihan) -> room -> match -> nembak.

    logger(tag, text)  : pengganti print (dipakai GUI untuk log)
    stop_event         : threading.Event untuk menghentikan bot
    on_stats(dict)     : callback progres (phase, shots, kills, bots, remaining, ...)
    """
    emit = logger or log
    stats = {
        "phase": "login", "account": None, "shots": 0, "kills": 0, "bots": 0,
        "remaining": 0.0, "total": 0.0, "message": "",
    }
    last_stats = [0.0]

    def report(force=False, **kw):
        stats.update(kw)
        now = time.time()
        if not force and now - last_stats[0] < 0.3:
            return
        last_stats[0] = now
        if on_stats:
            try:
                on_stats(dict(stats))
            except Exception:
                pass

    def plog(tag, text):
        emit(tag, text)

    store = AccountStore(args.accounts) if args.accounts else AccountStore()
    acc = store.find(args.user) if args.user else (store.utama() or (store.dummies() or [None])[0])
    if not acc and not args.user:
        emit("BOT", "Tidak ada akun tersimpan. Pakai --user dan --pass, atau buat dulu di GUI.")
        return 1
    user = args.user or acc["id"]
    password = args.password or (acc.get("password") if acc else "")
    email = args.email or (acc.get("email") if acc else "")
    device = (acc.get("device") if acc else "") or None
    fp = (acc.get("fp") if acc else "") or None
    report(True, phase="login", account=user, message="connect lobby")

    client = PMClient(device=device, fp=fp, platform=args.platform, log=plog)
    plog("BOT", "connect lobby sebagai %s..." % user)
    client.connect_lobby()
    try:
        if args.register:
            if not email:
                emit("BOT", "Butuh --email untuk daftar akun baru.")
                return 2
            client.register(user, password, email, ts=args.ts)
        else:
            client.login(user, password)
    except AuthError as exc:
        emit("BOT", "auth gagal: %s%s" % (exc.text, " (butuh captcha Turnstile)" if exc.need_captcha else ""))
        client.close()
        return 3

    if acc is not None:
        store.upsert(user, password, device=client.device, fp=client.fp,
                     registered=True, last_login=time.strftime("%Y-%m-%d %H:%M:%S"),
                     role=acc.get("role", "dummy"))
        if not acc.get("device"):
            acc["device"], acc["fp"] = client.device, client.fp
            store.save()

    acct = client.acct or {}
    emit("BOT", "login OK sebagai %s (gold=%s cash=%s)" % (
        acct.get("name") or acct.get("login") or user, acct.get("gold"), acct.get("cash")))

    if acct.get("needNick") and args.nick:
        chk = client.check_nick(args.nick)
        if chk and chk.get("err"):
            emit("BOT", "nick ditolak: %s" % chk["err"])
        else:
            client.set_nick(args.nick)
            acct = client.acct or acct
            emit("BOT", "nick diset: %s" % args.nick)
    elif acct.get("needNick"):
        emit("BOT", "peringatan: akun belum punya nick (pakai --nick <nama> untuk set)")

    weapon = weapon_item(acct) or args.weapon
    dmg = args.dmg if args.dmg is not None else weapon_damage(acct)
    emit("BOT", "senjata (item id) = %s, dmg = %s" % (weapon, dmg))

    if _stopped(stop_event):
        client.close()
        emit("BOT", "dihentikan")
        return 0

    # ---- akun baru: wajib partida latihan 3 menit sekali (tr_st / tr_go) ----
    tr = client.training_status()
    emit("BOT", "status latihan akun (tr_st) = %s (0 = bebas, 1 = wajib latihan)" % tr)
    if tr in (1, 2) and not args.skip_training:
        edge = client.edge
        dev, fpv = client.device, client.fp
        sid0, tok0 = client.sid, client.tok
        emit("BOT", "akun baru: jalankan partida latihan 3 menit dulu (tr_go)...")
        report(True, phase="latihan", message="mulai latihan 3 menit", remaining=float(args.training_seconds))
        client.drain(("room", "start", "battle", "error"))
        client.start_training()
        try:
            tr_url, tr_key, _tr_room = client.wait_start(timeout=30, stop_event=stop_event)
        except Exception as exc:
            emit("BOT", "latihan tidak mulai: %s" % exc)
        else:
            if _stopped(stop_event):
                client.close()
                emit("BOT", "dihentikan")
                return 0
            client.close()
            time.sleep(0.3)
            tb = BattleClient(tr_url, tr_key, sid0, tok0, user,
                              device=dev, fp=fpv,
                              platform=args.platform, log=plog, edge=edge)
            try:
                tb.connect()
                tb.weapon = weapon
                emit("BOT", "latihan mulai; main %ss" % args.training_seconds)
                shots, kills = run_match(tb, str(tb.sid), weapon, dmg, args,
                                         args.training_seconds, emit=emit,
                                         stop_event=stop_event, on_stats=on_stats, stats=stats)
                emit("BOT", "latihan selesai: %d hit, ~%d kill" % (shots, kills))
                tb.close()
            except Exception as exc:
                emit("BOT", "latihan gagal: %s" % exc)
            time.sleep(1.0)
            if _stopped(stop_event):
                emit("BOT", "dihentikan")
                return 0
            # sambung ulang lobby (sesi baru) untuk cek gerbang latihan & lanjut room
            client = PMClient(device=dev, fp=fpv, platform=args.platform, log=plog)
            try:
                client.connect_lobby(edge)
                client.login(user, password)
                emit("BOT", "status latihan sekarang (tr_st) = %s" % client.training_status())
            except Exception as exc:
                emit("BOT", "gagal login ulang setelah latihan: %s" % exc)
                return 7

    if getattr(args, "training_only", False):
        emit("BOT", "mode latihan saja: selesai.")
        client.close()
        return 0

    if _stopped(stop_event):
        client.close()
        emit("BOT", "dihentikan")
        return 0

    # ---- lobby: pilih / buat room ----
    client.drain()
    room = None
    report(True, phase="room", message="memilih room")
    if args.create:
        room = client.create_room(
            title=args.title, map_name=args.map, mode=args.mode,
            kills=args.kills, time_min=args.time_min,
            ai=1 if args.ai else 0, enemies=args.ai or 4,
        )
        emit("BOT", "room dibuat: %s (%s)" % (room.get("id"), room.get("title")))
    else:
        rooms = client.request_rooms()
        emit("BOT", "room tersedia: %d" % len(rooms))
        target = None
        if args.room and args.room != "auto":
            for r in rooms:
                if str(r.get("id")) == str(args.room):
                    target = r
                    break
            if target is None:
                target = {"id": args.room}
        else:
            target = pick_room(rooms, client.sid)
        if target is None:
            emit("BOT", "tidak ada room yang cocok; coba mode room AI atau isi ID room")
            client.close()
            return 4
        room = client.join_room(target["id"])
        emit("BOT", "masuk room %s" % target["id"])

    # ---- tunggu match mulai ----
    if room_is_host(room, client.sid):
        emit("BOT", "kita host. Menunggu pemain lain lalu kirim {t:'start'}...")
        need = 1 if args.ai else (args.min_players or 2)
        deadline = time.time() + (args.wait_players or 20)
        started = False
        while time.time() < deadline:
            if _stopped(stop_event):
                break
            for ev in client.poll():
                if ev.get("t") == "room":
                    room = ev.get("room") or room
                if ev.get("t") == "error":
                    emit("BOT", "error: %s" % ev.get("text"))
            if room_players(room) >= need:
                break
            time.sleep(0.3)
        if args.auto_start and room_players(room) >= need:
            client.start_match()
            emit("BOT", "start dikirim")
            started = True
        if not started:
            emit("BOT", "menunggu host / start dari pemain lain...")

    emit("BOT", "menunggu match mulai...")
    report(True, phase="tunggu", message="menunggu match mulai")
    try:
        battle_url, battle_key, _room = client.wait_start(timeout=args.wait_start,
                                                          stop_event=stop_event)
    except Exception as exc:
        emit("BOT", str(exc))
        client.close()
        return 5
    emit("BOT", "match mulai! battle=%s" % (battle_url or "(edge)"))

    # ---- battle ----
    battle = BattleClient(battle_url, battle_key, client.sid, client.tok, user,
                          device=client.device, fp=client.fp, platform=args.platform,
                          log=plog, edge=client.edge)
    try:
        battle.connect()
    except Exception as exc:
        emit("BOT", "gagal connect battle: %s" % exc)
        client.close()
        return 6
    battle.weapon = weapon
    my_id = str(battle.sid)

    emit("BOT", "battle tersambung. Nembak mulai (dmg=%s, delay=%ss, %ss)" % (
        dmg, args.delay, args.seconds))
    shots, kills = run_match(battle, my_id, weapon, dmg, args, args.seconds,
                             emit=emit, stop_event=stop_event, on_stats=on_stats, stats=stats)
    emit("BOT", "selesai: %d paket hit terkirim, ~%d kill" % (shots, kills))
    report(True, phase="selesai", shots=shots, kills=kills, remaining=0.0, message="selesai")
    battle.close()
    client.close()
    return 0


def run_match(battle, my_id, weapon, dmg, args, seconds,
              emit=None, stop_event=None, on_stats=None, stats=None):
    """Loop satu match: kirim st ~20Hz, nembak lawan, respawn kalau mati."""
    emit = emit or log
    st = stats if stats is not None else {}
    st.update({"phase": "match", "shots": 0, "kills": 0, "remaining": float(seconds),
               "total": float(seconds), "message": "match"})
    t0 = time.time()
    end = t0 + seconds
    next_state = 0.0
    next_shot = 0.0
    next_inp = t0 + 60.0
    next_spawn = 0.0
    next_loaded = t0 + 1.5
    next_report = 0.0
    loaded_sent = 0
    go_seen = False
    shots = 0
    kills = 0
    # bot di room latihan/AI disimulasikan host (kita): ikut kirim state-nya
    bots = owned_bot_ents(getattr(battle, "game", None), my_id)
    if bots:
        emit("BOT", "bot milik host: %d (%s)" % (len(bots), ", ".join(b["id"] for b in bots)))
    st["bots"] = len(bots)
    battle_end = 0.0
    g = ((getattr(battle, "game", None) or {}).get("game") or {})
    now_srv = float((getattr(battle, "game", None) or {}).get("now") or 0)
    if g.get("ends") and now_srv:
        # jam server bisa beda dari jam lokal: hitung sisa waktu dari 'now' server
        battle_end = time.time() + (float(g["ends"]) - now_srv)

    def report(force=False, **kw):
        if on_stats:
            st.update(kw)
            if force:
                try:
                    on_stats(dict(st))
                except Exception:
                    pass

    while time.time() < end:
        now = time.time()
        if _stopped(stop_event):
            emit("BOT", "dihentikan")
            break
        if battle_end and now > battle_end + 5:
            emit("BOT", "waktu match habis di server")
            break

        for ev in battle.poll():
            t = ev.get("t")
            if t == "error":
                emit("BOT", "error: %s" % ev.get("text"))
            elif t == "spawn":
                if str(ev.get("id")) == my_id:
                    battle.dead = False
                    emit("BOT", "respawn")
            elif t == "kill":
                if str(ev.get("victim")) == my_id:
                    battle.dead = True
                    emit("BOT", "mati")
                if str(ev.get("killer")) == my_id:
                    kills += 1
                    emit("KILL", "kill! total=%d" % kills)
                    report(True, kills=kills, shots=shots)
            elif t == "end":
                emit("BOT", "match selesai (pesan end)")
                end = min(end, now + 1.0)
            elif t == "go":
                go_seen = True
                emit("BOT", "GO!")
            elif t == "round":
                emit("BOT", "round: %s" % str(ev)[:120])

        # kabari server kalau aset siap; ulangi sampai dapat 'go'
        if not go_seen and now >= next_loaded and loaded_sent < 8:
            battle.send_loaded()
            loaded_sent += 1
            next_loaded = now + 2.5

        # posisi rutin (~20 Hz)
        if now >= next_state and not battle.dead:
            battle.send_state(others=bots)
            next_state = now + args.state_interval

        # respawn kalau mati
        if battle.dead and now >= next_spawn:
            battle.spawnme()
            next_spawn = now + 4.0

        # nembak
        if not battle.dead and now >= next_shot:
            target = pick_target(battle, max_dist=args.range)
            if target is not None:
                if args.head and (shots % 3 == 0):
                    battle.hit(target["id"], dmg=dmg * 2.5, head=True, weapon=weapon)
                else:
                    battle.hit(target["id"], dmg=dmg, weapon=weapon)
                shots += 1
                emit("HIT", "hit %s dmg %s" % (target["id"], round(dmg, 1)))
                next_shot = now + args.delay
            else:
                next_shot = now + 0.2

        # laporan input manusia untuk anti-cheat
        if now >= next_inp:
            battle.inp(tc=3, kb=8, ms=25)
            next_inp = now + 60.0

        # lapor progres ke GUI/console (maks tiap 0.3 detik)
        if now >= next_report:
            next_report = now + 0.3
            remain = max(0.0, min(end - now, (battle_end + 5 - now) if battle_end else 1e9))
            st.update({"shots": shots, "kills": kills, "remaining": remain,
                       "total": float(seconds), "phase": "match"})
            if on_stats:
                try:
                    on_stats(dict(st))
                except Exception:
                    pass

        time.sleep(0.01)

    try:
        battle.leavegame()
    except Exception:
        pass
    return shots, kills


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bot headless PBMobile (pbmobile.ch)")
    ap.add_argument("--user", help="ID akun (kosong = pakai akun utama/dummy di accounts.json)")
    ap.add_argument("--pass", dest="password", help="password akun")
    ap.add_argument("--email", help="email (untuk --register)")
    ap.add_argument("--register", action="store_true", help="daftar akun baru (butuh token captcha di --ts)")
    ap.add_argument("--ts", default="", help="token Turnstile untuk --register")
    ap.add_argument("--room", default="auto", help="'auto' atau id room")
    ap.add_argument("--create", action="store_true", help="buat room sendiri")
    ap.add_argument("--ai", type=int, default=0, help="room latihan AI: jumlah bot lawan (0 = room biasa)")
    ap.add_argument("--title", default="Dummy Bot Room")
    ap.add_argument("--map", default="Downtown")
    ap.add_argument("--mode", default="dm")
    ap.add_argument("--kills", type=int, default=20)
    ap.add_argument("--time-min", dest="time_min", type=int, default=10)
    ap.add_argument("--seconds", type=float, default=30.0, help="lama ikut match")
    ap.add_argument("--dmg", type=float, default=None, help="damage per hit (default: dari senjata akun)")
    ap.add_argument("--delay", type=float, default=0.08, help="jeda antar hit (detik)")
    ap.add_argument("--nick", default="", help="nick untuk akun baru yang belum punya nick")
    ap.add_argument("--training-seconds", dest="training_seconds", type=float, default=200.0,
                    help="lama partida latihan akun baru (3 menit = 185s)")
    ap.add_argument("--skip-training", dest="skip_training", action="store_true",
                    help="jangan jalankan partida latihan akun baru")
    ap.add_argument("--range", type=float, default=80.0, help="jarak maksimal target (meter)")
    ap.add_argument("--head", action="store_true", help="sisipkan hit headshot")
    ap.add_argument("--weapon", type=int, default=103004, help="fallback item id senjata (K-2)")
    ap.add_argument("--platform", default="pc", choices=["pc", "mobile"])
    ap.add_argument("--state-interval", dest="state_interval", type=float, default=0.05)
    ap.add_argument("--wait-players", dest="wait_players", type=float, default=15.0)
    ap.add_argument("--min-players", dest="min_players", type=int, default=2)
    ap.add_argument("--wait-start", dest="wait_start", type=float, default=180.0)
    ap.add_argument("--auto-start", dest="auto_start", action="store_true", default=True)
    ap.add_argument("--accounts", default=None)
    args = ap.parse_args(argv)
    try:
        return run_bot(args)
    except KeyboardInterrupt:
        log("BOT", "dihentikan")
        return 0


if __name__ == "__main__":
    sys.exit(main())
