# 본 서비스 TBM 통합 — 2026-11-17

## 적용 결과

- 팀 공유 주소: https://desktop-dvrjegp.tailf0cb1c.ts.net/tbm/
- 기존 본 서비스의 TBM 메뉴(/tbm)는 위 주소로 전체 이동한다. 별도 :8443 주소도 유지한다.
- 소스는 이 브랜치의 tbm 폴더(날짜 포커스 수정 1280465 포함). 기존 TBM 화면 소스·API·저장자료는 삭제하거나 변경하지 않았다. 기존 TBM 화면으로 가던 메뉴 연결만 새 TBM으로 전환했다. 예전 API는 호환성과 기존 자료 보존을 위해 그대로 남아 있다.
- 기존 프론트 번들과 분석 코드는 수정하지 않았다. 본 서비스의 배포 화면 식별값과 capabilities 응답이 전환 전후 일치한다.
- TBM 전용 integration.py가 현재 배포된 백엔드 gateway를 읽기 전용으로 가져와 /tbm을 우선 연결한다. 과거 비교창·fetch 가로채기용 service-bridge.js는 연결하지 않고, TBM 메뉴 이동만 담당하는 main-navigation.js를 사용한다.
- 본 서비스에 연결된 TBM의 홈 링크는 /homepage로 복귀한다. 사람 설명도 8종과 원본 파일을 유지하며, 작업별로 해당 그림을 선택한다.

## 실제 확인한 범위

- 운영 HTTPS Chrome: 실제 로그인 → 본 서비스 TBM 메뉴 → 수동 대차 조건 확인 → 공식 자료 검색·선택 → 실제 LLM v14 생성(200) → 사람 그림 표시 → 검토 체크 → MySQL 저장(200) → 실제 PPTX 다운로드 → 저장본 재열기·그림 유지 → 본 서비스 홈 복귀.
- 신규 저장본: 513223a2-2fea-48e3-a3ef-113fc55659ee / v1. 실제 다운로드 6쪽, 그림 이미지 바이트와 원본 handcart_transport.png 일치, 출처 스냅샷의 저장본 ID 일치.
- 민석·다경의 신뢰된 Tailscale 신원 헤더로 운영 서버 내부에서 조회·검색·실제 MySQL 저장·PPTX 출력 200 확인. 두 계정의 저장 시험은 기존 실제 LLM 초안을 재사용했고, 각각 새 모델 추론을 수행한 시험은 아니다. 팀원 본인 PC에서 직접 시험했다고 표현하지 않는다.
- 역할별 생성·저장·출력 허용은 별도 합성 모델 회귀 시험에서도 확인. Python 86개, JS 2개 통과. 한 번의 503 응답은 재시도 UI 시험용 합성 오류이며 최종 생성은 실제 모델을 사용했다.
- 구버전 저장자료와 :8443 서비스는 유지. 본 서비스 위험성평가 API는 기존 배포 backend 그대로 전달한다.
- 다른 채팅의 frontend-work/tests/funnel-live.cjs 수정은 발견했으나 변경·커밋하지 않았다.
- 실제 시험 근거: tests/results/main_integration_20261117.json. 그림·PPTX·화면은 로컬 output/tbm-main-integration-1117. 안전 전문가의 품질 승인이나 모든 작업 시나리오 통과를 뜻하지 않는다.

## 운영 연결과 재실행

- Tailscale 443 → 8040 통합 gateway → 기존 API 8000 및 /tbm 전용 앱.
- 기존 Tailscale 8443 → 8051 별도 TBM은 계속 유지한다. DB와 전용 8054 모델을 공유하므로 중복 데이터 이전이나 모델 교체가 없다.
- run-integrated.py는 --backend로 실제 운영 backend-publish-1111/backend를 지정하고 import 파일 경로도 검증한다. 이 TBM 체크아웃에 들어 있는 과거 backend 복사본을 잘못 실행하지 않는다.
- start-integrated.ps1에 MainRuntime, PrivateConfig, ModelKeyFile, LogDirectory를 지정해 실행한다. 개인 설정·키 파일은 Git에 올리지 않는다. 기존 DB·8054 모델이 먼저 켜져 있어야 한다.
- 실행기는 관리 중인 gateway PID와 명령을 확인하고 gateway만 전환한다. DB·기존 API·모델·기존 프론트 빌드는 중지하거나 재빌드하지 않는다.
- PC 재부팅/일반 main starter가 gateway를 새로 띄운 뒤에는 이 TBM 통합 실행기로 gateway를 다시 시작해야 한다. 이번 작업에서 Windows 자동 시작 작업을 새로 등록하거나 기존 시작 도구를 변경하지 않았다.
- 실패 시 기존 backend 작업 폴더에서 기존 Python으로 `-m scripts.team_gateway --config <MainRuntime>/team-server.json`을 실행하면 원래 gateway로 복구된다. start-integrated.ps1의 시작 실패 경로도 원래 gateway 재시작을 요청한다. 강제 실패를 운영 서버에 만들어 복구 경로를 시험하지는 않았다.

## 남은 한계

- 모델은 CPU·단일 슬롯이며 생성 지연과 동시 요청 대기가 남아 있다. 전체 420초 제한/브라우저 435초 제한은 대기 안내와 무한 대기 방지이며 속도 개선을 보장하지 않는다.
- 테스트는 운영자 Chrome 및 서버 내부 팀원 신원 요청 기준이다. 팀원 각자의 PC·브라우저에서 재접속 확인이 필요하다.
