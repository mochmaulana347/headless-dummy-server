"""Smoke test GUI Tkinter tanpa display (jalankan dengan xvfb-run).

Memastikan layout bisa dibuat, preset & mode bot (termasuk GB) bekerja,
dan log + statistik bisa diisi.
"""
import os
import sys
import tempfile

os.environ["PB_ACCOUNTS"] = os.path.join(tempfile.gettempdir(), "pb_accounts_smoke.json")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.gui import App  # noqa: E402


def main():
    try:
        os.remove(os.environ["PB_ACCOUNTS"])
    except Exception:
        pass
    app = App()
    app.update()
    # preset & mode: room AI
    app.preset_ai()
    app.update()
    app.ent_bot_user.insert(0, "dmy123")
    app.ent_bot_pass.insert(0, "rahasia")
    spec = app._bot_jobs()
    assert spec and spec["kind"] == "bot", spec
    job = spec["jobs"][0]
    assert job["create"] is True and job["ai"] == 4, job
    assert job["user"] == "dmy123" and job["password"] == "rahasia", job
    # mode training
    app.preset_training()
    app.update()
    spec = app._bot_jobs()
    job = spec["jobs"][0]
    assert job["training_only"] is True, job
    assert job["training_seconds"] >= 200, job
    # mode publik
    app.preset_public()
    app.update()
    spec = app._bot_jobs()
    job = spec["jobs"][0]
    assert job["create"] is False and job["room"] == "auto", job
    # mode GB: akun utama + dummy terdaftar (default: kconf 50 kill, Construction, 5 mnt)
    app.store.upsert("dmykorban", "pwkorban", role="dummy", registered=True)
    app.refresh_accounts()
    app.preset_gb()
    app.update()
    spec = app._bot_jobs()
    assert spec and spec["kind"] == "gb", spec
    assert spec["main"]["gb"] is True, spec["main"]
    assert spec["main"]["user"] == "dmy123", spec["main"]
    assert [d["user"] for d in spec["dummies"]] == ["dmykorban"], spec["dummies"]
    assert [d["side"] for d in spec["dummies"]] == ["enemy"], spec["dummies"]
    assert spec["main"]["gb_enemies"] == 1 and spec["main"]["gb_teammates"] == 0, spec["main"]
    assert spec["main"]["mode"] == "kconf", spec["main"]
    assert spec["main"]["map"] == "Construction", spec["main"]
    assert spec["main"]["kills"] == 50 and spec["main"]["time_min"] == 5, spec["main"]
    # GB 4v4: 1 utama + 3 teman vs 4 musuh (butuh 4 musuh + 3 teman)
    for extra in ("dmyteman", "dmy3", "dmy4", "dmy5", "dmy6", "dmy7"):
        app.store.upsert(extra, "pw" + extra, role="dummy", registered=True)
    app.refresh_accounts()
    app.preset_gb44()
    app.update()
    assert app.var_gb_enemies.get() == "4" and app.var_gb_teammates.get() == "3"
    spec = app._bot_jobs()
    assert spec and spec["kind"] == "gb", spec
    sides = [d["side"] for d in spec["dummies"]]
    assert sides == ["enemy"] * 4 + ["team"] * 3, sides
    assert spec["main"]["gb_enemies"] == 4 and spec["main"]["gb_teammates"] == 3, spec["main"]
    # ganti mode room -> default kills/menit/map ikut menyesuaikan
    app.var_room_mode.set("bomb — Bomb")
    app._on_room_mode_change()
    app.update()
    assert app.var_kills.get() == "5" and app.var_minutes.get() == "3", (
        app.var_kills.get(), app.var_minutes.get())
    assert app.var_map.get() == "Downtown", app.var_map.get()
    # log + warna + stats
    app._append_log("->", '{"t":"hello"}')
    app._append_log("<-", '{"t":"welcome"}')
    app._append_log("KILL", "kill dmykorban (total 3)")
    app._append_log("HIT", "hit dmykorban dmg 27")
    app._append_log("ERR", "contoh error")
    app._apply_stats({"phase": "match", "account": "dmy123", "shots": 5, "kills": 1,
                      "bots": 1, "remaining": 40.0, "total": 60.0, "message": "GB jalan"})
    app.update()
    assert app.prog["value"] > 0, app.prog["value"]
    assert "Hit: 5" in app.lbl_hits.cget("text")
    app._tick()
    app.destroy()
    print("GUI SMOKE OK")


if __name__ == "__main__":
    main()
