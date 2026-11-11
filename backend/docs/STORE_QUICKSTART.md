# 매장에서 SafeMate 이어서 사용하기

**바로 시연하려면** [합성 시연 자료 내려받기](safemate-store-demo.zip)에서 **Download raw file**을 누르고 압축을 푼 뒤 `index.html`을 엽니다. 설치 없이 검색 화면, AI 인용 원문, 수정 이력과 실제 Excel·CSV·교육용 PPTX를 볼 수 있습니다. 새 평가표를 작성하거나 개발을 이어갈 때는 아래의 로컬 실행 환경을 준비합니다.

## 서버 제안

| 사용 상황 | 제안 | 확인할 점 |
|---|---|---|
| 지금 매장 PC 한 대에서 개발 또는 시연 | 매장 PC에 MySQL 8.4, E5, Ollama와 화면을 함께 실행합니다. 앱 로그인 없이 해당 PC의 브라우저에서 접속합니다. | 새 장비 구입·클라우드 임대 없이 해당 PC에서 한 건을 직접 생성해 응답시간을 확인합니다. |
| 여러 장소에서 동일한 DB로 팀 시험 | 엘리스클라우드 런박스 M-4(4 vCore, RAM 16 GiB), SSH-Only를 첫 시험 후보로 제안합니다. DB와 모델은 한 서버에 두고 팀원별 SSH 포트 전달로 화면에 접속합니다. | 팀 서버 미배정. CPU 구성에서 한 명의 초안 생성부터 재현한 뒤 동시 요청 대기시간을 측정해 증설을 결정합니다. 기관별 선택 가능 유형과 요금은 배정 시 확인합니다. |

M-4는 공식 목록에 있는 규격입니다. 위 사양은 이 서비스용 제안이고 서버에서 측정한 결과는 아직 없습니다. [엘리스 런박스 사양과 접속 방식](https://help.elice.io/help/docs/elicecloud/ondemand/create-instances) · [엘리스 런박스 운영·과금 안내](https://help.elice.io/help/docs/elicecloud/ondemand/)

## 매장 Windows PC 최초 준비

PowerShell에서 빈 작업 폴더를 열고 진행합니다. 아래 명령은 기기마다 한 번 실행합니다. Git, Python 3.13, Node.js 24, Ollama가 필요합니다. MySQL은 기존 8.4 서버 또는 아래 Docker Compose 중 하나로 준비합니다.

### 1. 코드 받기

```powershell
git clone --branch integration/safemate-handoff-1111 https://github.com/kiminiai/industrail-safety-ai.git backend-repo
git -C backend-repo worktree add --track -b integration/safemate-ui-1111 ../frontend origin/integration/safemate-ui-1111
git -C backend-repo worktree add --detach ../analysis ce3a14b99a5c6aa85190bb3fb8f16226e20ed4e2
Set-Location backend-repo/backend
py -3.13 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
$hf = '.\.venv\Scripts\hf.exe'
& $py -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0
& $py -m pip install -r requirements-e5.txt
npm --prefix ../../frontend ci
```

작업 폴더에 `backend-repo`, `frontend`, `analysis`가 나란히 생깁니다. 이후 명령의 기준 폴더는 `backend-repo/backend`입니다. 이미 받아 둔 두 개발 브랜치를 갱신할 때는 각 폴더에서 `git status`로 작업 중인 파일을 확인한 뒤 `git pull --ff-only`를 사용합니다.

### 2. 이 PC의 설정과 MySQL 준비

```powershell
$cfg = '../../private/store.json'
& $py -m scripts.store init-config --config $cfg
```

`private/store.json`에는 경로·포트·DB 이름을, `private/private-config.json`에는 이 PC의 프로젝트 키·DB 비밀번호를 보관합니다. 기본 배치의 `private` 폴더는 세 Git 체크아웃 바깥에 있습니다. 기존 MySQL을 사용할 때는 전용 DB `safemate_demo`와 그 DB에 접근 가능한 계정을 준비하고 두 파일에 실제 설정을 넣습니다. 초기화를 다시 실행해도 기존 설정과 키를 보존합니다.

**새 Docker MySQL을 사용할 경우** 아래에서 관리자 암호를 직접 정해 보관합니다. 이 프로젝트 전용 Docker 볼륨을 사용하며 MySQL 포트 기본값은 3306입니다.

```powershell
$private = Get-Content ../../private/private-config.json -Raw -Encoding utf8 | ConvertFrom-Json
$env:MYSQL_DATABASE = 'safemate_demo'
$env:MYSQL_USER = 'risk_backend'
$env:MYSQL_PASSWORD = $private.mysql_password
$env:BACKEND_API_KEY = $private.api_key
$rootPassword = Read-Host '새 MySQL 관리자 암호' -AsSecureString
$env:MYSQL_ROOT_PASSWORD = [System.Net.NetworkCredential]::new('', $rootPassword).Password
docker compose -p safemate-store -f compose.yaml up -d --wait mysql
Remove-Item Env:MYSQL_ROOT_PASSWORD
```

### 3. 모델 준비

기존에 검증된 E5 폴더와 Ollama 모델을 갖고 있으면 설정의 경로·모델 이름을 맞춥니다. 처음 설치할 때는 아래 명령으로 **공개 모델**을 내려받습니다. 인터넷은 최초 다운로드에 필요합니다. 모델 파일 목록과 체크섬은 저장소에 포함돼 있습니다.

```powershell
$manifest = Get-Content docs/e5-model-manifest.json -Raw -Encoding utf8 | ConvertFrom-Json
$modelFiles = @($manifest.files.PSObject.Properties.Name)
& $hf download $manifest.model @modelFiles --revision $manifest.revision --local-dir ../../models/e5
if ($LASTEXITCODE -ne 0) { throw 'E5 다운로드 실패' }
Copy-Item docs/e5-model-manifest.json ../../models/e5/backend-model-manifest.json
& $py -c "from app.e5_search import verify_model; verify_model('../../models/e5')"
if ($LASTEXITCODE -ne 0) { throw 'E5 모델 검증 실패' }
$gguf = 'qwen2.5-1.5b-instruct-q4_k_m.gguf'
& $hf download Qwen/Qwen2.5-1.5B-Instruct-GGUF $gguf --local-dir ../../models/qwen
if ($LASTEXITCODE -ne 0) { throw 'Qwen 다운로드 실패' }
if ((Get-FileHash "../../models/qwen/$gguf").Hash -ne '6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e') { throw 'Qwen 모델 검증 실패' }
Copy-Item docs/Modelfile.store ../../models/qwen/Modelfile
ollama create local-qwen2.5-1.5b -f ../../models/qwen/Modelfile
ollama list
```

Ollama가 켜져 있어야 모델을 등록할 수 있습니다. 생성 모델은 로컬 Qwen2.5-1.5B, 검색 모델은 E5 Dense-B입니다. [공개 Qwen 원본](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) · [Ollama GGUF 등록 방법](https://docs.ollama.com/modelfile)

### 4. 합성 DB 준비와 첫 실행

```powershell
& $py -m scripts.store prepare-demo --config $cfg
& $py -m scripts.store start --config $cfg
```

브라우저에서 [매장 PC 화면](http://127.0.0.1:5196)을 엽니다. 실행기는 화면을 빌드하고 E5와 API가 준비될 때까지 기다린 뒤 연결된 주소를 표시합니다. 화면 종료는 실행 창에서 **Ctrl+C**입니다. 기존 MySQL·Ollama와 저장한 평가표는 계속 사용할 수 있습니다. 다음 방문에는 MySQL과 Ollama를 켜고 `start`만 실행합니다.

새 PowerShell에서 연결 상태만 확인할 때는 `backend-repo/backend`에서 다음을 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m scripts.store check --config ../../private/store.json
```

`check`는 DB, 설치된 모델 이름, 화면, API, 실제 검색 파일의 해시를 읽어 확인합니다. 직접 결과를 확인하려면 **작성 시작 → 작업조건 입력 → 위험요인 검색 → 근거 선택 → 초안 생성 → 저장 → Excel·CSV** 순서로 진행하고, TBM 화면에서 같은 저장 버전을 골라 PPTX를 내려받습니다.

## 기존 자료 또는 팀 공용 서버로 전환할 때

11월 12일 Windows에서 이미 설치된 MySQL 8.4와 Ollama를 사용해 합성 DB 재준비, 프론트 재빌드, API 시작, Chrome에서 검색·초안·저장·출력, 종료를 확인했습니다. Docker 신규 설치 경로와 매장 실물 PC에서의 최초 설치는 별도 확인 대상입니다.

기존 자료를 사용하려면 `store.json`에서 `data_mode`를 `prepared`로 정하고 대상 DB 이름, `corpus_path`(검증된 JSONL), `source_sha256`(그 DB에 적재된 원본 해시)을 지정합니다. 현재 조치, 평가표, 관찰 기록까지 다른 PC로 옮길 때는 [인계서의 DB 백업·복원 절차](INTEGRATION_HANDOFF_20261111.md#팀-설치와-복원)를 따릅니다. Git으로 이동하는 범위는 코드·문서·합성 시연 자료입니다.

팀 공용 서버를 배정받으면 같은 구성을 그 서버에서 실행합니다. 개발팀의 첫 접속은 제공받은 SSH 연결 명령에 `-L 127.0.0.1:5196:127.0.0.1:5196`을 추가하고 각자의 브라우저에서 로컬 화면 주소를 여는 방식입니다. 매장 직원 여러 명이 상시 접속할 서비스는 별도 운영 배포가 필요합니다. 이번 검증 범위는 단일 PC 개발·시연입니다.
