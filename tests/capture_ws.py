"""Tangkap frame WebSocket asli dari browser (Playwright) saat login + latihan.

Dipakai untuk memastikan urutan pesan server/client pbmobile.ch.
Butuh: pip install playwright && playwright install chromium
"""
import json
import os
import sys

USER = os.environ.get("PB_TEST_USER")
PW = os.environ.get("PB_TEST_PASS")

SKIP = ('{"t":"pg"', '{"t":"po"', '"t":"pings"', '"t":"pv"')


def short(payload):
    if isinstance(payload, str):
        return payload[:400]
    try:
        return "[bin %d] %s" % (len(payload), payload[:24].hex())
    except Exception:
        return "[data]"


BIN = {"send": 0, "recv": 0}
RECV_BIN = []


def main():
    from playwright.sync_api import sync_playwright

    logs = []

    def record(kind, url, payload):
        if isinstance(payload, str):
            s = payload[:400]
            if any(k in s for k in SKIP):
                return
            logs.append((kind, url.split("/")[-1], s))
        else:
            key = "send" if kind == "SEND" else "recv"
            BIN[key] += 1
            if key == "recv" and len(RECV_BIN) < 25:
                desc = "[bin %d] %s" % (len(payload), payload[:24].hex())
                RECV_BIN.append(desc)
                logs.append((kind, url.split("/")[-1], desc))
            elif key == "send" and BIN["send"] <= 8:
                logs.append((kind, url.split("/")[-1],
                             "[bin %d] %s" % (len(payload), payload[:24].hex())))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            "--no-sandbox", "--disable-blink-features=AutomationControlled",
            "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist", "--autoplay-policy=no-user-gesture-required",
        ])
        ctx = browser.new_context(
            locale="pt-BR", viewport={"width": 1280, "height": 800},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"),
        )

        def on_ws(ws):
            logs.append(("WS_OPEN", ws.url, ""))
            ws.on("framesent", lambda payload: record("SEND", ws.url, payload))
            ws.on("framereceived", lambda payload: record("RECV", ws.url, payload))
            ws.on("close", lambda: logs.append(("WS_CLOSE", ws.url, "")))

        page = ctx.new_page()
        page.on("websocket", on_ws)
        page.on("pageerror", lambda e: print("PAGEERROR:", str(e)[:200], flush=True))
        page.goto("https://pbmobile.ch/", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)
        print("loaded:", page.url, flush=True)

        print("login sebagai", USER, flush=True)
        page.evaluate("() => { if (typeof loginModal === 'function') loginModal(false); }")
        page.fill("#lgId", USER)
        page.fill("#lgPw", PW)
        page.click("#lgGo")
        page.wait_for_timeout(6000)
        print("setelah login:", page.url, flush=True)

        # mulai partida latihan lewat tombol situs sendiri
        page.evaluate("() => { if (window.TRN && window.TRN.go) window.TRN.go(); }")
        for i in range(40):
            page.wait_for_timeout(5000)
            info = page.evaluate("""() => ({
                url: location.pathname,
                ready: !!window.GAME_READY,
                startMsg: (document.getElementById('startMsg')||{}).textContent || '',
                ld: (document.getElementById('ldScr')||{}).textContent ? 'ld' : '',
            })""")
            print("t+%ds %s" % ((i + 1) * 5, json.dumps(info)), flush=True)
            if info.get("ready"):
                for k in range(12):
                    page.wait_for_timeout(5000)
                    print("  +%ds recv_bin=%d send_bin=%d" % (
                        (k + 1) * 5, BIN["recv"], BIN["send"]), flush=True)
                break

        try:
            browser.close()
        except Exception:
            pass

    out = "\n".join("%-8s %-12s %s" % (k, u, s) for k, u, s in logs)
    with open("ws_capture.txt", "w", encoding="utf-8") as f:
        f.write(out)
    print("=== FRAMES ===")
    print(out[:20000])
    print("=== END FRAMES (%d, bin send=%d recv=%d) ===" % (len(logs), BIN["send"], BIN["recv"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
