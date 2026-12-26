"""Tes live mode GB: akun utama nembak akun dummy di 1 room terkunci.

Env:
  PB_TEST_USER / PB_TEST_PASS   akun utama (eksekutor, sudah lepas latihan)
  PB_GB_DUMMY_USER / PB_GB_DUMMY_PASS  akun dummy korban (kalau kosong,
      didaftarkan otomatis lewat captcha Playwright).
"""
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile import accounts as accmod  # noqa: E402
from pbmobile import bot as botmod  # noqa: E402
from pbmobile import captcha  # noqa: E402
from pbmobile.protocol import PMClient  # noqa: E402


def log(tag, text):
    print("[%s] %s" % (tag, str(text)[:300]), flush=True)


def _new_device():
    return str(uuid.uuid4())


def _new_fp():
    return "".join("%x" % (b % 16) for b in os.urandom(8)) + ".80"


def register_dummy(store):
    """Daftar akun dummy baru pakai token Turnstile dari browser headless."""
    acc = store.generate_dummy()
    device, fp = _new_device(), _new_fp()
    log("GB", "minta token Turnstile via Playwright...")
    with captcha.TurnstileSession() as sess:
        token = sess.token(timeout=90)
    log("GB", "token OK (len %d); daftar %s" % (len(token), acc["id"]))
    c = PMClient(device=device, fp=fp, platform="pc", log=log)
    c.connect_lobby()
    try:
        c.register(acc["id"], acc["password"], acc["email"], ts=token)
    finally:
        acct = c.acct
        c.close()
    store.upsert(acc["id"], acc["password"], email=acc["email"], role=accmod.ROLE_DUMMY,
                 device=device, fp=fp, registered=True, note="")
    log("GB", "dummy baru terdaftar: %s" % acc["id"])
    return {"user": acc["id"], "password": acc["password"], "device": device, "fp": fp}


def dummy_from_env(store):
    du = os.environ.get("PB_GB_DUMMY_USER")
    dp = os.environ.get("PB_GB_DUMMY_PASS")
    if not (du and dp):
        return None
    acc = store.find(du)
    if not acc or not acc.get("device") or not acc.get("fp"):
        acc = store.upsert(du, dp, role=accmod.ROLE_DUMMY, registered=True,
                           device=_new_device(), fp=_new_fp())
    return {"user": du, "password": dp, "device": acc.get("device"), "fp": acc.get("fp")}


def probe_acct(user, pw):
    from pbmobile.protocol import make_device, make_fp
    c = PMClient(device=make_device(), fp=make_fp(), platform="pc", silent=True)
    c.connect_lobby()
    try:
        c.login(user, pw)
        return c.acct or {}
    finally:
        c.close()


def main():
    main_user = os.environ.get("PB_TEST_USER")
    main_pass = os.environ.get("PB_TEST_PASS")
    if not main_user or not main_pass:
        print("PB_TEST_USER / PB_TEST_PASS belum diisi")
        return 1
    store = accmod.AccountStore()
    dummy = dummy_from_env(store)
    if dummy is None:
        try:
            dummy = register_dummy(store)
        except Exception as exc:
            print("REGISTER DUMMY GAGAL:", exc)
            return 2
    log("GB", "utama=%s dummy=%s (device %s)" % (main_user, dummy["user"], dummy.get("device")))
    try:
        before = probe_acct(main_user, main_pass)
        print("SEBELUM: stats=%s gold=%s" % (before.get("stats"), before.get("gold")), flush=True)
    except Exception as exc:
        before = {}
        print("probe sebelum gagal:", exc, flush=True)

    state = {"kills": 0, "shots": 0, "exp": 0, "exp_gain": 0, "result": ""}

    def capture(tag, text):
        log(tag, text)
        s = str(text)
        if "hasil match" in s or "exp +" in s:
            state["result"] = s
        if "end score" in s or s == "GO!" or "dummy " in s or "utama kena" in s or "battle " in s:
            print("DIAG:", s, flush=True)
            state["result"] = s

    def on_stats(st):
        state["kills"] = max(state["kills"], int(st.get("kills") or 0))
        state["shots"] = max(state["shots"], int(st.get("shots") or 0))
        state["exp"] = max(state["exp"], int(st.get("exp") or 0))
        state["exp_gain"] = max(state["exp_gain"], int(st.get("exp_gain") or 0))

    args = botmod.make_args(
        user=main_user, password=main_pass, gb=True,
        title="Tes GB", map="Construction", mode="kconf",
        kills=30, time_min=3, seconds=240, delay=0.1,
        training_seconds=200, wait_players=12,
    )
    t0 = time.time()
    code = botmod.run_gb(args, dummies=[dummy], logger=capture, on_stats=on_stats)
    dur = time.time() - t0
    print("run_gb kode=%s, durasi=%.0fs, max kills=%d, max shots=%d, exp=%d, exp_gain=%d"
          % (code, dur, state["kills"], state["shots"], state["exp"], state["exp_gain"]))
    print("baris hasil:", state["result"])
    try:
        after = probe_acct(main_user, main_pass)
        print("SESUDAH: stats=%s gold=%s" % (after.get("stats"), after.get("gold")), flush=True)
        e0 = int(((before.get("stats") or {}).get("exp") or 0))
        e1 = int(((after.get("stats") or {}).get("exp") or 0))
        print("EXP server: %d -> %d (selisih %+d)" % (e0, e1, e1 - e0), flush=True)
    except Exception as exc:
        e0 = e1 = 0
        print("probe sesudah gagal:", exc, flush=True)
    ok = code == 0 and state["kills"] >= 2 and (e1 > e0 or state["exp_gain"] > 0)
    print("GB LIVE:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
