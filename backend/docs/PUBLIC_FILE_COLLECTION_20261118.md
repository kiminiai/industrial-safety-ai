# 공개 원문 수집·시도 기록 — 2026-11-18

WBS66의 공개 파일 경로 검증이다. 실제 API 인증과 구분해, 국가물류통합정보센터
공식 URL의 물류창고 안전관리 매뉴얼 PDF를 기존 백엔드 수집기로 받는다.
재현 계획은 `public-collection/nlic-warehouse-raw.plan.json`에 있다.

```powershell
python -m app.public_acquisition --plan docs/public-collection/nlic-warehouse-raw.plan.json --archive-dir <private-raw-folder>
```

원문은 SHA256 파일명으로 보관한다. 같은 자료를 다시 받아도 원본/매니페스트는
중복 보관하지 않고 수집시각·페이지/해시 연결을 별도 영수증으로 남긴다.
예제 계획의 원본 해시가 달라지면 수집이 실패하므로 새 원문을 검토해야 한다.

영수증의 `http_attempt_count`는 이 실행에서 시작한 로컬 HTTP 시도 수이며
재시도·접속 실패도 포함한다. 원격 수신·성공·과금 횟수를 입증하지 않는다.
DNS 단계에서 차단되면 0이다. `api_called`는 기존 JSON API 모드 구분을 유지해
일반 파일 GET에서는 false다. 키·요청 파라미터·원문을 시도 기록에 추가하지 않는다.

예제 자료의 활용 적합성·재사용 권리 검토는 pending이고 DB/검색/생성에는
연결하지 않는다. 오래된 문서의 통계·법령 최신성은 별도 확인이 필요하다.
이 검증은 API 키 확보/실제 API 수집·공공자료 주 서비스 통합·전문가 검수를
완료한 것으로 계산하지 않는다. 원문 PDF·실행 영수증·DB·계정은 Git 제외다.
