"""Review app. Start it with: python app.py"""
import secrets
import webbrowser
from html import escape as esc
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import apply
import pipeline
from config import BASE, get_token
from crm import Crm
from store import Store

PORT = 8000
FORM_KEY = secrets.token_hex(16)   # stops other web pages from pressing our buttons
LABELS = {"name": "Name", "parent_id": "Parent", "status": "Status", "note": "Note", "care": "Care type",
          "phone": "Phone", "street": "Street", "city": "City", "state": "State", "zip": "Zip",
          "chow": "CHOW current account", "dup": "Duplicate of"}
TABS = [("pending", "To review"), ("applied", "Applied"), ("rejected", "Rejected"), ("matches", "Already correct")]
CSS = """
body{font:16px/1.5 system-ui,sans-serif;margin:0;background:#f5f6f4;color:#1d2522}
main{max-width:860px;margin:auto;padding:24px 20px 60px}h1{font-size:24px;margin:0}h2{font-size:18px;margin:4px 0 10px}
.top{display:flex;justify-content:space-between;align-items:center;gap:16px}.muted{color:#5a6661;font-size:14px}
nav{display:flex;gap:20px;border-bottom:1px solid #cdd4d0;margin:18px 0}nav a{padding:8px 0;color:#5a6661;text-decoration:none}
nav a.on{color:#1d2522;font-weight:600;border-bottom:3px solid #1f6b52}
.card{background:#fff;border:1px solid #d9dfdb;border-radius:8px;padding:18px 20px;margin-bottom:16px}
table{border-collapse:collapse;width:100%;margin:10px 0;font-size:15px}td,th{text-align:left;padding:6px 10px 6px 0;border-bottom:1px solid #e6eae7;vertical-align:top;overflow-wrap:anywhere}
th{font-weight:600;color:#5a6661;font-size:13px}ul{margin:8px 0 14px;padding-left:20px;font-size:15px}
button{font:inherit;padding:8px 18px;border-radius:6px;border:1px solid #9aa6a0;background:#fff;cursor:pointer}
button.go{background:#1f6b52;border-color:#1f6b52;color:#fff}form{display:inline-block;margin-right:8px}
.Low{color:#a03a1c;font-weight:600}.Medium{color:#7a5a00;font-weight:600}.err{background:#fdeeea;border:1px solid #e3b5a8;padding:10px 14px;border-radius:6px;margin:10px 0}
.warn{background:#fff8e2;border:1px solid #e5d59b;padding:10px 14px;border-radius:6px}
"""


def button(action, label, key="", style=""):
    return (f"<form method=post action=/{action}><input type=hidden name=form_key value={FORM_KEY}>"
            f"<input type=hidden name=key value='{esc(key)}'><button class='{style}'>{label}</button></form>")


def link(account_id, text):
    return f"<a target=_blank href='{BASE}/crm/{esc(crm.token)}/accounts/{esc(account_id)}'>{esc(text)}</a>"


def card(p):
    def show(v):
        return esc(p["names"].get(v, str(v))) if v else "<span class=muted>blank</span>"
    rows = ""
    if p["create"]:
        rows += "".join(f"<tr><td>{LABELS[k]}<td><span class=muted>new account</span><td>{show(v)}"
                        for k, v in p["create"].items())
    for k, v in p["changes"].items():
        after = "the new account's id" if p["link_old"] else show(v)
        rows += f"<tr><td>{LABELS[k]}{' (old account)' if p['link_old'] else ''}<td>{show(p['before'].get(k))}<td>{after}"
    links = [link(p["account_id"], "Open account in CRM")] if p["account_id"] else []
    if p["target"]:
        links.append(link(p["target"], "Open the record to keep"))
    if p["new_id"]:
        links.append(link(p["new_id"], "Open new account"))
    buttons = {"pending": button("approve", "Approve", p["key"], "go") + button("reject", "Reject", p["key"]),
               "failed": button("approve", "Try again", p["key"], "go") + button("reject", "Reject", p["key"]),
               "rejected": button("reopen", "Move back to review", p["key"])}.get(p["status"], "")
    error = f"<div class=err>Not finished: {esc(p['message'])}</div>" if p["status"] == "failed" else ""
    done = f"<p class=muted>{p['status'].title()} {p['decided_at']}</p>" if p["status"] in ("applied", "rejected") else ""
    return (f"<div class=card><div class=muted>{esc(p['kind'].capitalize())} &nbsp; Confidence: "
            f"<span class={p['confidence']}>{p['confidence']}</span></div><h2>{esc(p['title'])}</h2>"
            f"<table><tr><th>Field<th>Now<th>After approval{rows}</table><b>Evidence</b><ul>"
            + "".join(f"<li>{esc(e)}" for e in p["evidence"]) + f"</ul>{error}{buttons}{' &nbsp; '.join(links)}{done}</div>")


def page(tab, error=""):
    last = store.last_run()
    groups = {"pending": store.list("failed", "pending"), "applied": store.list("applied"), "rejected": store.list("rejected")}
    counts = {k: len(v) for k, v in groups.items()} | {"matches": len(last["matches"]) if last else 0}
    nav = "".join(f"<a class='{'on' if t == tab else ''}' href='/?tab={t}'>{n} ({counts[t]})</a>" for t, n in TABS)
    if tab == "matches":
        body = "<div class=card><table><tr><th>Website<th>CRM account" + "".join(
            f"<tr><td>{esc(m['location'])}<td>{link(m['account_id'], m['account'])}" for m in (last or {}).get("matches", [])) + "</table></div>"
    else:
        body = "".join(card(p) for p in groups[tab]) or "<p class=muted>Nothing here.</p>"
    info = (f"Last check {last['at']}: {last['locations']} website communities, {last['accounts']} CRM accounts."
            if last else "No check has run yet.")
    warn = "<div class=warn>" + "<br>".join(map(esc, last["warnings"])) + "</div>" if last and last["warnings"] else ""
    err = f"<div class=err>{esc(error)}</div>" if error else ""
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<title>Bellhaven CRM review</title><style>{CSS}</style><main><div class=top><div><h1>Bellhaven CRM review</h1>"
            f"<div class=muted>{info}</div></div>{button('run', 'Run check now')}</div>{err}<nav>{nav}</nav>{warn}<br>{body}</main>")


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, html="", location=None):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Referrer-Policy", "no-referrer")
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(html.encode())

    def do_GET(self):
        url = urlparse(self.path)
        if url.path != "/":
            return self.reply(404, "Not found")
        tab = parse_qs(url.query).get("tab", ["pending"])[0]
        self.reply(200, page(tab if tab in dict(TABS) else "pending"))

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
        if form.get("form_key", [""])[0] != FORM_KEY:
            return self.reply(403, "This page is out of date. Go back and refresh it.")
        key, tab = form.get("key", [""])[0], "pending"
        try:
            if self.path == "/run":
                pipeline.run(store, crm)
            elif self.path == "/approve":
                apply.approve(store, crm, key)
            elif self.path == "/reject":
                apply.reject(store, key)
            elif self.path == "/reopen":
                apply.reopen(store, key)
        except Exception as e:   # show the problem on the page instead of a blank screen
            return self.reply(200, page("pending", f"{type(e).__name__}: {e}"))
        self.reply(303, location=f"/?tab={tab}")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    store, crm = Store(), Crm(get_token())
    if not store.last_run():
        pipeline.run(store, crm)
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    print(f"\nReview app is running at http://127.0.0.1:{PORT}\nKeep this window open. Press Ctrl+C to stop.")
    webbrowser.open(f"http://127.0.0.1:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
