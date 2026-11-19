# 작성 시도별 분류 보존 및 기존 전달본 보완

기존 전체 이벤트 전달본의 events.json에는 분류가 있었지만 attempts.json 896건에는 없었다. 이벤트와 결합하지 않고 작성 시도 집계만 사용하면 자동 검증을 참가자 성과로 오해할 수 있어 분류를 보존한다.

- 신규 추출: 작성 시도별 category 추가, 사용자 키와 시도 ID로 연결.
- 기존 스냅샷: `python -m scripts.annotate_attempt_handoff --source <analysis-folder> --output <new-private-folder>`.
- 기존 events.json/attempts.json의 SHA256을 검증한 뒤 DB·가명 사용자·시도 ID를 함께 대조한다. 원본 변경·운영 DB 접속 없음.
- 누락/중복 시도·알 수 없는 분류는 거절한다. 한 시도의 분류가 섞이면 mixed_requires_review이며 임의 참가자 성과로 취급하지 않는다.
- 출력은 가명정보를 포함하므로 기존 비공개 인계 절차를 사용한다. 공개 Git에는 코드·시험·설명만 둔다.

## 실제 파일 검증

11/19 배포 후 보관 스냅샷 896시도를 새 비공개 폴더 `MainServer/event-exports/20261119-attempt-categories`에 보완했다. 출력 해시 검증 통과·분류 누락0. 자동 검증701, 시험 계정 미확정14, 미분류181이며 DB가 다른 기록을 묶어 실사용자 수/완료율로 계산하지 않는다. 시험 계정14시도는 참가자14명이나 유효 시험14건이라는 뜻이 아니다.

직접 관련 시험10개 통과. 앞선 집계 회귀23개와 중복되는 시험이 있으므로 합산하지 않는다. 참가자 동의·관찰 시각·시나리오·전후 비교·품질 채점은 여전히 별도 확인 대상이다. 서비스 운영 배포가 필요한 API 변경이 아닌 오프라인 전달본 보완이다.

## 저장본 상태 대조 후속

`--assessment-database`를 명시하면 원본 manifest의 document_revisions.csv SHA까지 검증하고 선택한 업무DB의 assessment_revisions에서 정확한 ID·버전만 대조한다. 로그인/이벤트 DB와 업무 DB가 다를 수 있어 둘을 같다고 가정하지 않는다. 다른 DB의 같은 ID나 더 최신 버전으로 대체하지 않는다. 중복/누락/혼합 상태는 requires_review, 연결 없음은 unlinked로 표시하고 기존 이벤트 기반 status를 덮어쓰지 않는다.

기존 896시도에 적용한 새 비공개 전달본 `event-exports/20261119-attempt-saved-results`: saved88·draft5·requires_review2·unlinked801, 출력 SHA 검증 통과. 이 수치는 전체 자동 검증·시험계정·미분류를 포함한 스냅샷 연결 현황이다. 홈/목록 등 저장 목적이 아닌 시도가 포함된 unlinked를 실패 건수로 보거나 saved88을 실제 참가자 성공 건수로 보고하지 않는다. 운영 DB 접근·쓰기 없음. 새 대조와 기존 퍼널/시간 집계 관련 회귀30개 통과(이전 시험 수와 합산 금지).
