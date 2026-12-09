#!/usr/bin/env python3
import html
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LINKS = [
    {
        "title": "모니터링",
        "links": [
            {
                "name": "API 상태 페이지",
                "url": "https://api-status-checker.onrender.com",
                "desc": "게이트웨이·Xingchi 상태 점검",
            },
            {
                "name": "상태 JSON",
                "url": "https://api-status-checker.onrender.com/api/status",
                "desc": "점검 결과 원본 데이터",
            },
            {
                "name": "Moon 게이트웨이 대시보드",
                "url": "https://dashboard.render.com/web/srv-dcc72k6i0phs738kos00",
                "desc": "gpt-sol-gateway 서비스 관리",
            },
            {
                "name": "Render 대시보드",
                "url": "https://dashboard.render.com",
                "desc": "전체 서비스 목록",
            },
        ],
    },
    {
        "title": "코드",
        "links": [
            {
                "name": "api-status-checker 저장소",
                "url": "https://github.com/jeonghoemoon/api-status-checker",
                "desc": "상태 점검 도구 소스",
            },
            {
                "name": "local-codereview-ai 저장소",
                "url": "https://github.com/jeonghoemoon/local-codereview-ai",
                "desc": "오프라인 코드 리뷰 CLI",
            },
            {
                "name": "GitHub 홈",
                "url": "https://github.com",
                "desc": "저장소 목록",
            },
        ],
    },
    {
        "title": "서비스",
        "links": [
            {
                "name": "Xingchi",
                "url": "https://xingchiapi.com",
                "desc": "업스트림 API 콘솔",
            },
            {
                "name": "게이트웨이 API 베이스",
                "url": "https://gpt-sol-gateway.onrender.com",
                "desc": "Codex 연결용 베이스 URL (브라우저용 아님)",
            },
        ],
    },
]


def render_page():
    sections = []
    for group in LINKS:
        cards = []
        for link in group["links"]:
            name, url, desc = (
                html.escape(link[key], quote=True)
                for key in ("name", "url", "desc")
            )
            cards.append(
                f'<a class="card" href="{url}">'
                f"<strong>{name}</strong><small>{desc}</small></a>"
            )
        title = html.escape(group["title"], quote=True)
        sections.append(
            f"<section><h2>{title}</h2>"
            f'<div class="grid">{"".join(cards)}</div></section>'
        )
    return ("""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>내 링크 허브</title>
<style>
* { box-sizing: border-box; }
body { margin: 0; background: #0b0f14; color: #e6edf3;
       font-family: system-ui, sans-serif; line-height: 1.6; }
main { max-width: 1080px; margin: auto; padding: 40px 20px; }
header { padding-bottom: 24px; border-bottom: 1px solid #30363d; }
h1 { margin: 0 0 8px; font-size: clamp(1.8rem, 5vw, 2.5rem); }
.clock { margin: 0; color: #9198a1; font-variant-numeric: tabular-nums; }
.clock span { display: inline-block; margin-right: 20px; }
section { margin-top: 32px; }
h2 { margin: 0 0 14px; font-size: 1.15rem; }
.grid { display: grid; gap: 14px;
        grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); }
.card { display: flex; flex-direction: column; gap: 8px; padding: 20px;
        background: #161b22; border: 1px solid #30363d; border-radius: 10px;
        color: #e6edf3; text-decoration: none; overflow-wrap: anywhere; }
.card strong { color: #58a6ff; }
.card small { color: #9198a1; font-size: .85rem; }
.card:hover { border-color: #58a6ff; background: #1c2330; }
.card:focus-visible { outline: 2px solid #58a6ff; outline-offset: 3px; }
footer { margin-top: 40px; padding-top: 20px;
         border-top: 1px solid #30363d; color: #9198a1; font-size: .8rem; }
</style>
</head>
<body>
<main>
<header>
<h1>내 링크 허브</h1>
<p class="clock"><span id="seoul">한국시간 —</span>
<span id="kolkata">인도시간 —</span></p>
</header>
""" + "\n".join(sections) + """
<footer>링크 추가·수정은 hub.py의 LINKS만 고치면 됩니다.</footer>
</main>
<script>
const clocks = [
  ["seoul", "한국시간", "Asia/Seoul"],
  ["kolkata", "인도시간", "Asia/Kolkata"]
].map(([id, label, timeZone]) => ({
  element: document.getElementById(id), label,
  format: new Intl.DateTimeFormat("ko-KR", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"
  })
}));
function updateClocks() {
  const now = new Date();
  clocks.forEach(clock => {
    clock.element.textContent = `${clock.label} ${clock.format.format(now)}`;
  });
}
updateClocks();
setInterval(updateClocks, 1000);
</script>
</body>
</html>
""").encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        healthy = self.path.split("?", 1)[0] == "/healthz"
        body = b"ok" if healthy else render_page()
        content_type = "text/plain" if healthy else "text/html"
        self.send_response(200)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    with ThreadingHTTPServer(("0.0.0.0", port), Handler) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
