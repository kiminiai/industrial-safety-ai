# 관리자 검토 관찰 기록 · WBS 188 / KPI 8

WBS KPI-FE-01의 백엔드 지원을 구현했다. KPI 측정표의 기준은 **검토자의 실제 활동시간 합계 / 검토 완료 평가 건수**, 반복 검토 포함·대기 제외다. 프론트와 분석 코드는 수정하지 않는다. [담당 101개 항목 대조](WBS_OWNER_REVIEW_20261117.md)에서 공동 업무와 남은 일을 확인할 수 있다.

## 의미와 범위

- 관리자 본인이 수행한 실제 `request_changes` 또는 `approve`의 불변 업무 버전과 연결한다. 당시 평가표 ID/버전과 제출 회차를 서버에서 대조한다.
- 관찰표 수동 입력 또는 화면 보고 구간을 받는다. 이 API가 사용자의 집중 시간을 직접 관찰하거나 보고의 진실성을 증명하지 않는다.
- `active`, `waiting`, `inactive`를 분리한다. 시작·중단·재개는 구간으로 표현한다. 순서 오류·중복·빈 구간, 다른 검토와 동일 관리자의 활동시간 중복은 거절한다.
- 구간은 연속이어야 하며 휴식은 inactive로 입력한다. `coverage_complete`는 모든 활동을 관측했다는 보고자의 선언이다. 관찰 시작 이전/종료 이후가 실제 비활동이었는지는 서버가 검증하지 않는다.
- 제출 이전/결정 이후 시각, 0/음수 구간, 24시간 초과 관찰, 500개 초과 구간은 거절한다. 업무 시각은 초 단위이므로 결정 시각의 해당 1초까지 허용한다.
- 입력·정정은 작성 요청·평가표 원문·승인 상태를 변경하지 않고 알림을 보내지 않는다.

## API 계약

모든 경로는 `/api/v1` 아래이며 관리자 인증이 필요하다.

`POST /admin/review-observations` (201):

```json
{
  "request_id": "existing-request-id",
  "decision_version": 3,
  "method": "manual_observation",
  "evidence_id": "observation-sheet-001",
  "coverage_complete": true,
  "segments": [
    {"state":"active","started_at_ms":1000000,"ended_at_ms":1010000},
    {"state":"waiting","started_at_ms":1010000,"ended_at_ms":1030000},
    {"state":"inactive","started_at_ms":1030000,"ended_at_ms":1040000},
    {"state":"active","started_at_ms":1040000,"ended_at_ms":1045000}
  ]
}
```

위 시각은 합성 예시다. 실제 호출은 제출/검토 사이 Unix 밀리초를 사용한다. evidence_id는 원문·이름 대신 관찰표의 비식별 참조 코드다. method는 `manual_observation` 또는 `client_activity`다.

- `PUT /admin/review-observations/{observation_id}`: 같은 본문과 `expected_version`으로 정정. 작성자·검토 대상 변경 불가, 이전 버전 보존.
- `GET /admin/review-observations?request_id=...&as_of=...`: 해당 시각까지 저장된 최신 관찰 버전. 미래 시각 거절, as_of 생략 시 현재.
- `GET /admin/review-observations.csv`: 같은 매개변수로 구간 합계·평가표 버전·관찰 버전·방법·집단 출력. 원문·제목·이름 제외.
- `GET /admin/workflow/assessment-metrics`: 기존 KPI 6/7 유지, KPI 8 관찰 연결. 선택적 `request_id` 필터와 `measurement_group`을 함께 사용 가능.

모든 쓰기는 기존 `Idempotency-Key`(8~100자)를 사용한다. 동일 재전송은 기존 응답, 다른 내용의 동일 키·검토 중복 생성·낡은 정정은 409다. 실제 검토자와 다른 관리자는 기록을 변경할 수 없다. worker는 쓰기·조회·CSV 모두 403이다. 응답은 no-store다.

## 계산·미측정

현재 승인된 평가 건만 검토 완료 분모로 삼는다. 보완·재검토 후 재승인까지 모든 실제 검토 회차의 활동시간을 합산한다. 회차별 coverage_complete 관찰이 하나라도 빠지면 해당 건은 미측정이다. 완료 분모 중 미측정 건이 있으면 전체 평균도 null이다. 승인 대기·waiting·inactive는 활동시간이 아니다. 재검토로 승인이 해제되면 완료 분모에서 빠지고 재승인 후 새 관찰이 필요하다.

과거 시각 조회는 당시 존재하던 관찰 버전을 사용한다. verification과 field 집단을 구분하며 field 라벨만으로 실제 참가자 시험을 인증하지 않는다. 효과·안전·품질을 자동 판정하지 않는다.

## 저장·검증

기존 별도 계정 DB의 service_work_items/service_work_events를 재사용한다. 테이블 추가·ALTER·자료 이관은 없다. 검토 회차 고유키와 사용자별 잠금으로 중복을 막는다. 정정 이력은 기존 백업·복원에 포함된다.

- 신규 관찰·기존 승인/개선조치/TBM/취합/계산/권한/백업 관련 **63개 시험 통과**. 요청별 필터 추가 후 관련 19개 재통과(63개에 포함, 합산 안 함).
- 누락/부분 관측/null, 반복 검토, 대기 제외, 재승인, 시각·구간 오류, 권한, 중복/정정 충돌, 과거 조회, 원문 불변, 백업 복원을 확인했다.
- 기존 Starlette 시험 도구의 폐기 예정 경고 1종이 있다.

운영 실행기: `python -m scripts.check_review_activity --runtime-dir <기존 비공개 runtime> --origin <팀 HTTPS> --output <새 비공개 결과 파일>`.

기존 시험 계정으로 E5→실모델 초안→평가표 저장→TBM 변경/PPTX, 제출→보완→재제출→승인, 관찰 동시 재전송/정정/CSV/권한을 확인한다. 생성한 합성 평가표·업무·관찰은 검증용이며 현장 실적으로 합산하지 않는다. 프론트 관찰 화면과 실제 참가자 측정은 미완료다. 운영 결과는 확인 후 추가한다.

## 실제 운영 확인 · 2026-11-17

- 현재 PC의 기존 팀 HTTPS에서 백엔드 `a1c2231100880f78e4fc7c2e3b9efe24c00b6ea4` 실행을 확인했다. 기존 업무 19표·계정 DB를 먼저 비공개 백업했다. API·게이트웨이만 재시작했으며 DB 스키마·모델·프론트 빌드 변경은 없다.
- 실행기 결과 completed=true. 실제 E5/로컬 모델/운영 MySQL에서 검증용 평가표 저장·재조회, TBM 변경 미리보기/저장, PPTX v2 9장·v3 11장 본문/출처/버전 대조 통과.
- 검증용 작성 요청 1건의 제출→보완→재제출→승인, 관찰 2회차·정정 2버전 확인. 두 동시 재전송은 단일 기록, 빠진 회차와 부분 관측은 null, 활동 합계에서 waiting/inactive 제외, 낡은 정정409·worker 쓰기/조회/CSV403 확인. 관찰 전후 평가표와 승인 상태는 동일하다.
- JSON/CSV 대조 및 로그아웃 완료. 알림 발송 없음. 관찰 시간은 의도적으로 넣은 합성 시험값이며 실제 관리자 속도·현장 성과 수치가 아니다.
- 비공개 증빙: 기존 runtime의 `review-activity-checks/verification.json` 및 `workflow/tbm-v2.pptx`, `workflow/tbm-v3.pptx`. 계정·원문·출력 파일은 Git에 올리지 않는다.
- 프론트 지문은 기존 `bb6728baa42c5411f89d0d9784506cba3e1f2de27ae6169e558b2158aebdcd79`다. 최신 프론트 소스 배포/화면 계측과 실사용자 시험은 이 검증에 포함되지 않는다.

## WBS·인계 반영

WBS 48·78·92·188행의 AA 상태와 AB 증빙 링크, 총 8셀을 갱신했다. 4행 112셀을 다시 읽어 변경값과 기존 달성률·일정·수식·서식·검증 규칙·메모를 대조했다. Google이 링크에 자동 부여한 hyperlink 정보와 빈 textFormat 컨테이너만 정규화해 비교했으며 다른 차이는 없었다. 전체 공동 과업 달성률은 유지했다. 188행의 0%를 백엔드 API 개발만으로 100%로 올리지 않았다.

Google 렌더 화면 확인은 Windows 브라우저 도구가 현재 URL을 확정하지 못해 중단했다. API를 통한 값/서식 검증은 통과했으나 화면 시각 검수 완료로 기록하지 않는다. 이번 최종 기록은 문서 변경이며 실제 실행 코드는 위 a1c2231이다.
