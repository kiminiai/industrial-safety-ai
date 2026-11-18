# 세 역할 자동 이벤트·관리자 검토 누락 점검

## 직접 확인한 범위

운영 화면 `46303d1`에서 관리자·실무자·개발자로 각각 로그인해 평가 작성 진입→홈 이동, 기존 합성 평가표의 저장본 검토→내용 펼치기→홈 이동을 수행했다. 프론트·분석 코드는 수정하지 않았다. 업무 문서 수정·모델 호출·알림 발송은 하지 않았다.

|역할|평가 작성 진입/이탈 화면 이벤트|MySQL 필드별 일치|저장본 검토 화면 이벤트|
|---|---:|---:|---:|
|admin|3|3|0|
|worker|3|3|0|
|developer|3|3|0|

각3건은 `step_enter`, `page_enter`, `step_exit`다. 브라우저 전송 내용과 MySQL 사용자·종류·순서·시간·페이지 값을 전부 대조했다. 수신 응답도200/atomic이었다. 실사용자 성과가 아니라 `verification` 집단의 기술 시험이다. 이 짧은 경로에서 heartbeat·버튼을 실행하지 않았으므로 그 이벤트까지 시험했다고 표현하지 않는다.

운영 DB의 기존 업무 이력에는 관리자 create2/request_changes2/approve2, 실무자 submit4가 있었다. 성공한 업무 전이는 `service_work_events`에 자동 저장된다. 이 수치는 합성 시험을 포함하며 현재 사용자 이용 성과가 아니다. 화면 열람·읽기·체류와 서버 승인 결정은 별개다.

## 백엔드 보완

기존 `/telemetry/attempt-links`는 평가 작성(`flow_id=assessment`)만 받는다. 저장본 검토 화면을 작성 퍼널로 위장하지 않도록 아래 연결 API를 추가했다. 기존 계측 테이블을 재사용하며 스키마를 변경하지 않는다.

`POST /api/v1/telemetry/review-links`

```json
{"attempt_id":"검토화면시도ID","assessment_id":"저장된평가표ID","assessment_version":1}
```

- 인증된 본인의 이미 수신된 `flow_id=service`, `step_id=saved_review`, `page_id=assessment_saved_review` 이벤트가 있어야 한다.
- 존재하는 saved 불변 버전만 받는다. 같은 시도는 다른 문서/버전으로 바꿀 수 없고 동일 재전송은 duplicate로 처리한다.
- 관리자·실무자·개발자 모두 본인 이벤트를 수집/연결할 수 있다. 다른 사용자 시도를 대신 연결할 수 없다. 결과 조회·CSV는 기존대로 개발자만 가능하다.
- 응답의 `approval_verified`, `review_completed_verified`, `activity_measured`는 false다. 연결 성공을 사람의 승인·읽기 완료·활동시간 관측으로 바꾸지 않는다.
- capabilities의 오래된 KPI `administrator_only=true`를 false, `developer_only=true`로 정정하고 검토 연결 URL/이벤트 문맥을 제공했다.

관련 **59개 회귀시험 통과**, 실패/생략0. 기존 작성 링크·퍼널·권한·관리자 검토 기록도 포함한다. 팀의 개발자 출력 권한 보완 `dbca7b4` 위에 재적용한 최종 결과다. 기존 Starlette/AnyIO 경고1종은 남는다. 새 API의 운영 적용 결과는 적용 후 별도 기록한다.

## 프론트 담당자 전달: 자동 수집 연결 필요

API 수신은 역할별로 정상이다. 아래는 화면에 아직 호출이 없어 생기는 누락이며 백엔드에서 사용자 행동을 꾸며 만들어 넣지 않았다.

1. `FieldReviewPage.jsx`: 저장본 검토 진입/복귀/이탈, 작업 내용 펼치기, 인용 근거 열기. `telemetry.enter('service','saved_review',{fresh:true})`, `pageEnter('assessment_saved_review')`로 별도 시도를 시작한다. 기존 tracker의 흐름 버전 `service-v3-<측정집단>`을 사용한다. 문서나 버전이 바뀌면 새 시도를 만든다.
2. 검토 페이지의 버전 조회는 `telemetry.wait`로 감싸 대기와 활동을 분리한다. 자료 조회 성공·Batch 전송 ACK 후 새 `/review-links`에 저장본 ID/버전과 시도 ID를 연결한다. 코드 이벤트에 제목·본문·사람 이름·동적 URL을 넣지 않는다.
3. `AppLayout.jsx`는 현재 평가 작성3경로와 `/tbm` 외 경로에서 `telemetry.leave()`를 실행한다. 동적 `/assessments/:id/reviews/:version`을 붙일 때 부모 effect가 새 검토 시도를 즉시 종료하지 않도록 페이지 수명주기를 함께 조정해야 한다.
4. 검토 버튼 예시 target은 `review_expand_task`, `review_open_evidence`, `review_back_list`. 누적 시간은 방문별 마지막 `step_progress/step_exit`의 elapsed/active/wait를 사용하고 heartbeat 값들을 더하지 않는다. 탭 비활성 시간 제외 규칙은 기존 tracker를 유지한다.
5. 홈·목록·알림·KPI 계산·관찰 시작/종료/저장에도 공통 페이지/버튼 이벤트 연결이 없다. 각 실제 동작에 정적 page_id/target을 부여한다. 측정 도구 메뉴를 개발자에게만 보이게 하는 것과 관리자·실무자의 업무 이벤트 수집을 구분한다.
6. AI 대책 선택 채택 버튼도 `AiMeasureSuggestions.jsx`에서 현재 클릭 이벤트를 보내지 않는다. 선택/직접 수정 행위를 분석할 경우 별도 target을 연결한다. 저장·Excel 반영 기능 자체는 이미 해결됐으므로 재개발하지 않는다.
7. 현재 저장본 현장 검토 화면은 승인/반려 업무 화면이 아니다. 서버의 request_changes/approve 이력은 이미 자동 보관되지만, 해당 업무 UI를 연결할 때 클릭·대기·성공/실패 이벤트를 추가해야 검토 여정이 이어진다. 클릭만으로 승인 성공이나 검토 완료로 기록하지 않는다.

프론트 수정 전에는 **모든 역할의 모든 행동이 자동 수집된다고 보고할 수 없다**. 전송된 핵심 작성/TBM 이벤트, 성공한 서버 업무 전이, 수동 관찰 기록, 아직 연결하지 않은 화면 이벤트를 구분한다.

비공개 증빙: `output/role-event-audit-1118-v4/browser-report.json`, `db-report.json`, 역할별 검토 화면 PNG 및 `expected-private.json`. 최초 시험은 화면 전환/로그인 대기 조건 때문에 중단됐고 v4에서 이벤트 ACK를 기다려 세 역할을 완료했다. 앞선 중단 시험을 성공 수에 포함하지 않았다.

점검 뒤 팀 UI `7f46d15`의 AI 제안 선택 대상 안내가 추가됐으나 해당 변경에는 telemetry 호출 추가가 없다. 이 변경을 덮어쓰거나 프론트 파일을 수정하지 않았다. 새 개발자 평가표 출력 허용 역시 유지하며 측정 수집/조회 권한과 혼동하지 않는다.

## 운영 반영 및 새 연결 API 실제 DB 대조

- 실행 API `75e2a362f223afb19e24c1b6031ae259536c8daf`를 확인했다. API만 재시작했으며 DB·모델·게이트웨이 프로세스와 당시 최신 화면 빌드 식별자를 유지했다. 스키마 변경은 없다.
- 관리자·실무자·개발자 각각 **별도 합성 검토 이벤트1건과 저장본 링크1건**을 생성해 MySQL의 모든 전송 필드·서버 사용자 역할·정확한 평가표 ID/버전과 대조했다. 동일 재전송은 duplicate, 다른 사용자 시도·다른 문서 지정은409, 기존 작성 링크 API에 검토 시도 지정도409였다.
- 기존 합성 평가표 v1의 전후 해시가 같았다. 업무 문서 수정·모델 호출·알림 발송 없음. 시험 세션은 로그아웃했다.
- 이3건은 **프론트가 보낸 검토 이벤트가 아니라 새 백엔드 계약 시험**이다. 위의 실제 UI9건과 섞어 UI12건으로 보고하지 않는다. 이 API를 추가해도 검토 화면의 자동 수집 누락은 프론트 연결 전까지 남는다.
- API 시험의 `approval_verified`, `review_completed_verified`, `activity_measured`는 false로 유지했다. 실제 검토 활동시간이나 사람의 읽기/승인을 생성하지 않았다.

비공개 증빙 `output/role-event-audit-1118-v4/review-link-api-report.json`, `release-after.json`. 최신 팀 변경 위의 회귀 XML은 `output/review-event-links-1118-merged-tests.xml`(59통과)이다. 이번 수정·검증 범위 밖의 화면 이벤트까지 수집 완료라고 주장하지 않는다.
