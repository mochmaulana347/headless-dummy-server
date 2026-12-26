"""Smoke test GUI Tkinter tanpa display (jalankan dengan xvfb-run).

Memastikan layout bisa dibuat, preset & mode bot bekerja, dan log bisa diisi.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pbmobile.gui import App  # noqa: E402


def main():
    app = App()
    app.update()
    # preset & mode
    app.preset_ai()
    app.update()
    app.ent_bot_user.insert(0, "dmy123")
    app.ent_bot_pass.insert(0, "rahasia")
    jobs = app._bot_jobs()
    assert jobs and len(jobs) == 1, jobs
    assert jobs[0]["create"] is True and jobs[0]["ai"] == 4, jobs[0]
    assert jobs[0]["user"] == "dmy123" and jobs[0]["password"] == "rahasia", jobs[0]
    app.preset_training()
    app.update()
    jobs = app._bot_jobs()
    assert jobs[0]["training_only"] is True, jobs[0]
    assert jobs[0]["training_seconds"] >= 200, jobs[0]
    app.preset_public()
    app.update()
    jobs = app._bot_jobs()
    assert jobs[0]["create"] is False and jobs[0]["room"] == "auto", jobs[0]
    # log + warna
    app._append_log("->", '{"t":"hello"}')
    app._append_log("<-", '{"t":"welcome"}')
    app._append_log("KILL", "kill! total=3")
    app._append_log("HIT", "hit b10 dmg 27")
    app._append_log("ERR", "contoh error")
    app._apply_stats({"phase": "match", "account": "dmy123", "shots": 5, "kills": 1,
                      "bots": 4, "remaining": 40.0, "total": 60.0, "message": "match"})
    app.update()
    assert app.prog["value"] > 0, app.prog["value"]
    assert "Hit: 5" in app.lbl_hits.cget("text")
    app._tick()
    app.destroy()
    print("GUI SMOKE OK")


if __name__ == "__main__":
    main()
