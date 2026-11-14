# 현재 PC의 사용자별 저장소 연결 · 2026-11-14

## 범위와 이전 PC와의 관계

현재 팀 주소는 https://desktop-qtp7f26.tailf0cb1c.ts.net 이다. 사용자가 승인한 본인 및 기존 팀원 두 명의 Tailscale 접속을 이용한다. 별도 로그인 화면이나 앱 비밀번호를 만들지 않는다. 프론트·분석은 읽기만 하고 백엔드만 변경한다.

이전 PC가 없어도 현재 PC에 새 사용자별 저장소를 연결할 수 있다. 기존 업무 DB `risk_app`과 분리된 `risk_access_current`를 만들고 7개 접근·알림·방문·TBM 임시입력 테이블을 초기화했다. 기존 승인 명단의 본인은 관리자, 두 팀원은 실무자로 매핑했다. 이는 이전 PC의 알림·방문 기록·미완성 입력을 복구한 결과가 아니다. 이전 DB를 받을 때 현재 기록을 덮어쓰지 말고 사용자 식별자 대응과 병합을 별도로 검토해야 한다.

`identity_mode=tailscale`, `workflow_enforced=false`를 사용한다. 기존 업무 전체에 사용자별 접근 제한을 새로 적용하는 변경이 아니다. 사용자별 알림·임시입력과 관리자 조회 API만 이미 구현된 권한 검사를 따른다.

## 백엔드 운영 도구

`scripts.tailnet_members`는 비공개 구성원 명단과 기존 게이트웨이 승인 명단이 정확히 일치해야 등록한다. 기존 역할·이름·활성 상태가 다르거나 명단 밖 사용자가 있으면 전체 작업을 거절한다. 기존 사용자와 기록을 변경하지 않으며 같은 명단을 재실행하면 추가 등록하지 않는다. 새 사용자에는 비밀번호 인증이 불가능한 값을 저장한다.

실제 이메일·DB 접속 정보·서명 비밀값·백업은 Git 밖 서버 실행 폴더에 둔다. 명단 JSON은 `username`, `display_name`, `role`을 가진 객체 배열이며 `role`은 `admin` 또는 `worker`다. 명단 파일 경로만 명령에 전달한다.

```powershell
python -m scripts.access_admin init --private-config "$runtime/private-config.json"
python -m scripts.tailnet_members --private-config "$runtime/private-config.json" --team-config "$runtime/team-server.json" --members "$runtime/tailnet-members.json"
python -m scripts.check_access_service --private-config "$runtime/private-config.json" --team-config "$runtime/team-server.json"
```

위 초기화는 운영자가 별도 MySQL DB를 준비한 뒤 실행한다. `init`을 업무 DB에 실행하지 않는다. 실제 설정 변경 전 세 설정 파일과 전체 업무 DB를 비공개 백업했다. 접근 DB 초기 백업도 체크섬과 스키마 검증을 통과했다. 백엔드 전용 배포 도구는 접근 기능이 켜져 있으면 업무 DB와 접근 DB를 모두 백업한 뒤 API·게이트웨이를 재시작한다.

## 연결할 API

팀 HTTPS 주소와 같은 출처의 상대 경로를 사용한다. 프론트에 키·비밀번호·Tailscale 이메일을 전달하지 않는다.

- `GET /api/v1/auth/me`: 현재 접속자의 역할과 식별자.
- `GET /api/v1/notifications`: 본인 알림함. 실제 팀원에게 시험 알림을 발송하지 않는다.
- `PUT /api/v1/tbm/input-drafts/{draft_id}`: 미완성 입력 전체 저장. 처음에는 `expected_version: 0`, 이후에는 조회한 현재 버전을 전달한다.
- `GET /api/v1/tbm/input-drafts/{draft_id}`: 본인 입력 이어쓰기. 빈 값·미완성 날짜·입력 공백을 보존하며 완성된 TBM으로 처리하지 않는다.
- `PUT /api/v1/telemetry/visits`: 화면이 보낸 방문·누적 시간 저장. 실제 체류시간 측정이 자동 완료된 것으로 보고하지 않는다.
- `GET /api/v1/admin/telemetry/summary`: 관리자용 집계. 자동 이탈 원인 추정 기능은 아니다.

프론트 UI 연결은 프론트 담당 범위다. 백엔드 API 활성화를 화면 연결 완료로 보고하지 않는다. 자세한 계약은 [로그인 없는 알림 인계](TAILSCALE_NOTIFICATION_HANDOFF.md)와 OpenAPI를 참조한다.

## 검증 상태

관련 자동 시험 46개 통과. 비밀번호 없는 등록·중복 실행·승인 명단 불일치·기존 계정 충돌 시 무변경, 서명 위조 거절, 사용자별 임시입력 격리·이어쓰기·중복 요청·버전 충돌, 접근 백업 호환성을 확인했다. 기존 Starlette/AnyIO 경고 1건.

현재 PC MySQL에 3명 등록 및 재실행 시 추가 0명·기존 3명 유지까지 확인했다. 실제 HTTPS 적용과 업무 흐름 검증 결과는 배포 후 아래에 기록한다. 원본 기업 검색 데이터의 이관·E5 실제 검색은 별도 미완료 항목이다.
