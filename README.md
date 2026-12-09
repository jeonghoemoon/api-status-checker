# API 상태 점검 도구 (api_check.py)

지정한 API 엔드포인트의 상태를 점검하는 파이썬 CLI 도구입니다. 설치가 필요 없고 파이썬 3 표준 라이브러리만 사용합니다.

## 무엇을 점검하나

- **http 타입**: 엔드포인트를 N회 반복 호출해 성공률, 상태 코드 분포, 응답 시간(평균·중앙값·최소·최대)을 측정합니다.
- **responses-stream 타입**: Responses API 스트리밍 응답(SSE)의 이벤트 순서를 규격대로 검증합니다.
  - `response.output_item.added`가 첫 `response.output_text.delta`보다 먼저 왔는가
  - `response.content_part.added`가 첫 delta보다 먼저 왔는가
  - 스트림이 `response.completed`로 끝나는가
  - 추가로 첫 바이트 시간(TTFB), 전체 시간, delta 개수, 조립된 답변 길이를 보고합니다.

## 준비

파이썬 3만 있으면 됩니다. `pip install`은 필요 없습니다.

점검할 엔드포인트를 JSON 파일에 적습니다. `endpoints.example.json`을 복사해 `endpoints.json`으로 만들고 URL을 바꾸세요.

토큰이 필요한 엔드포인트는 `"token_env": "환경변수이름"`으로 지정합니다. 토큰 값 자체는 파일에 적지 않고, 실행 시 환경변수에서만 읽습니다.

특정 클라이언트 헤더가 필요한 API는 `"headers": {"User-Agent": "...", ...}` 객체로 엔드포인트마다 추가 헤더를 지정할 수 있습니다.

## 실행 예시

```bash
# 기본 점검 (5회 반복)
python3 api_check.py --config endpoints.json

# 반복 횟수 지정 + JSON 리포트 저장
GATEWAY_TOKEN=sk-... python3 api_check.py --config endpoints.json --repeat 10 --json-out report.json
```

## 결과 읽는 법

- `[http]` 항목: 성공률과 지연 시간 분포로 서비스 가용성을 판단합니다.
- `[stream]` 항목: 규칙별 PASS/FAIL이 표시됩니다. FAIL이면 `missing:` 줄에 누락된 이벤트가 나옵니다. 대표적으로 output_item.added 없이 delta만 보내는 게이트웨이는 Codex 같은 엄격한 클라이언트에서 최종 답변이 비게 됩니다.
자동 배포 연결 확인 (2026-12-09)
