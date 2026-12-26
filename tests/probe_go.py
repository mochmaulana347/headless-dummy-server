"""Probe cepat: apakah server mengirim `go` setelah `loaded` (room AI)."""
import json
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
    log("PROBE", "login ok needNick=%s" % (c.acct or {}).get("needNick"))
    log("PROBE", "tr_st=%s" % c.training_status())
    room = c.create_room(title="Probe GO", map_name="Construction", mode="dm",
                         kills=20, time_min=1, ai=1, enemies=2)
    log("PROBE", "room=%s kills=%s time=%s ai=%s" % (
        room.get("id"), room.get("kills"), room.get("time"), room.get("ai")))
    c.start_match()
    u, k, r = c.wait_start(timeout=30)
    log("PROBE", "start u=%s k=%s room=%s" % (u, k, r))
    sid, tok, edge = c.sid, c.tok, c.edge
    dev, fp = c.device, c.fp
    c.close()
    tb = BattleClient(u, k, sid, tok, user, device=dev, fp=fp, platform="pc",
                      silent=True, edge=edge)
    tb.connect()
    g = (tb.game or {}).get("game") or {}
    log("PROBE", "game keys=%s waiting=%s waitOf=%s ends=%s now=%s ents=%d" % (
        sorted(g.keys()), g.get("waiting"), g.get("waitOf"), g.get("ends"),
        (tb.game or {}).get("now"), len(g.get("ents") or [])))
    tb.send_loaded()
    ent = None
    for e in g.get("ents") or []:
        if e.get("bot") or str(e.get("id")) != str(tb.sid):
            if str(e.get("id")) != str(tb.sid):
                ent = e
                break
    log("PROBE", "target=%s (ents: %s)" % (
        ent and ent.get("id"),
        [(str(e.get("id"))[:6], e.get("bot"), e.get("team")) for e in g.get("ents") or []]))
    if ent:
        for i in range(4):
            tb.hit(ent["id"], dmg=30.0, weapon=103004)
            time.sleep(0.05)
        log("PROBE", "4 hit terkirim ke target")
    log("PROBE", "tunggu 8s...")
    seen = []
    t0 = time.time()
    while time.time() - t0 < 8:
        for ev in tb.poll():
            t = ev.get("t")
            if t in ("pg", "pv"):
                continue
            seen.append(t)
            if t in ("go", "loadp", "error", "end", "game", "start", "kill", "hp"):
                log("PROBE", "event %s: %s" % (t, json.dumps(ev)[:320]))
        time.sleep(0.05)
    log("PROBE", "event types: %s" % ",".join(sorted(set(seen))))
    try:
        tb.leavegame()
        tb.close()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
