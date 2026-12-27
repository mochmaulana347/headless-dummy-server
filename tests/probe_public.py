"""Probe: masuk room publik dan amati event kill/ktag/ktake pemain asli."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.protocol import (  # noqa: E402
    BattleClient, PMClient, make_device, make_fp,
)


def main():
    user = os.environ.get("PB_TEST_USER")
    pw = os.environ.get("PB_TEST_PASS")
    if not (user and pw):
        print("env kurang")
        return 1
    c = PMClient(device=make_device(), fp=make_fp(), platform="pc", silent=True)
    c.connect_lobby()
    c.login(user, pw)
    rooms = c.request_rooms()
    cand = []
    for r in rooms:
        if not isinstance(r, dict):
            continue
        if r.get("pw") or r.get("closed"):
            continue
        cand.append((r.get("state") != "Esperando", r.get("players") or 0,
                     r.get("mode"), r.get("id"), r.get("state"), r.get("map"),
                     r.get("title")))
    cand.sort()
    print("ROOMS:", len(cand), flush=True)
    for x in cand[:8]:
        print("  ", x, flush=True)
    target = None
    for x in cand:
        if x[4] == "Esperando" and x[1] < 15:
            target = x
            break
    if target is None:
        print("tidak ada room menunggu")
        c.close()
        return 0
    rid = target[3]
    print("JOIN:", rid, target[5], target[2], flush=True)
    c.join_room(rid)
    c.set_ready(True)
    try:
        u, k, rr = c.wait_start(timeout=50)
    except Exception as exc:
        print("tidak mulai:", exc, flush=True)
        c.close()
        return 0
    print("START u=%s k=%s" % (u, k), flush=True)
    sid, tok, edge, dev, fp = c.sid, c.tok, c.edge, c.device, c.fp
    c.close()
    tb = BattleClient(u, k, sid, tok, user, device=dev, fp=fp, platform="pc",
                      silent=True, edge=edge)
    tb.connect()
    me = str(tb.sid)
    print("ME:", me, "players:", len(((tb.game or {}).get("game") or {}).get("ents") or []),
          flush=True)
    tb.send_loaded()
    counts = {}
    t0 = time.time()
    while time.time() - t0 < 45:
        for ev in tb.poll():
            t = ev.get("t")
            counts[t] = counts.get(t, 0) + 1
            if t in ("kill", "ktag", "ktake", "kgone", "go", "loadp", "end", "error", "wdrop", "wpick"):
                s = json.dumps(ev)
                if t == "kill":
                    print("KILL:", s[:300], flush=True)
                elif t in ("ktag", "ktake", "kgone"):
                    print("%s: %s" % (t.upper(), s[:300]), flush=True)
                elif t in ("go", "loadp", "error"):
                    print("%s: %s" % (t.upper(), s[:200]), flush=True)
        time.sleep(0.05)
    print("COUNTS:", json.dumps(counts), flush=True)
    try:
        tb.leavegame()
        tb.close()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
