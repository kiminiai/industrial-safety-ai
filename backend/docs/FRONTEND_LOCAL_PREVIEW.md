# 다경님 로컬 UI 개발 — 백엔드 키·DB·모델 설치 없이

Python과 Node.js, 로그인된 Tailscale만 필요하다. backend .env 전체나 pip 설치는 필요 없다.
기존 프론트 소스·UI는 수정하지 않는다. 아래는 완전 오프라인 Mock이 아니라 팀 서버의 읽기 전용 API를 이용한 로컬 개발이다.
서버 PC와 Tailscale이 실행 중이어야 한다. 조회되는 자료는 실제 팀 서버 자료이며 합성 Mock으로 표시하지 않는다.

## 터미널 1: 백엔드 저장소 루트

최신 integration/safemate-handoff-1111을 받은 뒤 실행한다.

```powershell
python backend/scripts/frontend_preview_proxy.py --team-origin https://<전달받은-팀서버>.ts.net
```

전달받은 실제 테스트 주소의 루트 도메인으로 바꾼다. 기본 로컬 포트는 18040이다.
이 프로그램은 Python 표준 라이브러리만 사용하고 127.0.0.1에만 바인딩한다.
계정 이메일·프로젝트 키를 입력하거나 브라우저에 저장하지 않는다. 인증은 해당 PC의 승인된 Tailscale 계정으로 처리한다.

## 터미널 2: 프론트 저장소 루트

```powershell
$env:BACKEND_URL='http://127.0.0.1:18040'
npm ci
npm run dev
```

http://127.0.0.1:5173에서 로컬 화면을 확인한다. 소스를 고치면 Vite의 기본 실시간 갱신이 적용된다.
Tailscale 테스트 사이트의 빌드가 바뀌는 것은 아니다. 팀 서버 반영은 별도의 pull·build 단계다.
이미 npm ci를 완료한 경우 의존성 변경이 없다면 반복할 필요 없다.
연결 프로그램이 포트 사용 중 오류를 내면 같은 프로그램이 켜져 있는지 확인하고 다른 서비스를 임의 종료하지 않는다.

## 사용 범위

화면 열기, 목록·기존 문서 조회, 검색·작업조건 질문, 기존 문서의 로컬 폼 편집, 저장된 출력물 조회가 가능하다.
새 AI 생성·DB 저장·수정·삭제·TBM 생성은 403 PREVIEW_READ_ONLY로 차단한다. 화면에서 버튼이 보이더라도 서버 데이터는 변경하지 않는다.
생성·저장까지 하는 통합 시험은 팀 테스트 주소에서 한다.
완전 오프라인 Mock 모드는 별도 프론트 작업이며 이 지원 도구가 해당 모드를 구현했다고 주장하지 않는다.

종료는 터미널 1과 2에서 Ctrl+C다. 다음 PowerShell 창에는 BACKEND_URL이 자동 유지되지 않는다.
일반 로컬 백엔드로 돌아가려면 Remove-Item Env:BACKEND_URL을 실행한다.

## 검증

신규 시험 15개 통과. 실제 Tailscale HTTPS를 로컬 HTTP로 연결해 ready·capabilities·E5 검색 정상, 저장 403 차단을 확인했다.
이번 시험은 실제 중계 HTTP 경로 검증이며 다경님 PC에서의 브라우저 시험을 대신하지 않는다.
