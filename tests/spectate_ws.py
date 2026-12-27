"""Tangkap frame WebSocket saat menonton live match Kill Confirmed (Playwright).

Tujuan: lihat event kill/ktag/ktake/wpick asli dari pemain asli.
"""
import json
import sys

SKIP_SUB = ('"t":"pg"', '"t":"po"', '"t":"pings"', '"t":"pv"')
INTEREST = ("kill", "ktag", "ktake", "kgone", "wpick", "wdrop", "end", "go",
            "loadp", "score", "error", "acct", "result", "card", "challenge")


def main():
    from playwright.sync_api import sync_playwright

    logs = []
    stats = {}

    def on_ws(ws):
        print("WS_OPEN", ws.url, flush=True)

        def rec(kind, payload):
            if not isinstance(payload, str):
                return
            if any(k in payload for k in SKIP_SUB):
                return
            try:
                msg = json.loads(payload)
            except Exception:
                return
            t = msg.get("t")
            if t == "sts":
                items = msg.get("l") or []
                for it in items:
                    if isinstance(it, dict) and it.get("t") in ("kill", "ktag", "ktake", "wpick", "wdrop"):
                        s = json.dumps(it)
                        logs.append((kind, it.get("t"), s[:400]))
                        stats[it.get("t")] = stats.get(it.get("t"), 0) + 1
                return
            if t in INTEREST or "ktag" in payload or "ktake" in payload:
                if t in ("acct", "result"):
                    return
                logs.append((kind, t, payload[:450]))
                stats[t] = stats.get(t, 0) + 1

        ws.on("framesent", lambda p: rec("SEND", p))
        ws.on("framereceived", lambda p: rec("RECV", p))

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
        page = ctx.new_page()
        page.on("websocket", on_ws)
        page.on("pageerror", lambda e: print("PAGEERROR:", str(e)[:200], flush=True))
        page.goto("https://pbmobile.ch/", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        rooms = page.evaluate("""() => [...document.querySelectorAll('.li')]
            .map(e => (e.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 100))
            .filter(Boolean)""")
        print("ROOMS:", json.dumps(rooms[:10]), flush=True)
        clicked = page.evaluate("""() => {
            const els = [...document.querySelectorAll('[data-a="watch"]')];
            let pick = null, label = '';
            for (const e of els) {
                const box = e.closest('.li') || e.parentElement || e;
                const txt = (box.textContent || '').replace(/\\s+/g, ' ').trim();
                if (/Kill Confirmed/i.test(txt)) { pick = e; label = txt.slice(0, 100); break; }
            }
            if (!pick && els.length) {
                pick = els[0];
                const box = pick.closest('.li') || pick.parentElement || pick;
                label = (box.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 100);
            }
            if (pick) { pick.click(); return label || 'ok'; }
            return '';
        }""")
        print("CLICKED:", clicked, flush=True)
        for _ in range(12):
            page.wait_for_timeout(3000)
            if "/jogo" in page.url:
                break
        print("URL:", page.url, flush=True)
        page.wait_for_timeout(45000)
        try:
            browser.close()
        except Exception:
            pass
    print("STATS:", json.dumps(stats), flush=True)
    for kind, t, s in logs[:220]:
        print("%-5s %-8s %s" % (kind, t, s), flush=True)
    print("TOTAL LOGS:", len(logs), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
