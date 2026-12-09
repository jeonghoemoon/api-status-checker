#!/usr/bin/env python3
"""Stdlib web wrapper for api_check.py with cached results and in-memory history."""
import html
import json
import math
import os
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import api_check

DEFAULT_ENDPOINTS = [
    {"name": "xingchi home", "url": "https://xingchiapi.com/", "type": "http"}
]
CACHE_SECONDS = 120
KST = timezone(timedelta(hours=9))
IST = timezone(timedelta(hours=5, minutes=30))
_cache = {"ts": 0, "results": None}
_history = deque(maxlen=60)
_lock = threading.Lock()


def load_endpoints():
    raw = os.environ.get("ENDPOINTS_JSON")
    if raw:
        try:
            endpoints = json.loads(raw)
            if isinstance(endpoints, list) and all(
                isinstance(ep, dict) for ep in endpoints
            ):
                return endpoints
        except (ValueError, TypeError):
            pass
    return DEFAULT_ENDPOINTS


def endpoint_passes(result):
    if "error" in result:
        return False
    if "pass" in result:
        return bool(result["pass"])
    return result.get("success_rate", 0) >= 0.6


def latency_value(result):
    value = (
        result.get("total")
        if result.get("type") == "responses-stream"
        else result.get("latency", {}).get("avg")
    )
    try:
        value = float(value)
        return value if math.isfinite(value) and value >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def get_snapshot():
    """Return a consistent cached round and history; record only fresh checks."""
    with _lock:
        if (
            _cache["results"] is None
            or time.monotonic() - _cache["ts"] >= CACHE_SECONDS
        ):
            results, outcomes, keys = [], {}, []
            for index, ep in enumerate(load_endpoints()):
                key = (
                    index,
                    str(ep.get("name", "?")),
                    str(ep.get("url", "")),
                    str(ep.get("type", "http")),
                )
                try:
                    if ep.get("type") == "responses-stream":
                        result = api_check.check_stream(ep)
                    else:
                        result = api_check.check_http(ep, 3)
                    result = dict(result)
                    result.setdefault("name", ep.get("name", "?"))
                    result.setdefault("type", ep.get("type", "http"))
                except Exception as exc:
                    result = {
                        "name": ep.get("name", "?"),
                        "type": ep.get("type", "http"),
                        "error": f"{type(exc).__name__}: {exc}",
                        "pass": False,
                    }
                results.append(result)
                keys.append(key)
                outcomes[key] = {
                    "pass": endpoint_passes(result),
                    "latency": latency_value(result),
                }

            checked = datetime.now(timezone.utc)
            checked_at = {
                "kst": checked.astimezone(KST).isoformat(),
                "ist": checked.astimezone(IST).isoformat(),
            }
            _history.append({"checked_at": checked_at, "outcomes": outcomes})
            _cache.update(
                ts=time.monotonic(),
                results=results,
                keys=keys,
                checked_at=checked_at,
                overall="ok" if all(endpoint_passes(r) for r in results) else "fail",
            )
        return _cache.copy(), list(_history)


def run_checks():
    return get_snapshot()[0]["results"]


def sparkline(values):
    """Leave gaps for rounds without a usable latency measurement."""
    valid = [value for value in values if value is not None]
    if not valid:
        return "<small>no latency data</small>"
    low, high = min(valid), max(valid)
    span = high - low
    segments, points = [], []
    for index, value in enumerate(values):
        if value is None:
            if points:
                segments.append(points)
                points = []
            continue
        x = 3 + 114 * index / max(len(values) - 1, 1)
        y = 15 if span == 0 else 27 - 24 * (value - low) / span
        points.append((x, y))
    if points:
        segments.append(points)

    shapes = []
    for segment in segments:
        if len(segment) == 1:
            x, y = segment[0]
            shapes.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2"/>')
        else:
            coords = " ".join(f"{x:.1f},{y:.1f}" for x, y in segment)
            shapes.append(f'<polyline points="{coords}" fill="none"/>')
    label = f"Recent latency in seconds: minimum {low:.2f}, maximum {high:.2f}"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="30" '
        f'viewBox="0 0 120 30" role="img" aria-label="{label}">'
        f"<title>{label}</title>"
        '<g stroke="#58a6ff" fill="#58a6ff" stroke-width="2" '
        f'stroke-linejoin="round">{"".join(shapes)}</g></svg>'
    )


def render_page():
    snapshot, history = get_snapshot()
    rows = []
    for key, result in zip(snapshot["keys"], snapshot["results"]):
        name = html.escape(str(result.get("name")))
        stream = result.get("type") == "responses-stream"
        kind = "stream" if stream else "http"
        passed = endpoint_passes(result)
        cls = "pass" if passed else "fail"
        if "error" in result:
            status = "ERROR"
            detail = str(result["error"])
        elif stream:
            status = "PASS" if passed else "FAIL"
            detail = (
                f"TTFB {result['ttfb']:.2f}s, total {result['total']:.2f}s, "
                f"deltas {result['delta_count']}, "
                f"text_len {result['assembled_text_len']}"
            )
            if result["missing_events"]:
                detail += " | missing: " + ", ".join(result["missing_events"])
        else:
            status = "OK" if passed else "DOWN"
            lat = result["latency"]
            detail = (
                f"success {result['ok']}/{result['tries']}, codes {result['codes']}, "
                f"avg {lat['avg']:.2f}s, median {lat['median']:.2f}s, "
                f"max {lat['max']:.2f}s"
            )

        samples = [
            round_["outcomes"][key]
            for round_ in history
            if key in round_["outcomes"]
        ]
        rate = 100 * sum(sample["pass"] for sample in samples) / len(samples)
        trend = sparkline([sample["latency"] for sample in samples])
        rows.append(
            f"<tr><td>{name}</td><td>{kind}</td>"
            f"<td class='{cls}'>{status}</td><td>{html.escape(detail)}</td>"
            f"<td>{rate:.1f}% <small>({len(samples)} rounds)</small></td>"
            f"<td>{trend}</td></tr>"
        )

    kst = datetime.fromisoformat(snapshot["checked_at"]["kst"])
    ist = datetime.fromisoformat(snapshot["checked_at"]["ist"])
    now = (
        f"한국시간 {kst.strftime('%Y-%m-%d %H:%M:%S')} (KST) · "
        f"인도시간 {ist.strftime('%Y-%m-%d %H:%M:%S')} (IST)"
    )
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>API Status</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{{font-family:system-ui,sans-serif;margin:2rem;background:#0b0f14;color:#e6edf3}}
.table-wrap{{overflow-x:auto}}
table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #30363d;padding:.5rem .75rem;text-align:left}}
.pass{{color:#3fb950;font-weight:700}}.fail{{color:#f85149;font-weight:700}}
small{{color:#8b949e}}svg{{vertical-align:middle}}
</style></head>
<body><h1>API Status</h1><small>checked at {now} (cached 120s)</small>
<p><small>History: last {len(history)} check rounds, up to 60.
Latency: HTTP average / stream total, in seconds.</small></p>
<div class="table-wrap"><table>
<tr><th>endpoint</th><th>type</th><th>status</th><th>detail</th>
<th>success rate</th><th>recent latency</th></tr>{''.join(rows)}
</table></div></body></html>"""


def render_badge(overall):
    label = f"status {overall}"
    color = "#238636" if overall == "ok" else "#da3633"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="24" '
        f'viewBox="0 0 100 24" role="img" aria-label="{label}">'
        f"<title>{label}</title>"
        f'<rect width="100" height="24" rx="4" fill="{color}"/>'
        '<text x="50" y="16" text-anchor="middle" fill="#fff" '
        f'font-family="Verdana,sans-serif" font-size="12">{label}</text></svg>'
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/healthz":
            body = b"ok"
            content_type = "text/plain"
        elif path == "/api/status":
            snapshot, _ = get_snapshot()
            payload = {
                "checked_at": snapshot["checked_at"],
                "overall": snapshot["overall"],
                "results": snapshot["results"],
            }
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            content_type = "application/json; charset=utf-8"
        elif path == "/badge.svg":
            snapshot, _ = get_snapshot()
            body = render_badge(snapshot["overall"]).encode("utf-8")
            content_type = "image/svg+xml"
        else:
            body = render_page().encode("utf-8")
            content_type = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
