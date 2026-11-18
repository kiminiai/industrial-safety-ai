# 팀 개발 서버 운영

## 현재 주 서버 · 2026-11-19

**업무 원본 DB는 매장 PC 기준으로 유지한다.** 이 PC의 접속 서버 설정과 업무 데이터 이전을 구분한다. 두 PC DB는 동기화되지 않으며 매장 복귀 시 기존 매장 DB를 덮어쓰지 않는다. 아래 주 서버 변경은 실행 주소의 기록이다.

사용자 결정으로 `DESKTOP-QTP7F26`를 주 서버로 사용한다. 팀 주소는 <https://desktop-qtp7f26.tailf0cb1c.ts.net>이다. 최신 백엔드·실제 E5/모델/DB·세 역할·평가표 저장·TBM 변경본 PPTX를 검증했고 `SafeMate Main Server` 로그인 작업을 적용했다. 기존 매장 DB/독립 TBM 앱 전체 이관은 별도 미완료다. 현재 설정·검증·차이와 증빙은 [주 서버 변경 인계서](PRIMARY_SERVER_SWITCH_20261119.md)를 먼저 따른다. 아래 날짜별 절은 당시 환경의 기록이며 최신 설정으로 복사하지 않는다.

## 매장 PC · 2026-11-13

매장 서버에서 사용하는 주소는 `$env:USERPROFILE\SafeMate\TeamServer\team-server.json`의 `public_origin`이다. 이전 서버 주소를 즐겨찾기에 저장한 팀원에게는 새 주소를 안내한다. 허용 계정은 같은 파일의 `allowed_logins`에서 확인한다.

MySQL과 Ollama는 루프백에서 실행하고, 팀에는 Tailscale Serve로 게이트웨이만 연결한다. 원래 서버에서 가져올 자료는 백업·검색 원본과 일치 여부를 확인한 뒤 이관한다. 매장 서버의 새 평가표가 생겼으므로 이전 DB 복원은 별도의 빈 DB에서 검증한다.

Windows 로그인 작업 `SafeMate Team Server`는 현재 사용자 일반 권한으로 서버를 확인하거나 시작한다. PC가 꺼지거나 절전 상태에 들어가면 접속이 끊긴다. 운영 시간에는 PC의 전원과 네트워크 연결을 유지한다. 로그인 시작 로그는 비공개 실행 폴더의 `startup.log`에서 확인한다. 수동 실행도 가능하다.

```powershell
$runtimeDir = Join-Path $env:USERPROFILE 'SafeMate\TeamServer'
$paths = Get-Content -Raw -Encoding utf8 (Join-Path $runtimeDir 'runtime-paths.json') | ConvertFrom-Json
Set-Location -LiteralPath $paths.backend_path
& $paths.backend_python -m scripts.start_team_store --runtime-dir $runtimeDir --log
```

새 브랜치 버전은 [팀 운영 절차](TEAM_OPERATIONS.md)에 따라 배포한다.

## 이전 서버 설치 기록 · 2026-11-12

GitHub 최신 브랜치·이슈·PR을 확인했으나 공용 서버 주소나 원격 배포 완료 기록은 찾지 못했다.
분석 담당자가 엘리스 GPU 환경에서 BGE-M3 실험을 수행한 이력이 있다. 팀당 인스턴스 1개 제한을 고려해
추가 인스턴스를 만들지 않으며, 서비스 테스트는 사용자가 선택한 이 PC의 Tailscale 사설 HTTPS 서버를 사용한다.
학교 콘솔에서 현재 계정의 인스턴스 목록이 비어 있음을 확인했지만, 다른 생성자의 인스턴스 부재를 뜻하지 않는다.

## 접속 구조

허용된 계정의 Tailscale 기기 → Tailscale Serve HTTPS 443 → 루프백 게이트웨이 8040 →
빌드된 프론트 / 루프백 API 8000 → MySQL 3307 · E5 · Python Qwen 8001.

- 인터넷 공개용 Funnel은 사용하지 않는다. 공유기 포트 전달이나 공용 방화벽 개방도 하지 않았다.
- 게이트웨이는 루프백 소켓, 정확한 서비스 Host, 명시한 Tailscale 사용자 로그인 값을 검사한다.
- Tailscale이 부여한 사용자 헤더는 로컬 Serve 연결에서만 신뢰한다.
  게이트웨이 실행기는 전달된 X-Forwarded-For를 소켓 주소로 신뢰하지 않는다.
- 변경 요청은 정확한 HTTPS Origin이 필요하며 다른 사이트의 API 요청을 거부한다.
- 프로젝트 접근키는 게이트웨이가 API 요청에 붙인다. 브라우저 번들·쿠키·URL에는 넣지 않는다.
- DB·모델·API·게이트웨이·기존 개발 화면은 모두 127.0.0.1에만 바인딩한다.
- 사용자별 데이터 소유권을 나누는 업무 권한 시스템은 아니다. 허용된 계정은 같은 개발 DB를 사용한다.
  현재는 기존 Tailscale 계정 하나만 허용했다. 다른 팀원 계정의 사용 권한은 아직 추가하지 않았다.

## 이 PC 실행 및 중지

현재 PC의 비공개 실행 폴더에 team-server.json과 기존 private-config.json이 있다.
코드·프론트·분석 폴더는 runtime-paths.json이 가리킨다. 저장소 루트 기준:

```powershell
python backend/scripts/start_local_stack.py --runtime-dir "<비공개 실행 폴더>"
```

해당 PC의 실제 백엔드 Python 환경으로 실행한다. 이 명령은 기존 DB·모델·API를 사용하거나 시작하고,
팀 설정이 있으면 프론트를 다시 빌드하고 게이트웨이를 시작한다. 새 공개 공유를 자동으로 활성화하지 않는다.
이미 실행 중인 프로세스는 그대로 사용하므로 코드 변경 후에는 해당 프로세스의 소유권을 확인하고 재시작한다.

Serve는 사용자가 HTTPS를 승인한 뒤 다음과 같이 구성했다. 기존 다른 Serve 설정이 있다면 먼저 확인한다.

```powershell
tailscale serve status --json
tailscale serve --bg --https=443 http://127.0.0.1:8040
```

Serve 설정은 배경 모드로 유지되지만 PC가 켜져 있고 앱 프로세스도 실행돼야 한다.
Windows 재부팅 후 앱 시작은 위 실행 명령으로 수행한다. 자동 시작 작업 등록은 이번 변경에 포함하지 않는다.
현재 주소는 비공개 설정의 public_origin 또는 tailscale serve status에서 확인한다.
HTTPS 인증서 발급 시 기기 이름은 공개 인증서 기록에 남을 수 있다.

외부 접속을 중지할 때는 이번 HTTPS 공유만 끈다. 다른 Serve 설정을 초기화하지 않는다.

```powershell
tailscale serve --https=443 off
```

## 다른 PC 또는 팀원 연결

1. 접속할 PC에서 Tailscale에 로그인해 같은 사설망에 연결한다.
2. 사설 이름이 해석되지 않으면 해당 기기의 Tailscale DNS 사용 상태를 확인한다.
   이번 서버 PC에서는 꺼져 있어 tailscale set --accept-dns=true로 연결했다.
3. 같은 소유자 계정의 기기는 현재 허용 목록을 사용한다. 다른 계정은 소유자가 사설망 참여를 허용하고
   비공개 team-server.json의 allowed_logins에도 정확한 로그인 값을 추가한 후 게이트웨이를 재시작한다.
4. 해당 PC의 브라우저에서 public_origin을 열어 /ready, 검색·초안·저장·다운로드를 확인한다.

팀원 초대 발송·새 계정 권한 부여는 자동으로 하지 않았다. 현재 검증은 서버 PC에서 실제 HTTPS 주소를
이용한 것이며 다른 물리 PC에서의 최종 접속 시험은 남아 있다.

## 설정 예시

[team-server.example.json](team-server.example.json)을 비공개 실행 폴더에 team-server.json으로 준비한다.
private-config.json은 기존 api_key를 보관하며 Git에 넣지 않는다. allowed_logins에는 실제 허용 계정만 넣는다.
Tailscale 없이 공개 인터넷에서 접근하게 설정하거나 API 포트를 직접 노출하는 용도의 게이트웨이가 아니다.

게이트웨이만 별도로 실행할 때:

```powershell
python -m scripts.team_gateway --config "<비공개 실행 폴더>/team-server.json"
```

## 이번 실제 검증

### 팀 출력물 테스트 순서

Tailscale에 연결하고 허용된 계정으로 서비스 주소를 연다. 작업 입력 → E5 검색 → 참고 근거 선택 →
로컬 Qwen 초안 생성 → 현재 조치·대책·위험성 수준 검토 → 저장 → Excel/CSV 다운로드 순서다.
TBM 화면에서는 저장된 평가표 버전을 선택하고 당일 작업조건을 확인한 뒤 교육자료 문구를 검토해 PPTX를 출력한다.
팀원 계정은 아직 자동으로 허용하지 않았으므로 계정 등록과 다른 PC의 실제 접속 확인을 먼저 진행해야 한다.
이후 검색 근거 적합성, 생성 문구, 저장·수정 이력과 출력 양식의 누락·배열을 검토한다.

### 비용 범위 — 2026-11-12 확인

이번 작업은 기존 PC와 무료로 표시된 Tailscale 계정을 사용했다. 유료 플랜 변경·결제·새 클라우드 임대는 하지 않았다.
E5·Qwen·MySQL은 이 PC에서 실행하므로 이번 구성에 외부 유료 AI API 호출료나 클라우드 서버 임대료는 없다.
PC 전기와 기존 인터넷은 사용한다. Tailscale 요금·무료 범위는 계정과 향후 변경에 따라 확인해야 하며,
공식 Personal 플랜은 확인일 기준 최대 6명까지 무료로 안내한다. [공식 요금](https://tailscale.com/pricing)

### 검증 기록

- 백엔드 전체 790개 통과 / Windows 심볼릭 링크 권한 조건 2개 생략.
- 신규 게이트웨이 시험 17개: 허용 계정·Host·Origin, 비로컬 소켓 거부, 서버 키 주입,
  요청 크기 제한, 내부 오류 비노출, SPA 새로고침과 파일 다운로드.
- 실제 HTTPS 인증서 검증을 유지한 HTTP 요청에서 MySQL·E5·준비 상태 응답 확인.
- 실제 Chrome으로 사설 HTTPS 주소에서 E5 검색 → 로컬 Qwen 초안 → 검토·저장 → 버전2 수정 →
  재접속·수정 이력·원래 인용 조회 → XLSX·CSV → TBM 대화 입력 선택·PPTX까지 통과.
- 사용자가 제공한 비식별 재구성 2,608행/2,501문서 자료와 개발용 입력으로 수행했다.
  검색 관련성·전문가 안전성·현장 효과 검증이나 상시 운영 배포 검증은 아니다.
- 게이트웨이를 종료한 뒤 기존 실행기 하나로 다시 시작하고 HTTPS 준비 상태가 회복되는 것을 확인했다.
- Serve 상태에 인터넷 공개 Funnel 설정이 없고 내부 포트가 루프백에만 열렸음을 확인했다.
- 실제 계정·주소·인증 정보와 시험 출력물은 로컬 비공개 설정 및 output에 보관하고 Git에 넣지 않았다.

공식 참고: [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve),
[팀 개발 서버 공유](https://tailscale.com/docs/use-cases/application-testing/share-local-dev-server-with-team).

서버 연결 진단과 비공개 DB 백업·검증은 [팀 서버 운영 도구](TEAM_OPERATIONS.md)를 따른다.
