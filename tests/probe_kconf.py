"""Probe cepat Kill Confirmed: ambil dog tag (ktake) setelah kill."""
# dipakai untuk cek format ktake ke server pbmobile.ch
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import (  # noqa: E402
    BattleClient, PMClient, make_device, make_fp,
)


def log(tag, text):
    print("[%s] %s" % (tag, str(text)[:400]), flush=True)


def main():
    user = os.environ.get("PB_TEST_USER")
    pw = os.environ.get("PB_TEST_PASS")
    if not user or not pw:
        print("PB_TEST_USER / PB_TEST_PASS belum diisi")
        return 1
    c = PMClient(device=make_device(), fp=make_fp(), platform="pc", silent=True)
    c.connect_lobby()
    c.login(user, pw)
    room = c.create_room(title="Probe Kconf", map_name="Construction", mode="kconf",
                         kills=30, time_min=3, ai=1, enemies=1)
    log("PROBE", "room=%s mode=%s kills=%s time=%s" % (
        room.get("id"), room.get("mode"), room.get("kills"), room.get("time")))
    c.start_match()
    u, k, r = c.wait_start(timeout=30)
    sid, tok, edge, dev, fp = c.sid, c.tok, c.edge, c.device, c.fp
    c.close()
    tb = BattleClient(u, k, sid, tok, user, device=dev, fp=fp, platform="pc",
                      silent=True, edge=edge)
    tb.connect()
    me = str(tb.sid)
    g = (tb.game or {}).get("game") or {}
    log("PROBE", "me=%s ents=%s" % (me, [(str(e.get("id")), e.get("bot"), e.get("team"),
                                          e.get("p")) for e in g.get("ents") or []]))
    tb.send_loaded()
    time.sleep(0.5)
    tb.send_state()
    target = None
    for e in g.get("ents") or []:
        if str(e.get("id")) != me:
            target = e
            break
    if not target:
        log("PROBE", "tidak ada target")
        return 1
    tid = str(target.get("id"))
    tp = target.get("p") or [0, 0, 0]
    log("PROBE", "target=%s pos=%s" % (tid, tp))
    # pindah dekat target lalu tembak sampai mati
    tb.send_state(x=tp[0], y=tp[1], z=tp[2])
    time.sleep(0.3)
    wd = None
    for i in range(8):
        tb.hit(tid, dmg=30.0, weapon=103004)
        time.sleep(0.1)
    t0 = time.time()
    while time.time() - t0 < 2.0 and not wd:
        for ev in tb.poll():
            t = ev.get("t")
            if t in ("kill", "ktake", "ktag", "kgone", "end", "error"):
                log("PROBE", "ev %s: %s" % (t, ev))
            if t == "kill":
                wd = ev.get("wd")
                log("PROBE", "kill score=%s wd=%s" % (ev.get("score"), wd))
        time.sleep(0.05)
    if wd:
        pos = wd.get("p") or [0, 0, 0]
        tb.send_state(x=pos[0], y=pos[1], z=pos[2])
        time.sleep(0.2)
        tb._send({"t": "ktake", "id": wd.get("id"), "by": me})
        log("PROBE", "ktake dikirim id=%s by=%s (pos %s)" % (wd.get("id"), me, pos))
        t0 = time.time()
        while time.time() - t0 < 3:
            for ev in tb.poll():
                t = ev.get("t")
                if t in ("ktake", "kgone", "kill", "end", "error", "score", "round"):
                    log("PROBE", "after %s: %s" % (t, ev))
            time.sleep(0.05)
    try:
        tb.leavegame()
        tb.close()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
