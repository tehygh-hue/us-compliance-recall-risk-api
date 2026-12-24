# US Compliance & Recall Risk API

**Track 3 — 해외 마이크로 B2B·개발자용 유료 API (RapidAPI / API.market / Zyla) 2호 실물.**

미국 공식 무인증 소스 5종(openFDA food/drug/device, CPSC SaferProducts, NHTSA)을 하나로 묶어
브랜드/제품명·UPC·모델번호 기준 **리스크 점수(0~100)**, **Class I/II/III 심각도 등급(최근 90일·1년)**,
**판매자·이커머스·구매담당자용 조치 권고**, **AI 에이전트(MCP) 즉시 호출용 컴팩트 JSON**을 반환한다.

> Informational screening only — not legal advice. Independent tool, not affiliated with the FDA, CPSC or NHTSA.

## 라이브 서비스 · 배포 상태 (2026-12-25)

| 항목 | 값 |
| --- | --- |
| Base URL | https://us-compliance-recall-risk-api.onrender.com |
| 헬스 체크 | https://us-compliance-recall-risk-api.onrender.com/health — HTTP 200 `{"status":"ok", ...}` (2026-12-25 실측) |
| 문서 / OpenAPI | https://us-compliance-recall-risk-api.onrender.com/docs · https://us-compliance-recall-risk-api.onrender.com/openapi.json (저장소 `docs/openapi.json`이 정본 · 2026-12-25 갱신, 다음 Render 배포 후 라이브 `/openapi.json`에 반영) |
| API.market | https://api.market/store/workflowrefugee/us-compliance-recall-risk — **In Review** (2026-12-24 재제출 · 승인 전에는 404) |
| MCP 엔드포인트 | https://prod.api.market/api/mcp/workflowrefugee/us-compliance-recall-risk (API.market 승인 후 활성) |
| 카탈로그(허브) | https://tehygh-hue.github.io/b2b-api-mcp-hub/#us-compliance-recall-risk |

### 빠른 실행 (라이브)

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/risk-check" \
  -H "Content-Type: application/json" \
  -d '{"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product", "lookback_days": 365}'
```

위 Render URL로 직접 호출하면 인증 헤더 없이 동작한다(2026-12-25 실측). API.market 게이트웨이 경유 시에는 API.market 대시보드가 알려준 인증 헤더를 붙인다.

### 요금제 (API.market, 2026-12-24 기준)

| 플랜 | 가격 | 호출 한도 | 초과 처리 | 대상 |
| --- | --- | --- | --- | --- |
| **Free trial** | $0 | 50 calls / 7일 | HARD — 초과 호출 없음 | 평가용, 엔드포인트 5개 전부 |
| **Pro** | $19 / mo | 1,000 calls / mo | HARD | Sellers / small catalogs (1 batch call screens 50 SKUs) |
| **Ultra** | $49 / mo | 5,000 calls / mo | HARD | Agencies / compliance teams / monitoring |

RapidAPI 리스팅 초안(`RAPIDAPI_LISTING.md`)의 사다리는 별도다: Free 20/mo · Pro $19/mo 1,000 · Ultra $49/mo 5,000 (아직 미제출).

## 엔드포인트

| Method | Path | operationId (MCP 툴명) | 설명 |
| --- | --- | --- | --- |
| GET | `/health` | `health_check` | 헬스 체크 |
| GET | `/`, `/openapi.json`, `/docs` | `service_index` / — | 서비스 인덱스 / OpenAPI 3.1 스키마 / Swagger UI |
| POST | `/v1/risk-check` | `compliance_risk_check` | 제품 1건 리스크 점수(0~100) + 밴드 + 조치 권고 + 등급 집계 + 영향 지역 + 매칭 리콜 |
| POST | `/v1/recalls/search` | `search_recall_records` | 키워드·브랜드·UPC·모델·등급·심각도·기간 조건 리콜 검색 |
| POST | `/v1/batch-screen` | `batch_screen_products` | SKU 1~50건 일괄 스크리닝 + 요약 |

### `POST /v1/risk-check` 입력

```json
{
  "brand": "Vuly Play",
  "product": "Vuly Play Max 2.1 Swing Sets",
  "upc": "763000643430",
  "model": "MMT-1809",
  "model_year": 2024,
  "category": ["consumer_product"],
  "lookback_days": 365,
  "include_recalls": true,
  "max_recalls": 10
}
```

- `brand` / `product` / `upc` / `model` 중 **최소 1개 필수**.
- `category`: `food`, `drug`, `device`, `consumer_product`, `vehicle` (문자열 또는 배열). 생략 시 5개 소스 전부.
- `sources`: `openfda_food`, `openfda_drug`, `openfda_device`, `cpsc`, `nhtsa` 직접 지정 가능.
- `model_year` + `brand` + `product` 가 모두 있으면 NHTSA `recallsByVehicle` 사용(빠름).
- `lookback_days`: 기본 365, 1~730.

### `POST /v1/risk-check` 응답 핵심 필드

| 필드 | 내용 |
| --- | --- |
| `risk_score` / `risk_band` | 0~100 점수 · `none` / `low`(1~12) / `medium`(13~39) / `high`(40~69) / `critical`(70~100) |
| `action_required` | `code`(`STOP_SALE_AND_QUARANTINE` → `HOLD_AND_VERIFY` → `REVIEW_AND_MONITOR` → `MONITOR` → `NO_ACTION`), `priority`, `summary`, `steps[]` |
| `recall_classes` | `last_90_days` / `last_365_days` 별 `Class I`·`Class II`·`Class III`·`unclassified` 개수, `worst_class`, `weights` |
| `affected_regions` / `region_scope` | 정규화된 유통 지역(United States, Canada, International …)과 범위(national/regional/international/unknown) |
| `worst_recall` / `matched_recalls[]` | 리콜번호, 등급, 심각도, 날짜, 브랜드, 제품, 위해, 공식 URL, `matched_on`, `match_confidence`, `risk_points` |
| `risk_breakdown` | 공식, top/추가 점수, 항목별 구성요소(기본점수×최신성×매칭신뢰도), `scoring_model` 상수 |
| `evidence` | `sources_checked`, `sources_failed`(부분 실패 시 `partial: true`), `records_scanned`, `nhtsa_scan` |

## 리스크 스코어링 로직 (v1.0, 결정적·감사 가능)

```
recall_points = base_points × recency_multiplier × match_confidence

base_points        Class I 60 · Class II 38 · Class III 10          (openFDA 공식 분류)
                   CPSC/NHTSA 비공식 → severity 추정: high 45 · medium 28 · low 12
recency_multiplier ≤ 90일: 1.0 · 91~365일: 0.55 · 그 외: 0.25
match_confidence   UPC 1.0 · 모델 0.9 · 브랜드 0.85 · 제품 0.8(전체 토큰) / 0.6(부분)
                   식별자 2개 이상 매칭 시 +0.05 (최대 1.0)

risk_score = min(100, round(top_recall_points + 0.35 × sum(other_recall_points)))
```

- **매칭**: 대소문자 무시 구문/토큰 매칭(브랜드·제목·제품설명·code_info/UDI·UPC 숫자·모델번호). UPC 12/13자리 선행 0 차이 보정.
- **공식 vs 추정**: openFDA는 공식 Class I/II/III. CPSC·NHTSA는 공식 등급이 없어 위해 문구/리콜 내용 기반 휴리스틱 심각도를 쓰고 `severity_basis`에 근거를 명시한다.
- **최신성**: 위 점수 공식의 `recency_multiplier`. 90일·1년 등급 개수는 `recall_classes`에 별도 집계.

## 로컬 실행

```bash
cd monetization_2500/rapidapi-02-compliance-risk
pip install -r requirements-dev.txt
python3 -m pytest -q                 # 37건 (모의 32 + 라이브 5)
python3 -m pytest -q -m "not live"   # 오프라인 (openFDA/CPSC/NHTSA 목킹)
uvicorn app.main:app --reload --port 8000
# http://127.0.0.1:8000/docs
curl -s -X POST http://127.0.0.1:8000/v1/risk-check \
  -H 'Content-Type: application/json' \
  -d '{"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product"}'
```

## 배포 (무료)

### Render

저장소 루트에 `render.yaml` 포함 (service name `us-compliance-recall-risk-api`).
Render → New → Blueprint → 이 저장소 선택 (또는 서비스 폴더를 root로 지정):

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health: `/health`
- 무료 플랜: 15분 유휴 후 슬립, 첫 요청 ~30–60초 콜드스타트.

### Docker

```bash
docker build -t us-compliance-recall-risk-api .
docker run -p 8000:8000 -e PORT=8000 us-compliance-recall-risk-api
```

### 환경변수

| 변수 | 설명 |
| --- | --- |
| `RAPIDAPI_PROXY_SECRET` | (선택) 설정하면 POST 엔드포인트에 `X-RapidAPI-Proxy-Secret` 헤더 필수. RapidAPI Secret Headers와 동일 값. 미설정 시 검사 비활성. `/health`·`/`는 항상 공개. |
| `CACHE_TTL_SECONDS` | (선택) 업스트림 응답 인프로세스 캐시 TTL(초), 기본 300. 0이면 비활성. |

## 마켓플레이스 등록

- **RapidAPI** (제출 전 초안): `RAPIDAPI_LISTING.md` + `docs/openapi.json` 업로드 (Free 20/mo · Pro $19/mo 1,000 · Ultra $49/mo 5,000)
- **API.market** (**In Review**, 2026-12-24 재제출): `API_MARKET_LISTING.md` + `docs/openapi.json` (operationId 고정 → MCP 툴 자동 생성, 20% 수수료·당일 정산)
- **Zyla**: 같은 `docs/openapi.json` 사용

## 소스·한계 (정직 고지)

- 공식 무인증 소스 5종: openFDA food/drug/device enforcement, CPSC SaferProducts Recall, NHTSA recalls / recallsByVehicle.
- openFDA는 소스당 최대 100건(최신순)만 조회. CPSC는 페이징이 없어 과도한 결과는 최신 1,500건으로 제한.
- NHTSA는 키워드 검색 API가 없어 `model_year` 차량 조회 외에는 최신순 스캔(기본 3페이지=300건, 약 6초 예산). `evidence.nhtsa_scan.truncated`로 커버리지 여부를 표시.
- 상태 저장 없음(무상태). 업스트림 응답 인프로세스 TTL 캐시만 사용.
- **법률 자문 아님** — 공식 공지는 각 리콜 레코드의 `url`로 반드시 재확인.

## 구조

```
app/main.py        FastAPI 앱, 요청 모델, 엔드포인트, 선택적 프록시 시크릿 가드
app/schemas.py     Pydantic v2 요청 모델 (예시·검증 포함)
app/sources.py     5개 공식 소스 fetch + 정규화 + TTL 캐시
app/scoring.py     매칭, 리스크 스코어링, 조치 권고, 검색·배치 오케스트레이션
tests/test_api.py  pytest 37건 (모의 32 + 라이브 5)
tests/fixtures/    라이브 API에서 캡처한 원본 응답 샘플
docs/openapi.json  정적 OpenAPI 3.1 스키마 (3곳 마켓 공용)
docs/SAMPLE_OUTPUT.md  실제 라이브 요청/응답 JSON + pytest 결과
scripts/build_docs.py  docs 재생성 스크립트
render.yaml / Dockerfile / requirements.txt / pytest.ini
```
