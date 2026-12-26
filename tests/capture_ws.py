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


def main():
    from playwright.sync_api import sync_playwright

    logs = []

    def record(kind, url, payload):
        s = short(payload)
        if isinstance(payload, str) and any(k in s for k in SKIP):
            return
        logs.append((kind, url.split("/")[-1], s))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            "--no-sandbox", "--disable-blink-features=AutomationControlled",
            "--use-gl=swiftshader", "--enable-unsafe-swiftshader",
            "--autoplay-policy=no-user-gesture-required",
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
        page.on("console", lambda m: None)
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
        print("TRN ada:", page.evaluate("() => typeof window.TRN"), flush=True)

        # mulai partida latihan lewat tombol situs sendiri
        page.evaluate("() => { if (window.TRN && window.TRN.go) window.TRN.go(); }")
        for i in range(9):
            page.wait_for_timeout(5000)
            print("t+%ds url=%s ready=%s" % ((i + 1) * 5, page.url,
                                             page.evaluate("() => !!window.GAME_READY")), flush=True)

        try:
            browser.close()
        except Exception:
            pass

    out = "\n".join("%-8s %-12s %s" % (k, u, s) for k, u, s in logs)
    with open("ws_capture.txt", "w", encoding="utf-8") as f:
        f.write(out)
    print("=== FRAMES ===")
    print(out[:12000])
    print("=== END FRAMES (%d) ===" % len(logs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
