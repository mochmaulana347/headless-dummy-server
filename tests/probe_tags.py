"""Probe singkat: apakah ktake (ambil kado) diterima server di GB kconf."""
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile import accounts as accmod  # noqa: E402
from pbmobile import bot as botmod  # noqa: E402


def log(tag, text):
    print("[%s] %s" % (tag, str(text)[:300]), flush=True)


def main():
    mu = os.environ.get("PB_TEST_USER")
    mp = os.environ.get("PB_TEST_PASS")
    du = os.environ.get("PB_GB_DUMMY_USER")
    dp = os.environ.get("PB_GB_DUMMY_PASS")
    if not (mu and mp and du and dp):
        print("env belum lengkap")
        return 1
    store = accmod.AccountStore()
    acc = store.find(du)
    if not acc or not acc.get("device") or not acc.get("fp"):
        acc = store.upsert(du, dp, role=accmod.ROLE_DUMMY, registered=True,
                           device=str(uuid.uuid4()), fp="abcdef12.80")
    dummy = {"user": du, "password": dp, "device": acc.get("device"),
             "fp": acc.get("fp")}
    state = {"tags": 0, "dummy_tags": 0, "dummy_hit": 0, "kills": 0, "exp": 0,
             "loaded": 0, "go": 0, "loadp": 0, "ktag": 0, "sids": []}

    def capture(tag, text):
        log(tag, text)
        s = str(text)
        if "kado diambil" in s:
            state["tags"] += 1
            if du in s or "dmy" in s:
                pass
        if "ikut menembak" in s:
            state["dummy_hit"] += 1
        if "room GB" in s or "masuk room" in s:
            print("ROOM:", s, flush=True)
        if '"t":"loaded"' in s:
            state["loaded"] += 1
        if "GO!" in s:
            state["go"] += 1
        if "loadp" in s or "memuat aset" in s:
            state["loadp"] += 1
        if "kado jatuh" in s or "ktag" in s:
            state["ktag"] += 1
        if "sid " in s or "srly" in s or "battle:" in s:
            state["sids"].append(s)
        if '"t":"wpick"' in s or '"t": "wpick"' in s:
            state["ktag"] += 1
            print("WPICK:", s[:300], flush=True)

    def on_stats(st):
        state["kills"] = max(state["kills"], int(st.get("kills") or 0))
        state["exp"] = max(state["exp"], int(st.get("exp_gain") or 0))

    args = botmod.make_args(
        user=mu, password=mp, gb=True, title="Probe Tag",
        map="Construction", mode="kconf", kills=30, time_min=10,
        seconds=25, delay=0.1, training_seconds=200, wait_players=12,
        gb_pw="",
    )
    t0 = time.time()
    code = botmod.run_gb(args, dummies=[dummy], logger=capture, on_stats=on_stats)
    print("SELESAI code=%s durasi=%.0fs kills=%d tags=%d dummy_hit=%d exp_gain=%d "
          "loaded=%d go=%d loadp=%d ktag=%d" % (
              code, time.time() - t0, state["kills"], state["tags"],
              state["dummy_hit"], state["exp"], state["loaded"], state["go"],
              state["loadp"], state["ktag"]))
    for s in state["sids"][:10]:
        print("SID:", s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
