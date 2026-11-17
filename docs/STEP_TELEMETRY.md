# STEP 계측

5e29e44 UI를 기준으로 위험성평가와 TBM 화면 이벤트를 서버 `/api/v1/telemetry/events/batch`에 연결했다. 화면 디자인과 입력 내용은 변경하지 않는다.

- 위험성평가: A 작업 입력 → B 위험요인 선택 → C 평가표 검토 → D 저장 성공. Excel 다운로드는 별도 step_complete다.
- TBM: A 작업 입력 → B 참고자료/템플릿 구성 → C 교육자료 검토·수정 → D PPTX 다운로드 성공.
- 성공 응답 전에는 완료로 기록하지 않는다. 전송 실패는 업무를 차단하지 않고 동일 이벤트를 재전송한다. 세션별 대기열은 200개이며 초과 건은 lost 수로 확인한다. 409/422·불완전 응답은 자동 폐기하지 않고 큐를 유지해 원인을 확인한다.
- 자동 검증은 `/?measurement=verification`, 팀원 고객 역할 시험은 `/?measurement=internal-roleplay`로 시작한다. 분류는 해당 탭 세션에 유지된다. 새 탭에서 새 시험을 시작한다. 기본 unclassified와 자동 검증을 고객 역할 시험 결과에 섞지 않는다.
- active_ms는 화면이 보이고 브라우저 포커스가 있는 시간이다. 실제 집중 시간이나 마우스 활동을 의미하지 않는다. elapsed/active/wait는 방문별 누적값이므로 합산하지 않고 마지막 이벤트 인덱스를 사용한다.
- 창 종료는 unknown이다. 이벤트 누락·네트워크 장애·업무 이동을 고객 이탈 이유로 단정하지 않는다. 재방문, 기존 문서 편집은 전체 신규 작성 퍼널과 구분한다.
- 원문 입력, 이름, 이메일, 문서 내용은 전송하지 않는다. UI 커밋과 flow_version으로 비교 조건을 고정한다.

검증: `node --test tests/telemetry.test.mjs`. 실서버 전체 연결 시험은 백엔드 `scripts/check_team_workflow.cjs`에서 실제 저장·Excel·TBM·PPTX와 이벤트 DB 저장을 함께 확인한다. 자동 시험은 UX 만족도나 안전 대책의 전문가 적합성 검증을 대신하지 않는다.


## 로그인 연동 후 점검 (2026-11-17)

평가표는 assessment-v2-{measurement}, TBM은 tbm-v1-{measurement}이다. 실제 단계·페이지·버튼 규격 및 KPI 한계는 FUNNEL_KPI_AUDIT_20261117.md 참조. 전송은 최대 100건 Batch이며 success/atomic/items의 event_id·duplicate 확인 후에만 큐에서 제거한다. 로그인 서버 user_id별 큐를 사용하고 로그아웃/세션 종료 시 타이머·리스너를 해제한다. 소유자 미확인 구형 공용 큐는 자동 전송하거나 삭제하지 않는다.

전체 프론트 테스트 26개와 백엔드 관련 54개 통과. 실제 운영 화면에서 E5·LLM·평가표 저장·Excel·TBM·PPT 및 이벤트 34건 DB 저장/중복 방지/전송 실패 복구를 확인했다. 추가 계정 admin/worker의 로그인·권한·로그아웃도 검증했다. 새 이벤트 종류·누락 계측은 구현하지 않고 제안만 작성했다. 상세 결과는 ../tests/results/funnel_20261117.json.
