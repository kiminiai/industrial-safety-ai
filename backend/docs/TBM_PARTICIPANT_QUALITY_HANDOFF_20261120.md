# 최종 3인 시험 TBM 원안·저장 버전 검토 인계 — 2026-11-20

## 연결 방법

평가표의 result link와 TBM의 저장 컨텍스트는 다른 계약이다. 평가표 원안3개 확보를 TBM 결과 확보로 해석하지 않고, 같은 고정 스냅샷의 **TBM4시도**를 따로 확인했다.

실행 TBM DB의 `tbm_mvp_revisions`에서 저장된 `measurement_context.attempt_id`가 해당4개 ID와 정확히 같은 행만 SELECT했다. `flow_version`·`ui_version`도 대조했다. 제목·작성 시각·비슷한 문장으로 추정하지 않았으며 계정/업무 테이블에 쓰기를 요청하지 않았다. 전체 원문 목록이나 다른 참가자의 자료를 수집하지 않았다.

결과1행과 고정 입력4파일의 SHA-256을 비공개 인덱스로 보관했다. `scripts.export_tbm_quality_evidence`는 이 인덱스를 검증한 후 기존 API의 명시적 버전 GET만 호출한다.

```text
python -m scripts.export_tbm_quality_evidence --snapshot <고정-3인-스냅샷> --links <비공개-정확한-연결-인덱스.json> --participant T02 --participant T03 --participant T04 --origin https://desktop-dvrjegp.tailf0cb1c.ts.net --output <Git와-OneDrive-밖의-새-비공개-폴더>
```

연결 인덱스 계약은 `source_hashes`(원 스냅샷4파일 해시)와 `rows` 배열이다. 각 행은 DB에서 읽은 `id`, `version`, `attempt_id`, `flow_version`, `ui_version`을 그대로 담는다. 예측한 ID를 넣거나 다른 스냅샷에 재사용하지 않는다. 인덱스 검증이 관계의 실제 소유자나 사람의 수행을 증명하는 것은 아니다.

## 실제 읽기 결과

|항목|결과|
|---|---|
|모집단·입력|T02·T03·T04, 11/20 13:35:17 고정 스냅샷|
|TBM 시도|4건|
|정확한 저장 버전 연결|T04의1개, 버전·컨텍스트 일치|
|저장 연결 없는 시도|3건 보존. 이탈·DB 저장 실패로 자동 판정하지 않음|
|보관된 생성 원문·근거|생성 원문1개, 공식 참고2개·교육카드3개|
|당시 버전과 검토 상태|v14-source-coverage, reviewed=false / not_reviewed / meeting_completed=false|
|해당 버전의 현재 PPT 출력|성공,8슬라이드·그림 개체1개|
|수집 요청|GET3회. 생성·업무 저장/수정 요청0회|

PPT는 **현재 출력기로 과거 불변 버전을 출력한 파일**이다. 시험 당일 참가자가 다운로드한 파일과 바이트·배치가 같다는 검증이 아니다. `export_basis=current_exporter_from_frozen_revision`, `historical_download_identical_verified=false`와 조회 시각을 보존했다. 저장 당시 생성 원문과 사용자 교육내용은 각각 원래 필드로 보관하며 변경 여부를 자동 채점하지 않았다.

컨텍스트 충돌은 본문 조회 없이 별도 표시하고,404·현재 검사에 의한 PPT422는 그대로 보존하도록 했다. 오류를 없애기 위한 재생성·기존 근거 검사 완화는 하지 않는다. 준비 활동시간·품질 점수·계정 소유권·실제 교육 실시·현장 안전성은 미확인 상태다. 저장 성공의 flow_complete를 사람의 검토 완료로 해석하지 않는다.

## 검증·보관

최종 관련 **33시험 통과·실패0**: 신규TBM8개 + 기존 참가자 스냅샷15개 + 평가표 원안10개. 이전35시험·전체1728시험과 합산하지 않는다. 테스트는 합성 HTTP 계약이며 위 실제GET 검증과 구분한다.

최종 비공개 `MainServer/event-exports/final-three-tbm-quality-20261120-180921`에 JSON·PPT·README·해시, 같은 이름의 ZIP5파일을 보관했다. SHA-256·가명범위·버전·PPT 구조·ZIP CRC 대조 통과. 원안과 PPT는 Git/Discord/Drive에 업로드하지 않았다. 이전18:07 확인 묶음도 보존했다.

프론트·분석·TBM 생성 코드·운영 서버 설정/프로세스는 수정하지 않았다. 메인 백엔드의 오프라인 인계 도구만 추가했다. WBS83·155·189의 증거를 갱신하되 전문 품질·준비시간·관찰·교육 실시 판정은 완료 처리하지 않는다.

관련: [평가표 원안 인계](PARTICIPANT_QUALITY_HANDOFF_20261120.md), [별도 TBM 측정 계약](TEST_PREPARATION_20261119.md), [인수 조건](WBS_ACCEPTANCE_INDEX_20261120.md).
