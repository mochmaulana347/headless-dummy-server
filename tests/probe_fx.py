"""Probe cepat: apakah fx shot membuat kill/ktag dihitung server (25s)."""
import json
import os
import re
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
    state = {"kill": 0, "kn_pos": 0, "ktag": 0, "ktake": 0, "kicks": 0,
             "last_kill": ""}

    def capture(tag, text):
        log(tag, text)
        s = str(text)
        if "kn" in s and "kill" in s:
            m = re.search(r'"kn":\s*(\d+)', s)
            if m:
                state["kill"] += 1
                state["last_kill"] = s[:300]
                if int(m.group(1)) > 0:
                    state["kn_pos"] += 1
                    print("KN_POS:", s[:300], flush=True)
        if "ktag" in s:
            state["ktag"] += 1
            print("KTAG:", s[:300], flush=True)
        if "ktake" in s:
            state["ktake"] += 1
            print("KTAKE:", s[:300], flush=True)
        if "kicked" in s or "cheat" in s:
            state["kicks"] += 1
            print("KICK:", s[:200], flush=True)

    def on_stats(st):
        pass

    args = botmod.make_args(
        user=mu, password=mp, gb=True, title="Probe FX",
        map="Construction", mode="kconf", kills=30, time_min=10,
        seconds=25, delay=0.1, training_seconds=200, wait_players=12,
    )
    t0 = time.time()
    code = botmod.run_gb(args, dummies=[dummy], logger=capture, on_stats=on_stats)
    print("SUMMARY code=%s dur=%.0fs %s last_kill=%s" % (
        code, time.time() - t0, json.dumps(state), state["last_kill"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
