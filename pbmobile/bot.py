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
import hashlib
import math
import random
import sys
import time
import urllib.request

from .accounts import AccountStore
from .protocol import (
    AuthError, BattleClient, PMClient, dist, make_device, make_fp,
    owned_bot_ents, weapon_damage, weapon_item,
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
        gb=False, gb_dummies="", gb_max=0, gb_pw=None, gb_enemies=1, gb_teammates=0,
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


_Q8_CACHE = {"src": None, "tried": 0.0}


def _q8_source():
    """Ambil source function Q50a55451 dari bundle.js (dipakai checksum q8)."""
    now = time.time()
    if _Q8_CACHE["src"] is not None:
        return _Q8_CACHE["src"]
    if now - _Q8_CACHE["tried"] < 60.0:
        return None
    _Q8_CACHE["tried"] = now
    try:
        req = urllib.request.Request(
            "https://pbmobile.ch/static/game/bundle.js",
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                                   "Chrome/146.0.0.0 Safari/537.36"})
        text = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", "replace")
        text = text.rstrip()
        i = text.find("function Q50a55451")
        suffix = ").call(this);"
        if i >= 0 and text.endswith(suffix):
            _Q8_CACHE["src"] = text[i:-len(suffix)]
    except Exception:
        pass
    return _Q8_CACHE["src"]


def _q8_msg(sid):
    src = _q8_source()
    if not src or not sid:
        return None
    try:
        return hashlib.sha256((str(sid) + "|" + src).encode("utf-8")).hexdigest()[:16]
    except Exception:
        return None


def _send_shot_fx(tb):
    """Kirim event tembakan seperti client web (dipakai server untuk validasi)."""
    try:
        pos = getattr(tb, "pos", [0.0, 0.0, 0.0])
        tb._send({
            "t": "fx", "k": "shot", "id": tb.sid,
            "ts": int(time.time() * 1000),
            "o": [round(float(pos[0]), 2), round(float(pos[1]), 2),
                  round(float(pos[2]), 2)],
            "d": [0.0, 0.0, -1.0],
            "w": int(getattr(tb, "weapon", 0) or 103004),
        })
    except Exception:
        pass


def _send_q8(tb):
    try:
        msg = _q8_msg(tb.sid)
        if msg:
            tb._send({"t": "jserr", "where": "q8", "msg": msg})
    except Exception:
        pass


def _merge_acct_stats(st, acct, login=None):
    """Salin rank/exp/gold/cash dari paket acct ke dict stats (untuk GUI).

    exp_start dicatat sekali di awal supaya GUI bisa menampilkan selisih
    (exp yang didapat selama sesi). Balikkan True kalau exp berubah.
    """
    if not acct or st is None:
        return False
    s = acct.get("stats") or {}
    try:
        exp = int(s.get("exp") or 0)
    except Exception:
        exp = 0
    if "exp_start" not in st:
        st["exp_start"] = exp
    old_exp = st.get("exp")
    start = int(st.get("exp_start") or 0)
    if s.get("exp") is not None:
        st["exp"] = exp
        st["exp_gain"] = max(0, exp - start)
    for key, val in (("rank", s.get("rank")), ("exp_base", s.get("base")),
                     ("exp_next", s.get("next"))):
        if val is not None:
            st[key] = val
    for key in ("gold", "cash"):
        if acct.get(key) is not None:
            st[key] = acct.get(key)
    if acct.get("name") or acct.get("login"):
        st["name"] = acct.get("name") or acct.get("login")
    elif login and not st.get("name"):
        st["name"] = login
    return old_exp is not None and st.get("exp") != old_exp


def _extract_result(end_msg, my_id, my_team=None, fallback=None):
    """Ambil statistik akhir match untuk paket result dari pesan `end` server."""
    fb = fallback or {}
    out = {
        "kills": int(fb.get("kills") or 0), "deaths": int(fb.get("deaths") or 0),
        "heads": int(fb.get("heads") or 0), "assists": 0, "missions": 0, "win": 0,
    }
    score = None
    if isinstance(end_msg, dict):
        score = end_msg.get("score")
        for e in end_msg.get("ents") or []:
            try:
                if str(e.get("id")) == str(my_id):
                    for k in ("kills", "deaths", "heads", "assists", "missions"):
                        if e.get(k) is not None:
                            out[k] = int(e.get(k) or 0)
                    if my_team is None and e.get("team") is not None:
                        my_team = int(e.get("team") or 0)
                    break
            except Exception:
                continue
    if isinstance(score, (list, tuple)) and len(score) >= 2 and my_team in (0, 1):
        a = float(score[my_team] or 0)
        b = float(score[1 - my_team] or 0)
        out["win"] = 1 if a > b else (0 if a < b else -1)
    return out


def _report_result(client, mode, fields, bots, secs, emit, stats=None,
                   store=None, login=None, treino=False):
    """Kirim {t:'result'} ke lobby lalu perbarui statistik/profil akun."""
    try:
        m = client.report_result(
            mode=mode or "dm", win=fields.get("win", 0),
            kills=fields.get("kills", 0), deaths=fields.get("deaths", 0),
            heads=fields.get("heads", 0), assists=fields.get("assists", 0),
            missions=fields.get("missions", 0), bots=bots, secs=secs,
            treino=treino)
    except Exception as exc:
        emit("BOT", "lapor hasil match gagal: %s" % exc)
        return None
    if not m:
        emit("BOT", "lapor hasil match: server tidak membalas")
        return None
    if m.get("err"):
        emit("BOT", "lapor hasil match ditolak: %s" % m.get("err"))
    acct = m.get("acct")
    if acct:
        if stats is not None:
            _merge_acct_stats(stats, acct, login)
        if store is not None and login:
            store.save_profile(login, acct)
    r = m.get("result") or {}
    if r:
        bits = []
        if r.get("exp") is not None:
            bits.append("+%s EXP" % r.get("exp"))
        if r.get("point") is not None:
            bits.append("+%s gold" % r.get("point"))
        if r.get("up"):
            bits.append("naik pangkat -> %s" % r.get("rank"))
        emit("OK", "hasil match: " + (", ".join(bits) if bits else "tercatat"))
    elif acct:
        emit("BOT", "hasil match tercatat (exp %s)" % (acct.get("stats") or {}).get("exp"))
    return m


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
        "exp": 0, "exp_gain": 0, "rank": 0, "gold": 0, "cash": 0,
        "exp_base": 0, "exp_next": 0, "name": "",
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
    _merge_acct_stats(stats, acct, user)
    if acc is not None and client.acct:
        store.save_profile(user, client.acct)
    report(True, phase="login", account=user, message="login ok")
    emit("BOT", "login OK sebagai %s (gold=%s cash=%s exp=%s)" % (
        acct.get("name") or acct.get("login") or user, acct.get("gold"),
        acct.get("cash"), (acct.get("stats") or {}).get("exp")))

    if acct.get("needNick") and args.nick:
        chk = client.check_nick(args.nick)
        if chk and chk.get("err"):
            emit("BOT", "nick ditolak: %s" % chk["err"])
        else:
            client.set_nick(args.nick)
            acct = client.acct or acct
            _merge_acct_stats(stats, acct, user)
            if acc is not None and client.acct:
                store.save_profile(user, client.acct)
            report(True, phase="login", account=user, message="nick diset")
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
            tr_res = {}
            tr_my_id = None
            try:
                tb.connect()
                tr_my_id = str(tb.sid)
                tb.weapon = weapon
                emit("BOT", "latihan mulai; main %ss" % args.training_seconds)
                shots, kills = run_match(tb, tr_my_id, weapon, dmg, args,
                                         args.training_seconds, emit=emit,
                                         stop_event=stop_event, on_stats=on_stats,
                                         stats=stats, result_sink=tr_res)
                if tb.acct:
                    _merge_acct_stats(stats, tb.acct, user)
                    if acc is not None:
                        store.save_profile(user, tb.acct)
                emit("BOT", "latihan selesai: %d hit, ~%d kill" % (shots, kills))
                tb.close()
            except Exception as exc:
                emit("BOT", "latihan gagal: %s" % exc)
            time.sleep(1.0)
            if _stopped(stop_event):
                emit("BOT", "dihentikan")
                return 0
            # sambung ulang lobby (sesi baru) untuk lapor hasil & cek gerbang latihan
            client = PMClient(device=dev, fp=fpv, platform=args.platform, log=plog)
            try:
                client.connect_lobby(edge)
                client.login(user, password)
                if tr_res:
                    fields = _extract_result(tr_res.get("end"), tr_my_id, None, tr_res)
                    _report_result(client, "dm", fields, bots=tr_res.get("bots", 0),
                                   secs=tr_res.get("secs", 0), emit=emit,
                                   stats=stats, store=store, login=user, treino=True)
                if client.acct:
                    _merge_acct_stats(stats, client.acct, user)
                    if acc is not None:
                        store.save_profile(user, client.acct)
                emit("BOT", "status latihan sekarang (tr_st) = %s" % client.training_status())
            except Exception as exc:
                emit("BOT", "gagal login ulang setelah latihan: %s" % exc)
                return 7

    if getattr(args, "training_only", False):
        emit("BOT", "mode latihan saja: selesai (exp +%s)" % stats.get("exp_gain", 0))
        report(True, phase="selesai", remaining=0.0, message="latihan selesai")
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
    res = {}
    shots, kills = run_match(battle, my_id, weapon, dmg, args, args.seconds,
                             emit=emit, stop_event=stop_event, on_stats=on_stats,
                             stats=stats, result_sink=res)
    if battle.acct:
        _merge_acct_stats(stats, battle.acct, user)
        if acc is not None:
            store.save_profile(user, battle.acct)
    try:
        battle.close()
    except Exception:
        pass
    room_obj = client.room if isinstance(client.room, dict) else (
        room if isinstance(room, dict) else {})
    room_mode = room_obj.get("mode") or args.mode or "dm"
    my_team = None
    for mm in room_obj.get("members") or []:
        if str(mm.get("id")) == str(client.sid):
            try:
                my_team = int(mm.get("team") or 0)
            except Exception:
                pass
            break
    fields = _extract_result(res.get("end"), my_id, my_team, res)
    _report_result(client, room_mode, fields, bots=res.get("bots", 0),
                   secs=res.get("secs", args.seconds), emit=emit, stats=stats,
                   store=store, login=user)
    emit("BOT", "selesai: %d paket hit terkirim, ~%d kill, exp +%s" % (
        shots, kills, stats.get("exp_gain", 0)))
    report(True, phase="selesai", shots=shots, kills=kills, remaining=0.0, message="selesai")
    client.close()
    return 0


def run_match(battle, my_id, weapon, dmg, args, seconds,
              emit=None, stop_event=None, on_stats=None, stats=None,
              result_sink=None):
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
    next_q8 = 0.0
    loaded_sent = 0
    go_seen = False
    # kabari server aset siap sebelum menembak (seperti client web)
    try:
        battle.send_loaded()
        loaded_sent = 1
    except Exception:
        pass
    shots = 0
    kills = 0
    deaths = 0
    head_hits = 0
    end_msg = None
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
                    deaths += 1
                    emit("BOT", "mati")
                if str(ev.get("killer")) == my_id:
                    kills += 1
                    emit("KILL", "kill! total=%d" % kills)
                    report(True, kills=kills, shots=shots)
            elif t == "end":
                end_msg = ev
                emit("BOT", "match selesai (pesan end)")
                end = min(end, now + 1.0)
            elif t == "go":
                go_seen = True
                emit("BOT", "GO!")
            elif t == "round":
                emit("BOT", "round: %s" % str(ev)[:120])
            elif t == "acct":
                acct_now = ev.get("acct") or getattr(battle, "acct", None)
                if _merge_acct_stats(st, acct_now, getattr(battle, "nick", None)):
                    emit("BOT", "exp sekarang: %s (rank %s)" % (
                        st.get("exp"), st.get("rank")))
                report(True, phase=st.get("phase") or "match")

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
                    head_hits += 1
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
        if now >= next_q8:
            _send_q8(battle)
            next_q8 = now + 1.0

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

    if result_sink is not None:
        result_sink.update({
            "end": end_msg, "bots": len(bots),
            "secs": int(max(0.0, time.time() - t0)),
            "kills": kills, "deaths": deaths, "heads": head_hits,
        })
    try:
        battle.leavegame()
    except Exception:
        pass
    return shots, kills


def _connect_login(cred, platform, emit, stop_event=None, attempts=3):
    """Connect + login lobby dengan retry ringan kalau server menolak sementara."""
    last = None
    for i in range(attempts):
        if _stopped(stop_event):
            raise TimeoutError("dihentikan")
        c = PMClient(device=cred.get("device") or None, fp=cred.get("fp") or None,
                     platform=platform, log=emit)
        try:
            c.connect_lobby()
            c.login(cred["user"], cred["password"])
            return c
        except AuthError as exc:
            try:
                c.close()
            except Exception:
                pass
            last = exc
            txt = (exc.text or "").lower()
            if "desatualizado" in txt or "timeout" in txt or "sem servidor" in txt:
                time.sleep(1.5 * (i + 1))
                continue
            raise
        except Exception as exc:
            try:
                c.close()
            except Exception:
                pass
            last = exc
            time.sleep(1.2 * (i + 1))
    raise last


def _gb_dummy_list(args, store, main_user, emit):
    """Daftar akun dummy untuk GB, sudah dibagi peran: musuh (tim lawan) atau
    teman (satu tim dengan akun utama, buat penuhi syarat minimal pemain)."""
    cands = []
    if getattr(args, "gb_dummies", ""):
        for item in str(args.gb_dummies).split(","):
            item = item.strip()
            if not item:
                continue
            login, _, pw = item.partition(":")
            acc = store.find(login) or {}
            cands.append({
                "user": login, "password": pw or acc.get("password") or "",
                "device": acc.get("device") or None, "fp": acc.get("fp") or None,
            })
    else:
        for acc in store.dummies():
            if not acc.get("registered"):
                continue
            if acc.get("id") == main_user:
                continue
            cands.append({
                "user": acc["id"], "password": acc.get("password") or "",
                "device": acc.get("device") or None, "fp": acc.get("fp") or None,
            })
    # buang duplikat
    seen = set()
    uniq = []
    for d in cands:
        if d["user"] in seen:
            continue
        seen.add(d["user"])
        uniq.append(d)
    cands = uniq
    maxn = int(getattr(args, "gb_max", 0) or 0)
    if maxn > 0:
        cands = cands[:maxn]
    n_enemy = max(1, int(getattr(args, "gb_enemies", 1) or 1))
    n_team = max(0, int(getattr(args, "gb_teammates", 0) or 0))
    if len(cands) < n_enemy + n_team:
        emit("BOT", "dummy tersedia %d, diminta %d musuh + %d teman (pakai yang ada)"
             % (len(cands), n_enemy, n_team))
    enemies = cands[:n_enemy]
    team = cands[n_enemy:n_enemy + n_team]
    for d in enemies:
        d["side"] = "enemy"
    for d in team:
        d["side"] = "team"
    return enemies + team


def run_gb(args, dummies=None, logger=None, stop_event=None, on_stats=None):
    """Mode GB: akun utama eksekusi (nembak), akun dummy jadi korban.

    Alur: login semua akun -> latihan otomatis kalau masih wajib -> akun utama
    bikin room (ai=0) -> semua dummy join -> host start -> akun utama nembak
    dummy terus-menerus (dummy diam lalu respawn) buat cari EXP.
    """
    emit = logger or log
    stats = {"phase": "login", "account": None, "shots": 0, "kills": 0, "bots": 0,
             "remaining": 0.0, "total": 0.0, "message": "",
             "exp": 0, "exp_gain": 0, "rank": 0, "gold": 0, "cash": 0,
             "exp_base": 0, "exp_next": 0, "name": ""}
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
    main_login = args.user
    if not main_login:
        utama = store.utama()
        main_login = utama.get("id") if utama else None
    if not main_login:
        emit("BOT", "GB butuh akun utama (--user atau akun utama tersimpan).")
        return 1
    main_acc = store.find(main_login) or {}
    main_cred = {
        "user": main_login,
        "password": args.password or main_acc.get("password") or "",
        "device": main_acc.get("device") or None,
        "fp": main_acc.get("fp") or None,
    }
    if not main_cred["password"]:
        emit("BOT", "Password akun utama %s belum diisi." % main_login)
        return 1
    if dummies is None:
        dummies = _gb_dummy_list(args, store, main_login, emit)
    dummies = [dict(d) for d in dummies if d.get("user") and d["user"] != main_login]
    if not dummies:
        emit("BOT", "GB tidak punya akun dummy korban. Buat/daftar akun dummy dulu di GUI.")
        return 1
    for d in dummies:
        if d.get("side") not in ("enemy", "team"):
            d["side"] = "enemy"
    enemies = [d for d in dummies if d["side"] == "enemy"]
    teams = [d for d in dummies if d["side"] == "team"]
    if not enemies and teams:
        moved = teams.pop()
        moved["side"] = "enemy"
        enemies.append(moved)
    if not enemies:
        emit("BOT", "GB butuh minimal 1 akun dummy musuh (tim lawan).")
        return 1
    emit("BOT", "GB: utama=%s | musuh=%s | teman=%s" % (
        main_login,
        ", ".join(d["user"] for d in enemies) or "-",
        ", ".join(d["user"] for d in teams) or "-"))
    report(True, phase="login", account=main_login, message="cek akun")

    creds = [main_cred] + dummies
    for cred in creds:
        if not cred.get("device"):
            cred["device"] = make_device()
        if not cred.get("fp"):
            cred["fp"] = make_fp()
    # 1) pastikan semua akun lepas gerbang latihan (tr_st = 0)
    for cred in creds:
        if _stopped(stop_event):
            emit("BOT", "dihentikan")
            return 0
        try:
            probe = _connect_login(cred, args.platform, plog, stop_event)
        except Exception as exc:
            emit("BOT", "login %s gagal: %s" % (cred["user"], exc))
            return 3
        tr = None
        try:
            tr = probe.training_status()
        except Exception:
            pass
        cred["edge"] = probe.edge
        probe.close()
        if tr in (1, 2) and not args.skip_training:
            emit("BOT", "akun %s masih wajib latihan (tr=%s): latihan %ss dulu..."
                 % (cred["user"], tr, args.training_seconds))
            report(True, phase="latihan", account=cred["user"],
                   message="latihan akun baru", remaining=float(args.training_seconds),
                   total=float(args.training_seconds))
            targs = make_args(user=cred["user"], password=cred["password"],
                              training_only=True, training_seconds=args.training_seconds,
                              nick=args.nick if cred is main_cred else "",
                              platform=args.platform, accounts=args.accounts)
            code = run_bot(targs, logger=logger, stop_event=stop_event, on_stats=on_stats)
            if code != 0:
                emit("BOT", "latihan %s gagal (kode %s)" % (cred["user"], code))
                return 7
            # segarkan device/fp dari store setelah latihan (akun baru dapat device)
            acc_after = store.find(cred["user"]) or {}
            cred["device"] = cred["device"] or acc_after.get("device") or None
            cred["fp"] = cred["fp"] or acc_after.get("fp") or None
        elif tr not in (0, 3, None):
            emit("BOT", "peringatan: status latihan %s = %s" % (cred["user"], tr))
        time.sleep(0.4)

    hosts = {}
    battles = {}
    try:
        # 2) login semua akun untuk lobby
        for cred in creds:
            if _stopped(stop_event):
                emit("BOT", "dihentikan")
                return 0
            hosts[cred["user"]] = _connect_login(cred, args.platform, plog, stop_event)
        main_c = hosts[main_login]
        if main_c.acct:
            _merge_acct_stats(stats, main_c.acct, main_login)
        for cred in creds:
            hc = hosts.get(cred["user"])
            if hc is not None and hc.acct and store.find(cred["user"]) is not None:
                store.save_profile(cred["user"], hc.acct)
        # dummy baru biasanya belum punya nick; pilih nick supaya akun lengkap
        for cred in creds[1:]:
            hc = hosts.get(cred["user"])
            if hc is None or not hc.acct or not hc.acct.get("needNick"):
                continue
            try:
                nick = cred["user"]
                chk = hc.check_nick(nick)
                if chk and chk.get("err"):
                    nick = (nick[:11] + str(random.randint(10, 99)))
                hc.set_nick(nick)
                emit("BOT", "nick dummy %s diset: %s" % (cred["user"], nick))
                if hc.acct and store.find(cred["user"]) is not None:
                    store.save_profile(cred["user"], hc.acct)
            except Exception as exc:
                emit("BOT", "gagal atur nick dummy %s: %s" % (cred["user"], exc))
        report(True, phase="room", account=main_login, message="buat room GB",
               shots=0, kills=0, remaining=float(args.seconds), total=float(args.seconds))

        # 3) akun utama bikin room terkunci (password) supaya cuma dummy kita
        #    yang masuk — bukan pemain random
        room_pw = getattr(args, "gb_pw", None)
        if room_pw is None:
            room_pw = "".join(random.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(4))
        room = main_c.create_room(
            title=args.title or "GB EXP", map_name=args.map, mode=args.mode,
            kills=args.kills, time_min=args.time_min, ai=0, pw=room_pw or "",
            balance=0 if teams else 1,
        )
        room_id = room.get("id")
        if not room_id:
            emit("BOT", "gagal membuat room GB")
            return 4
        emit("BOT", "room GB #%s dibuat (%s, %s, kills %s, %s menit, sandi '%s') — "
                    "cuma akun utama + dummy kita yang masuk"
             % (room_id, args.map, args.mode, args.kills, args.time_min, room_pw))
        joined = []
        for d in dummies:
            c = hosts.get(d["user"])
            if c is None:
                continue
            try:
                c.join_room(room_id, pw=room_pw or None)
                joined.append(d)
                emit("BOT", "dummy %s masuk room" % d["user"])
            except Exception as exc:
                emit("BOT", "dummy %s gagal masuk room: %s" % (d["user"], exc))
            time.sleep(0.25)
        if not joined:
            emit("BOT", "tidak ada dummy yang berhasil masuk room")
            return 4

        # atur tim: dummy 'teman' masuk tim akun utama, dummy 'musuh' di tim lawan
        for ev in main_c.poll():
            if ev.get("t") == "room":
                room = ev.get("room") or room
        main_team = 0
        for m in (room or {}).get("members") or []:
            if str(m.get("id")) == str(main_c.sid):
                main_team = int(m.get("team") or 0)
        want_team = {}
        for d in joined:
            want_team[d["user"]] = main_team if d.get("side") == "team" else 1 - main_team
        for d in joined:
            c = hosts.get(d["user"])
            if c is None:
                continue
            acct_d = c.acct or {}
            equip = acct_d.get("equip") or {}
            tgt = want_team[d["user"]]
            ch = (equip.get("red") if tgt == 0 else equip.get("blue")) or (
                "redbulls" if tgt == 0 else "acidpol")
            c.drain(("room",))
            c._send({"t": "set", "team": tgt, "chara": ch})
            time.sleep(0.25)
        time.sleep(0.5)
        for ev in main_c.poll():
            if ev.get("t") == "room":
                room = ev.get("room") or room
        got_team = {}
        for m in (room or {}).get("members") or []:
            got_team[str(m.get("id"))] = int(m.get("team") or 0)
        for d in joined:
            c = hosts.get(d["user"])
            cur = got_team.get(str(c.sid)) if c is not None else None
            if cur != want_team[d["user"]]:
                emit("BOT", "peringatan: tim %s belum sesuai (server=%s, mau=%s)"
                     % (d["user"], cur, want_team[d["user"]]))
        emit("BOT", "tim diatur: utama=tim%d | musuh=%s | teman=%s" % (
            main_team,
            ", ".join(d["user"] for d in joined if d.get("side") != "team") or "-",
            ", ".join(d["user"] for d in joined if d.get("side") == "team") or "-"))

        # 4) tunggu semua anggota masuk, lalu semua PRONTO (ready) dan host start.
        #    Server minta pemain tim lain PRONTO dulu sebelum match bisa dimulai.
        need = 1 + len(joined)
        deadline = time.time() + max(6.0, float(args.wait_players or 12))
        while time.time() < deadline and room_players(room) < need:
            if _stopped(stop_event):
                break
            for ev in main_c.poll():
                if ev.get("t") == "room":
                    room = ev.get("room") or room
                elif ev.get("t") == "error":
                    emit("BOT", "error: %s" % ev.get("text"))
            time.sleep(0.2)
        emit("BOT", "anggota room: %d/%d. Semua siap (PRONTO), host kirim start."
             % (room_players(room), need))
        main_start = None
        for attempt in range(4):
            if _stopped(stop_event):
                break
            for cred in [main_cred] + joined:
                c = hosts.get(cred["user"])
                if c is not None:
                    try:
                        c.set_ready(True)
                    except Exception:
                        pass
            time.sleep(0.4)
            main_c.start_match()
            ev = main_c.wait_for(("start", "battle", "error"), 2.5)
            if ev is None:
                continue
            if ev.get("t") == "error":
                emit("BOT", "start ditolak server: %s" % ev.get("text"))
                time.sleep(0.9)
                continue
            main_start = ev
            break
        if main_start is None:
            emit("BOT", "host gagal start match (server belum mengizinkan ready)")
            return 5
        # battle info untuk akun utama dari pesan start/battle yang sudah didapat
        def _battle_from(ev):
            battle = ev.get("battle") or {}
            u, k = battle.get("u"), battle.get("k")
            if not (u and k) and ev.get("t") == "start":
                ev2 = main_c.wait_for("battle", 1.5)
                if ev2:
                    battle = ev2.get("battle") or {}
                    u, k = battle.get("u"), battle.get("k")
            return u, k

        # 5) semua akun pindah ke game (battle)
        main_u, main_k = _battle_from(main_start)
        targets = [(main_cred, main_u, main_k)]
        for cred in joined:
            c = hosts.get(cred["user"])
            if c is None:
                continue
            try:
                u, k, _r = c.wait_start(timeout=15, stop_event=stop_event)
            except Exception as exc:
                emit("BOT", "start %s: %s" % (cred["user"], exc))
                continue
            targets.append((cred, u, k))
        for cred, u, k in targets:
            if _stopped(stop_event):
                break
            c = hosts.get(cred["user"])
            if c is None:
                continue
            sid0, tok0, edge0 = c.sid, c.tok, c.edge
            dev0, fp0 = c.device, c.fp
            c.close()
            time.sleep(0.15)
            tb = BattleClient(u, k, sid0, tok0, cred["user"], device=dev0, fp=fp0,
                              platform=args.platform, log=plog,
                              edge=edge0 or cred.get("edge"))
            try:
                tb.connect()
            except Exception as exc:
                emit("BOT", "battle %s gagal: %s" % (cred["user"], exc))
                continue
            # kabari server aset sudah siap SEBELUM menembak (seperti client web)
            try:
                tb.send_loaded()
            except Exception:
                pass
            battles[cred["user"]] = tb
        if main_login not in battles:
            emit("BOT", "koneksi battle akun utama gagal")
            return 6
        if len(battles) < 2:
            emit("BOT", "hanya %d akun yang tersambung ke match (dummy gagal gabung?)"
                 % len(battles))

        main_b = battles[main_login]
        main_id = str(main_b.sid)
        main_acct = main_b.acct or main_acc
        weapon = weapon_item(main_acct) or args.weapon
        dmg = args.dmg if args.dmg is not None else weapon_damage(main_acct)
        enemy_names = {d["user"] for d in enemies if d["user"] in battles}
        team_names = {d["user"] for d in teams if d["user"] in battles}
        dummy_ids = {}
        for uname, tb in battles.items():
            if uname == main_login:
                tb.weapon = weapon
                continue
            acct_d = tb.acct or {}
            tb.weapon = weapon_item(acct_d) or 103004
            if uname in enemy_names:
                dummy_ids[uname] = str(tb.sid)
        if not dummy_ids:
            emit("BOT", "tidak ada dummy musuh di match")
            return 6
        emit("BOT", "GB mulai! utama=%s | musuh=%s | teman=%s (dmg=%s, delay=%ss, %ss)"
             % (main_id,
                ", ".join("%s=%s" % (u, i) for u, i in dummy_ids.items()),
                ", ".join(u for u in team_names) or "-",
                dmg, args.delay, args.seconds))
        report(True, phase="match", account=main_login, message="GB jalan",
               shots=0, kills=0, remaining=float(args.seconds), total=float(args.seconds))

        t0 = time.time()
        g = ((getattr(main_b, "game", None) or {}).get("game") or {})
        now_srv = float((getattr(main_b, "game", None) or {}).get("now") or 0)
        battle_end = 0.0
        if g.get("ends") and now_srv:
            battle_end = time.time() + (float(g["ends"]) - now_srv)
        end = t0 + args.seconds
        next_state = 0.0
        next_hit = t0 + 0.5
        next_loaded = t0 + 1.0
        next_inp = t0 + 60.0
        next_report = t0 + 0.3
        next_q8 = t0
        loaded_sent = {u: 1 for u in battles}
        alive = {did: True for did in dummy_ids.values()}
        hp_map = {did: 100.0 for did in dummy_ids.values()}
        dead_since = {}
        next_spawn = {}
        sid_to_user = {str(tb.sid): u for u, tb in battles.items()}
        shots = 0
        kills = 0
        deaths = 0
        main_deaths = 0
        head_hits = 0
        end_msg = None
        go_seen = False
        main_dead_since = None
        # dummy ikut bergerak + menembak akun utama supaya dihitung server
        # sebagai pemain yang ikut bertanding (syarat hadiah/EXP)
        enemy_meta = {}
        for uname, tb in battles.items():
            if uname == main_login:
                continue
            acct_d = tb.acct or {}
            enemy_meta[uname] = {
                "tb": tb, "weapon": tb.weapon or 103004,
                "dmg": weapon_damage(acct_d) or 27.0,
                "hit_sent": 0, "next_hit": t0 + 1.0,
            }
        first_enemy = next((u for u in battles if u != main_login), None)
        tag_tasks = []
        dummy_tags_assigned = 0

        while time.time() < end:
            now = time.time()
            if _stopped(stop_event):
                emit("BOT", "dihentikan")
                break
            if battle_end and now > battle_end + 5:
                emit("BOT", "waktu match habis di server")
                break
            for uname, tb in battles.items():
                evs = tb.poll()
                if uname != main_login:
                    for ev in evs:
                        t = ev.get("t")
                        if t == "go":
                            go_seen = True
                        elif t == "error":
                            emit("BOT", "error (%s): %s" % (uname, ev.get("text")))
                    continue  # event game lain diproses dari koneksi akun utama
                for ev in evs:
                    t = ev.get("t")
                    if t == "error":
                        emit("BOT", "error (%s): %s" % (uname, ev.get("text")))
                    elif t == "hp":
                        eid = str(ev.get("id"))
                        if eid in hp_map:
                            hp_map[eid] = float(ev.get("hp") or 0)
                    elif t == "kill":
                        victim = str(ev.get("victim"))
                        killer = str(ev.get("killer"))
                        if victim == main_id:
                            main_deaths += 1
                            if not main_b.dead:
                                main_b.dead = True
                                main_dead_since = now
                                try:
                                    main_b.kcskip()
                                except Exception:
                                    pass
                        if victim in alive and ev.get("fix"):
                            continue  # koreksi server, bukan kill baru
                        if victim in alive and not alive[victim]:
                            continue
                        if victim in alive:
                            alive[victim] = False
                            hp_map[victim] = 0.0
                            dead_since[victim] = now
                            next_spawn[victim] = now + 1.2
                            # pemain yang mati mengirim kcskip supaya kill diproses
                            vu = sid_to_user.get(victim)
                            vtb = battles.get(vu) if vu else None
                            if vtb is not None:
                                try:
                                    vtb.kcskip()
                                except Exception:
                                    pass
                            if killer == main_id:
                                kills += 1
                                deaths += 1
                                emit("KILL", "kill %s (total %d)"
                                     % (sid_to_user.get(victim, victim), kills))
                                report(True, kills=kills, shots=shots)
                    elif t == "spawn":
                        eid = str(ev.get("id"))
                        if eid == main_id:
                            main_b.dead = False
                            main_dead_since = None
                        if eid in alive:
                            alive[eid] = True
                            hp_map[eid] = 100.0
                            dead_since.pop(eid, None)
                    elif t == "end":
                        end_msg = ev
                        emit("BOT", "match selesai (pesan end)")
                        end = min(end, now + 1.5)
                    elif t == "go":
                        go_seen = True
                        emit("BOT", "GO!")
                    elif t == "loadp":
                        emit("BOT", "memuat aset %s/%s" % (ev.get("n"), ev.get("of")))
                    elif t == "ktag":
                        tid = ev.get("id")
                        pos = ev.get("p") or [0.0, 0.0, 0.0]
                        if first_enemy and dummy_tags_assigned < 2:
                            taker = first_enemy
                            dummy_tags_assigned += 1
                        else:
                            taker = main_login
                        emit("BOT", "kado jatuh: id=%s pos=%s untuk %s"
                             % (tid, pos, taker))
                        tag_tasks.append({
                            "id": tid, "p": pos, "taker": taker,
                            "at": now, "next_try": now + 0.2, "tries": 0,
                        })
                    elif t == "ktake":
                        tid = ev.get("id")
                        by = str(ev.get("by"))
                        emit("OK", "kado diambil: id=%s oleh %s (score %s)" % (
                            tid, sid_to_user.get(by, by), ev.get("score")))
                        tag_tasks[:] = [x for x in tag_tasks
                                        if str(x["id"]) != str(tid)]
                    elif t == "kgone":
                        tid = ev.get("id")
                        tag_tasks[:] = [x for x in tag_tasks
                                        if str(x["id"]) != str(tid)]
                    elif t == "acct":
                        acct_now = ev.get("acct") or {}
                        if acct_now:
                            _merge_acct_stats(stats, acct_now, main_login)
                            st_now = acct_now.get("stats") or {}
                            emit("BOT", "acct utama: gold=%s exp=%s (+%s)"
                                 % (acct_now.get("gold"), st_now.get("exp"),
                                    stats.get("exp_gain", 0)))
                            report(True, phase="match", account=main_login)
                            if store.find(main_login) is not None:
                                store.save_profile(main_login, acct_now)
            # kirim loaded ulang sekali kalau belum ada go (jaga-jaga paket hilang)
            if not go_seen and now >= next_loaded:
                for uname, tb in battles.items():
                    if loaded_sent.get(uname, 0) < 2:
                        try:
                            tb.send_loaded()
                        except Exception:
                            pass
                        loaded_sent[uname] = loaded_sent.get(uname, 0) + 1
                next_loaded = now + 2.5
            if main_b.closed_reason:
                emit("BOT", "koneksi match tertutup: %s" % main_b.closed_reason)
                end = min(end, now + 0.5)
            # posisi rutin: dummy bergerak pelan di sekitar titik awal, yang mati berhenti kirim
            if now >= next_state:
                next_state = now + args.state_interval
                main_tag_p = None
                dummy_tag_p = {}
                for task in tag_tasks:
                    if task["taker"] == main_login:
                        if main_tag_p is None:
                            main_tag_p = task["p"]
                    else:
                        dummy_tag_p.setdefault(task["taker"], task["p"])
                for uname, tb in battles.items():
                    try:
                        is_main = (uname == main_login)
                        if is_main:
                            if not tb.dead:
                                if main_tag_p:
                                    tb.send_state(x=main_tag_p[0], y=main_tag_p[1],
                                                  z=main_tag_p[2])
                                else:
                                    tb.send_state()
                        else:
                            if alive.get(str(tb.sid), True):
                                if uname in dummy_tag_p:
                                    p = dummy_tag_p[uname]
                                    tb.send_state(x=p[0], y=p[1], z=p[2],
                                                  yaw=0.0, weapon=tb.weapon, moving=1)
                                else:
                                    idx = list(battles.keys()).index(uname)
                                    mx = math.sin(now * 0.7 + idx * 1.3) * 1.2
                                    mz = math.cos(now * 0.9 + idx * 1.1) * 1.2
                                    tb.send_state(x=mx, y=0.0, z=mz,
                                                  yaw=now % 6.283, weapon=tb.weapon,
                                                  moving=1)
                    except Exception:
                        pass
            # ambil dog tag (kado) setelah posisi di atas terkirim
            for task in list(tag_tasks):
                if now - task["at"] > 13.0:
                    tag_tasks.remove(task)
                    continue
                if now < task["next_try"]:
                    continue
                taker = task["taker"]
                if taker == main_login:
                    taker_tb = main_b
                    ready = not main_b.dead
                else:
                    taker_tb = battles.get(taker)
                    ready = (taker_tb is not None
                             and alive.get(str(taker_tb.sid), True))
                if not ready:
                    continue
                try:
                    taker_tb._send({"t": "ktake", "id": task["id"],
                                    "by": str(taker_tb.sid)})
                    taker_tb._send({"t": "wpick", "id": task["id"]})
                except Exception:
                    pass
                task["tries"] += 1
                task["next_try"] = now + 0.4
            # akun utama respawn kalau mati
            if main_b.dead and main_dead_since is not None and now - main_dead_since >= 1.5:
                try:
                    main_b.spawnme()
                except Exception:
                    pass
                main_dead_since = now
            # dummy menembak akun utama beberapa kali (partisipasi lawan)
            if first_enemy is not None:
                meta = enemy_meta.get(first_enemy)
                if meta and meta["hit_sent"] < 3 and now >= meta["next_hit"]:
                    tb = meta["tb"]
                    if alive.get(str(tb.sid), True):
                        try:
                            _send_shot_fx(tb)
                            tb.hit(main_id, dmg=meta["dmg"], weapon=meta["weapon"])
                            meta["hit_sent"] += 1
                            meta["next_hit"] = now + 4.0
                            if meta["hit_sent"] == 1:
                                emit("BOT", "dummy %s ikut menembak utama "
                                            "(syarat hadiah EXP)" % first_enemy)
                        except Exception:
                            pass
            # dummy yang mati minta respawn (tunggu pesan 'spawn' dari server)
            for did, is_alive in list(alive.items()):
                if is_alive:
                    continue
                when = next_spawn.get(did, 0.0)
                if now >= when and now - dead_since.get(did, now) >= 1.2:
                    uname = sid_to_user.get(did)
                    tb = battles.get(uname)
                    if tb is not None:
                        tb.spawnme()
                        next_spawn[did] = now + 2.0
            # akun utama nembak dummy (pilih yang hp-nya masih paling besar)
            if now >= next_hit:
                if not main_b.dead:
                    target = None
                    best_hp = -1.0
                    for did, is_alive in alive.items():
                        if not is_alive:
                            continue
                        h = hp_map.get(did, 100.0)
                        if h > best_hp:
                            best_hp = h
                            target = did
                    if target is not None:
                        try:
                            _send_shot_fx(main_b)
                            if args.head and shots % 3 == 0:
                                main_b.hit(target, dmg=dmg * 2.5, head=True, weapon=weapon)
                                head_hits += 1
                            else:
                                main_b.hit(target, dmg=dmg, weapon=weapon)
                        except Exception:
                            pass
                        shots += 1
                        emit("HIT", "hit %s dmg %s" % (sid_to_user.get(target, target),
                                                       round(dmg, 1)))
                        next_hit = now + args.delay
                    else:
                        next_hit = now + 0.15
                else:
                    next_hit = now + 0.2
            # laporan input untuk semua akun
            if now >= next_inp:
                for tb in battles.values():
                    try:
                        tb.inp(3, 8, 25)
                    except Exception:
                        pass
                next_inp = now + 60.0
            if now >= next_q8:
                for tb in battles.values():
                    _send_q8(tb)
                next_q8 = now + 1.0
            if now >= next_report:
                next_report = now + 0.3
                remain = max(0.0, min(end - now, (battle_end + 5 - now) if battle_end else 1e9))
                ts = dict(stats)
                ts.update({"shots": shots, "kills": kills, "remaining": remain,
                           "total": float(args.seconds), "phase": "match",
                           "bots": len(dummy_ids)})
                stats.update(ts)
                if on_stats:
                    try:
                        on_stats(dict(ts))
                    except Exception:
                        pass
            time.sleep(0.01)

        # akun utama terbaru dari koneksi battle (kalau server mengirim update acct)
        if main_b.acct:
            _merge_acct_stats(stats, main_b.acct, main_login)
            if store.find(main_login) is not None:
                store.save_profile(main_login, main_b.acct)
        match_secs = int(max(0.0, time.time() - t0))
        # tutup sesi battle dulu supaya server siap memproses hasil match
        for tb in list(battles.values()):
            try:
                tb.leavegame()
            except Exception:
                pass
        time.sleep(0.25)
        for tb in list(battles.values()):
            try:
                tb.close()
            except Exception:
                pass
        battles.clear()
        # lapor hasil match ke lobby — paket ini yang menambah EXP/gold akun
        fields = _extract_result(end_msg, main_id, main_team,
                                 {"kills": kills, "deaths": main_deaths,
                                  "heads": head_hits})
        try:
            rc = _connect_login(main_cred, args.platform, plog, stop_event)
        except Exception as exc:
            rc = None
            emit("BOT", "gagal lapor hasil match ke lobby: %s" % exc)
        if rc is not None:
            try:
                _report_result(rc, args.mode or (room or {}).get("mode") or "dm",
                               fields, bots=0, secs=match_secs, emit=emit,
                               stats=stats, store=store, login=main_login,
                               treino=False)
            finally:
                try:
                    rc.close()
                except Exception:
                    pass
        emit("BOT", "GB selesai: %d hit, %d kill (dummy mati %d kali), exp +%s"
             % (shots, kills, deaths, stats.get("exp_gain", 0)))
        emit("BOT", "akun utama sekarang: gold=%s exp=%s (+%s)"
             % (stats.get("gold"), stats.get("exp"), stats.get("exp_gain", 0)))
        report(True, phase="selesai", shots=shots, kills=kills,
               remaining=0.0, message="selesai")
        return 0
    finally:
        for tb in battles.values():
            try:
                tb.leavegame()
            except Exception:
                pass
        time.sleep(0.2)
        for tb in battles.values():
            try:
                tb.close()
            except Exception:
                pass
        for c in hosts.values():
            try:
                c.close()
            except Exception:
                pass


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
    ap.add_argument("--gb", action="store_true",
                    help="mode GB: akun utama (--user) nembak akun dummy (kejar EXP)")
    ap.add_argument("--gb-dummies", dest="gb_dummies", default="",
                    help="daftar dummy manual untuk GB: id1:pass1,id2:pass2")
    ap.add_argument("--gb-max", dest="gb_max", type=int, default=0,
                    help="batas jumlah dummy GB (0 = semua dummy terdaftar)")
    ap.add_argument("--gb-enemies", dest="gb_enemies", type=int, default=1,
                    help="jumlah dummy yang jadi musuh (tim lawan, minimal 1)")
    ap.add_argument("--gb-teammates", dest="gb_teammates", type=int, default=0,
                    help="jumlah dummy yang jadi teman satu tim dengan akun utama (isi 4v4, dll)")
    args = ap.parse_args(argv)
    try:
        if args.gb:
            return run_gb(args)
        return run_bot(args)
    except KeyboardInterrupt:
        log("BOT", "dihentikan")
        return 0


if __name__ == "__main__":
    sys.exit(main())
