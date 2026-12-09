#!/usr/bin/env python3
"""API status checker (stdlib only).

- http endpoints: repeat requests, report success rate + latency stats.
- responses-stream endpoints: validate Responses API SSE lifecycle order.

Tokens are read ONLY from environment variables named in the config.
"""
import argparse, json, os, statistics, sys, time, urllib.request, urllib.error


def make_request(url, method="GET", body=None, token=None, stream=False, extra_headers=None):
    headers = {"Accept": "text/event-stream" if stream else "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    if extra_headers:
        headers.update(extra_headers)
    return urllib.request.Request(url, data=data, method=method, headers=headers)


def check_http(ep, repeat):
    token = os.environ.get(ep["token_env"]) if ep.get("token_env") else None
    times, codes, ok = [], {}, 0
    for _ in range(repeat):
        t = time.time()
        try:
            req = make_request(ep["url"], ep.get("method", "GET"), ep.get("body"), token, extra_headers=ep.get("headers"))
            with urllib.request.urlopen(req, timeout=30) as r:
                r.read()
                codes[r.status] = codes.get(r.status, 0) + 1
                if r.status < 400:
                    ok += 1
        except urllib.error.HTTPError as e:
            codes[e.code] = codes.get(e.code, 0) + 1
        except Exception as e:
            codes[type(e).__name__] = codes.get(type(e).__name__, 0) + 1
        times.append(time.time() - t)
    return {
        "name": ep["name"], "type": "http", "tries": repeat, "ok": ok,
        "success_rate": ok / repeat if repeat else 0,
        "codes": codes,
        "latency": {
            "avg": statistics.mean(times), "min": min(times), "max": max(times),
            "median": statistics.median(times),
        },
    }


def check_stream(ep):
    token = os.environ.get(ep["token_env"]) if ep.get("token_env") else None
    body = {"model": ep.get("model"), "input": "Say exactly: pong",
            "max_output_tokens": 32, "stream": True}
    req = make_request(ep["url"], "POST", body, token, stream=True, extra_headers=ep.get("headers"))
    events, text_len, ttfb = [], 0, None
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            for raw in r:
                if ttfb is None:
                    ttfb = time.time() - t
                line = raw.decode("utf-8", "replace").strip()
                if line.startswith("event:"):
                    events.append(line[6:].strip())
                elif line.startswith("data:"):
                    d = line[5:].strip()
                    if d and d != "[DONE]":
                        try:
                            obj = json.loads(d)
                        except Exception:
                            continue
                        if obj.get("type") == "response.output_text.delta":
                            text_len += len(obj.get("delta", ""))
    except Exception as e:
        return {"name": ep["name"], "type": "responses-stream",
                "error": f"{type(e).__name__}: {e}", "rules": {}, "pass": False}
    total = time.time() - t

    def idx(name):
        return events.index(name) if name in events else None

    first_delta = idx("response.output_text.delta")
    item_added = idx("response.output_item.added")
    part_added = idx("response.content_part.added")
    completed = events[-1] == "response.completed" if events else False
    rules = {
        "output_item.added before first delta":
            item_added is not None and (first_delta is None or item_added < first_delta),
        "content_part.added before first delta":
            part_added is not None and (first_delta is None or part_added < first_delta),
        "ends with response.completed": completed,
    }
    missing = [n for n in ("response.output_item.added", "response.content_part.added")
               if n not in events]
    if not completed:
        missing.append("response.completed (as final event)")
    return {
        "name": ep["name"], "type": "responses-stream", "pass": all(rules.values()),
        "rules": rules, "missing_events": missing,
        "delta_count": events.count("response.output_text.delta"),
        "assembled_text_len": text_len, "ttfb": ttfb, "total": total,
    }


def main():
    ap = argparse.ArgumentParser(description="API status checker")
    ap.add_argument("--config", default="endpoints.json")
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--json-out")
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as f:
        endpoints = json.load(f)

    results = []
    print("=" * 64)
    for ep in endpoints:
        if ep.get("type") == "responses-stream":
            r = check_stream(ep)
            results.append(r)
            print(f"[stream] {r['name']}")
            if "error" in r:
                print(f"  ERROR: {r['error']}")
            else:
                print(f"  TTFB {r['ttfb']:.2f}s | total {r['total']:.2f}s | "
                      f"deltas {r['delta_count']} | text_len {r['assembled_text_len']}")
                for rule, passed in r["rules"].items():
                    print(f"  {'PASS' if passed else 'FAIL'}  {rule}")
                if r["missing_events"]:
                    print(f"  missing: {', '.join(r['missing_events'])}")
                print(f"  => {'PASS' if r['pass'] else 'FAIL'}")
        else:
            r = check_http(ep, args.repeat)
            results.append(r)
            lat = r["latency"]
            print(f"[http]   {r['name']}")
            print(f"  success {r['ok']}/{r['tries']} ({r['success_rate']:.0%}) | codes {r['codes']}")
            print(f"  latency avg {lat['avg']:.2f}s | median {lat['median']:.2f}s | "
                  f"min {lat['min']:.2f}s | max {lat['max']:.2f}s")
        print("-" * 64)

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        print("report written:", args.json_out)


if __name__ == "__main__":
    main()
