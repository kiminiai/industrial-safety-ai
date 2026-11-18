# 공단 안전보건자료 링크 연동

## 확인 범위

- 공식 출처: https://www.data.go.kr/data/15139398/openapi.do
- 사용자 활용신청 후 공식 상세 operation 응답 HTTP 200 / resultCode 00.
- 한국어 자료 전체 7,910건, 8페이지, 실제 HTTP 요청 8회. 원본·매니페스트·수집 영수증은 비공개 운영 디렉터리에 보관한다. 인증키와 원본은 Git에 저장하지 않는다.
- SHA-256 재검증과 전체/페이지별 건수 검증을 거쳐 7,910건을 읽었다. 동일 원본 레코드 중복 0, 고유 URL 7,910, 빈 발행일 0, 자료명·URL 부적합으로 제외된 건수 0. 이는 원문 링크의 현재 접속 가능성이나 자료의 현장 적합성을 뜻하지 않는다.

## 응답 계약

기존 `POST /api/v1/search/risk-candidates`의 `external_references.public_media_links`에 추가한다. 기존 기업 Top-5·diagnostics 및 조건별 원문 주석은 그대로 유지한다.

- 자료명에 입력 문자열의 2글자 이상 토큰이 포함된 후보를 최대 5개 반환한다. 동점은 공개 레코드 해시로 정렬한다.
- `matching_method=literal_title_tokens`; 관련성 모델·사고 위험 순위가 아니다. 부정문과 현장조건을 이해하지 못하므로 추천된 안전대책으로 사용하면 안 된다.
- `reference_id`, `title`, `url`, `published_date_raw`, 공식 API 소개 URL, 원본 SHA를 제공한다.
- `approved=false`, `automatic_adoption_allowed=false`, `quality_validated=false`, `generation_ready=false`를 유지한다.
- 미설정은 `not_configured`, 손상/불완전 영수증은 `snapshot_unavailable`, 자료명 일치 없음은 `no_title_match`로 구분한다. 기업 검색은 계속 동작한다.
- `snapshot_id`는 응답 전체를 나타내므로 새 참고자료 필드를 포함해 달라진다. 기업 검색 fingerprint와 후보 ID는 유지된다.

## 운영 설정 및 재수집

`runtime-paths.json`의 `public_media_receipt_path`에 완료된 수집 영수증의 절대 경로를 설정한다. 시작 스크립트가 `PUBLIC_MEDIA_RECEIPT_PATH`로 전달한다. 새 수집은 새 영수증을 만들고 설정을 교체한 뒤 관리되는 API를 재시작한다. 실행 중에는 검증한 불변 스냅샷을 사용하며 API를 재호출하지 않는다.

수집 계획: `docs/public-collection/kosha-media-links.plan.json`. 키는 로컬 비공개 환경으로만 전달한다. 연결된 PDF·영상의 일괄 다운로드/본문 적재/생성 근거 채택은 별도 권리·현장 적합성 검토 대상이다. MySQL·BM25·Chroma 적재 완료로 계산하지 않는다.

## 검증

관련 단위·기존 검색 회귀 55개 통과, 1개 기존 생략. 운영 반영 전후 동일 입력 2건의 기업 Top-5·diagnostics·search_identity 해시를 비교한다. 운영 HTTPS에서 공개 링크 응답과 전체 건수를 확인한다. 업무 문서 생성이나 프론트/분석 코드 변경은 없다.
