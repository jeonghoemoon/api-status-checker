#!/usr/bin/env python3
"""Thin web wrapper for api_check.py (stdlib only).

Serves a status page on $PORT. Endpoints come from the ENDPOINTS_JSON
environment variable (same schema as endpoints.json); falls back to a
single public HTTP check. Results are cached for 120 seconds.
"""
import html, json, os, threading, time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import api_check

DEFAULT_ENDPOINTS = [{"name": "xingchi home", "url": "https://xingchiapi.com/", "type": "http"}]
_cache = {"ts": 0, "results": None}
_lock = threading.Lock()


def load_endpoints():
    raw = os.environ.get("ENDPOINTS_JSON")
    if raw:
        try:
            return json.loads(raw)
        except Exception:
            pass
    return DEFAULT_ENDPOINTS


def run_checks():
    with _lock:
        if _cache["results"] and time.time() - _cache["ts"] < 120:
            return _cache["results"]
        results = []
        for ep in load_endpoints():
            try:
                if ep.get("type") == "responses-stream":
                    results.append(api_check.check_stream(ep))
                else:
                    results.append(api_check.check_http(ep, 3))
            except Exception as e:
                results.append({"name": ep.get("name", "?"), "type": ep.get("type", "http"),
                                "error": f"{type(e).__name__}: {e}", "pass": False})
        _cache.update(ts=time.time(), results=results)
        return results


def render_page():
    rows = []
    for r in run_checks():
        name = html.escape(str(r.get("name")))
        if r.get("type") == "responses-stream":
            if "error" in r:
                rows.append(f"<tr><td>{name}</td><td>stream</td><td class='fail'>ERROR</td>"
                            f"<td>{html.escape(str(r['error']))}</td></tr>")
            else:
                status = "PASS" if r["pass"] else "FAIL"
                cls = "pass" if r["pass"] else "fail"
                detail = (f"TTFB {r['ttfb']:.2f}s, total {r['total']:.2f}s, deltas {r['delta_count']}, "
                          f"text_len {r['assembled_text_len']}")
                if r["missing_events"]:
                    detail += " | missing: " + ", ".join(r["missing_events"])
                rows.append(f"<tr><td>{name}</td><td>stream</td><td class='{cls}'>{status}</td>"
                            f"<td>{html.escape(detail)}</td></tr>")
        else:
            lat = r["latency"]
            status = "OK" if r["success_rate"] >= 0.6 else "DOWN"
            cls = "pass" if status == "OK" else "fail"
            detail = (f"success {r['ok']}/{r['tries']}, codes {r['codes']}, "
                      f"avg {lat['avg']:.2f}s, median {lat['median']:.2f}s, max {lat['max']:.2f}s")
            rows.append(f"<tr><td>{name}</td><td>http</td><td class='{cls}'>{status}</td>"
                        f"<td>{html.escape(detail)}</td></tr>")
    now_utc = datetime.now(timezone.utc)
    kst = now_utc.astimezone(timezone(timedelta(hours=9)))
    ist = now_utc.astimezone(timezone(timedelta(hours=5, minutes=30)))
    now = (f"한국시간 {kst.strftime('%Y-%m-%d %H:%M:%S')} (KST) · "
           f"인도시간 {ist.strftime('%Y-%m-%d %H:%M:%S')} (IST)")
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>API Status</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font-family:system-ui,sans-serif;margin:2rem;background:#0b0f14;color:#e6edf3}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #30363d;padding:.5rem .75rem;text-align:left}}
.pass{{color:#3fb950;font-weight:700}}.fail{{color:#f85149;font-weight:700}}small{{color:#8b949e}}</style></head>
<body><h1>API Status</h1><small>checked at {now} (cached 120s)</small>
<table><tr><th>endpoint</th><th>type</th><th>status</th><th>detail</th></tr>{''.join(rows)}</table>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz":
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
        else:
            body = render_page().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
