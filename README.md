# SafeMate 프론트엔드

## 2026-11-18 새 TBM의 React 내부 통합

최신 `integration/safemate-ui-1111`을 받은 뒤 기존 개발 서버를 한 번 종료하고 다시 실행하세요.

```sh
git pull --ff-only origin integration/safemate-ui-1111
npm run dev
```

**TBM 자료 생성 → `/tbm`은 이제 로컬 React 화면입니다. 주소창이 팀 서버로 바뀌지 않습니다.** iframe이나 외부 HTML을 불러오는 방식도 아닙니다.

### 다경님 화면 수정 위치

- `src/pages/TbmReferencePage.jsx`: 화면 구조·문구·입력 항목(JSX).
- `src/styles/tbm-reference.css`: TBM 안에서만 적용하는 스타일. 저장하면 Vite가 즉시 반영합니다.
- `src/tbm/reference-controller.mjs`: 질문·검색·검토·저장·버전·목록·PPTX 연결. 기존 검증된 동작을 React 마운트 내부로 이식했고, 화면을 떠날 때 요청·타이머·이벤트를 정리합니다.
- `tbm-dev-proxy.mjs`: 서버 측 TBM API 프록시. 화면 이동 코드는 제거했습니다.

별도 TBM 브랜치의 `tbm/frontend`를 수정할 필요 없이 **이 프론트 브랜치에서 수정**합니다. 기존 TBM 화면은 `/tbm-classic`에 남겨 두었습니다.

### API와 로컬 화면의 구분

기본 TBM API는 기존 팀 서버를 사용합니다. Tailscale 및 기존 팀 접근 권한이 필요하며, 생성·저장 자료는 해당 서버에 남습니다. 브라우저는 같은 로컬 주소의 `/tbm/api/*`만 호출하고, Vite가 API 요청만 팀 서버로 전달합니다. 메인 로그인 토큰·쿠키·프로젝트 키·가짜 Tailscale 식별 헤더는 TBM 프록시에서 제거합니다. TBM 자체 세션 토큰은 유지합니다.

서버 PC에서 기존 로컬 TBM API를 사용할 경우 Git에 넣지 않는 `.env.local`에 다음을 설정할 수 있습니다.

```dotenv
TBM_BACKEND_URL=http://127.0.0.1:8040
```

일반 팀원 PC는 이 값을 설정하지 않으면 됩니다. API 서버를 수정한 경우에는 서버 재시작/배포가 필요하지만, **JSX·CSS 화면 수정은 로컬 Vite에서 바로 확인**됩니다. 기존 위험성평가·로그인 API 설정은 유지하며 최초 로그인에 필요한 기존 백엔드는 실행돼 있어야 합니다. 모델·DB를 각자 새로 설치할 필요는 없습니다.

운영 게이트웨이는 React 빌드의 `safemate-tbm-ui` 마커가 있을 때 `/tbm`과 `/tbm/`을 기존 React 앱으로 제공하고 `/tbm/api/*`는 기존 TBM API로 연결해야 합니다. 대응 변경은 `fix/tbm-context-generation-1117`의 `tbm/backend/tbm_reference_mvp/integration.py`에 있습니다. 예전 리다이렉트 게이트웨이와 새 빌드를 섞어 배포하지 마세요.

검증: `node --test tests/*.test.mjs`, `npm run build`. 브라우저 회귀는 `tests/tbm-react-ui.cjs`(실제 Vite·합성 TBM 응답), `tests/tbm-react-live.cjs`(명시적인 격리 시험 DB와 기존 로컬 모델)로 구분합니다. 비공개 로그인 파일은 환경변수 경로로만 전달하며 Git에 포함하지 않습니다.

## 매장에서 이어서 개발하기

매장 PC의 브라우저에서 로그인 없이 작업조건 입력, E5 검색, AI 초안 검토, 평가표 저장, Excel·CSV·교육용 PPTX 출력을 진행합니다. 두 브랜치와 DB·모델을 새 PC에 준비하거나 기존 설치를 시작하는 절차는 [매장 실행 안내](https://github.com/kiminiai/industrail-safety-ai/blob/integration/safemate-handoff-1111/backend/docs/STORE_QUICKSTART.md)에 있습니다. API 주소와 프로젝트 키는 프론트 서버 프로세스가 관리합니다.

설치 전에 실제 화면과 출력물을 확인하려면 [합성 시연 자료](https://github.com/kiminiai/industrail-safety-ai/blob/integration/safemate-handoff-1111/backend/docs/safemate-store-demo.zip)를 내려받고 압축을 풀어 `index.html`을 엽니다.

**2026-11-11 통합본 실행**

이 브랜치는 첫 접속과 새로고침 때 API 준비 상태를 확인하고 홈 또는 요청한 화면을 엽니다. 백엔드의 로컬 실행 스크립트가 프론트 서버 프로세스에 `BACKEND_API_KEY`와 `BACKEND_URL`을 전달합니다. 독립 실행 시에도 같은 두 값을 서버 환경에 설정한 뒤 `npm ci`, `npm run dev`를 실행하세요. `npm run build` 후 `npm run preview`로도 사용할 수 있습니다. 서비스 1차 검색 모델은 E5 Dense-B입니다.

아래는 초기 화면 기획 기록입니다. 최신 연결·검증·출력 절차는 [통합 인계서](https://github.com/kiminiai/industrail-safety-ai/blob/integration/safemate-handoff-1111/backend/docs/INTEGRATION_HANDOFF_20261111.md)를 따릅니다.

## 1. 프로젝트 개요

### 1-1. 프로젝트 목적

NeuroFlow의 산업 안전 관리 서비스인 SafeFlow의 프론트엔드를 개발한다.

현재 단계에서는 백엔드 API 및 데이터 분석 기능이 완성되기 전이므로, 먼저 화면 레이아웃과 페이지 구조를 구현하여 서비스의 전체적인 UI와 사용자 흐름을 확인하는 것을 목표로 한다.

### 1-2. 개발 방향

- 프론트엔드 화면 및 페이지 레이아웃 우선 구현
- 공통 컴포넌트를 분리하여 재사용성 확보
- React Router를 이용한 페이지 이동 구조 구성
- Mock 데이터를 활용한 주요 기능 및 화면 테스트
- 관리자와 실무자 역할에 따른 화면 및 기능 구분
- sessionStorage와 localStorage를 활용한 임시 데이터 관리
- 추후 FastAPI 백엔드 및 데이터 분석 결과와 연동할 수 있도록 구조 설계
- 데스크톱 브라우저에서도 모바일 앱 형태의 세로형 화면 확인

---

## 2. 개발 환경

| 구분 | 기술 | 용도 |
|---|---|---|
| 언어 | JavaScript | 프론트엔드 개발 |
| 라이브러리 | React | UI 구성 |
| 개발 서버 | Vite | 프로젝트 실행 |
| 라우팅 | React Router DOM | 페이지 이동 |
| 아이콘 | Lucide React | 아이콘 사용 |
| 스타일 | CSS | 화면 디자인 |
| 데이터 저장 | sessionStorage / localStorage | 임시 로그인 정보 및 데이터 저장 |
| 개발 도구 | PyCharm | 코드 작성 및 관리 |
| 형상 관리 | Git / GitHub | 코드 버전 관리 |

---

## 3. 폴더 및 파일별 역할

| 구분 | 역할 |
|---|---|
| components/common | 버튼, 입력창, 모달, 토스트 등 공통 UI |
| components/layout | Header, Sidebar 등 전체 레이아웃 |
| pages | 서비스의 개별 페이지 |
| mocks | 백엔드 연동 전 테스트용 임시 데이터 |
| services | 백엔드 API 통신 코드 |
| styles | 공통 및 페이지별 CSS |
| utils | 공통으로 사용하는 보조 함수 |
| main.jsx | React 애플리케이션 시작점 |
| App.jsx | 페이지 경로 및 화면 연결 |
| index.html | React 화면이 표시될 HTML 기본 파일 |
| package.json | 프로젝트 라이브러리 및 실행 명령어 관리 |
| vite.config.js | Vite 개발 서버 설정 |

---

## 4. 주요 페이지 및 화면 구성

| 페이지 | URL | 기능 |
|---|---|---|
| LoginPage | `/` | 로그인 및 사용자 역할 구분 |
| HomePage | `/homepage` | 서비스 메인 화면 |
| TaskInputPage | `/assessment/new` | 작업정보 입력 및 위험요인 추천 |
| AssessmentDraftPage | `/assessment/draft` | 선택한 위험요인 확인 및 위험성 평가 초안 작성 |
| AssessmentListPage | `/assessments` | 위험성 평가표 목록 조회 및 관리 |
| TBMPage | `/settings` | 서비스 설정 |

공통 레이아웃인 `AppLayout`에 Header와 Sidebar를 배치하고, URL에 따라 각 페이지를 표시하는 구조이다.

로그인하지 않은 사용자가 서비스 내부 페이지에 접근하면 로그인 페이지(`/`)로 이동하도록 구성한다.

### 4-1. 로그인 및 사용자 권한 관리

- 관리자와 실무자 계정을 구분하여 로그인 기능 구현
- `.env` 파일에 설정한 계정 정보를 이용한 임시 로그인 인증
- 로그인 성공 시 사용자 역할(`admin` 또는 `worker`)을 `sessionStorage`에 저장
- 저장된 사용자 역할을 기준으로 화면 및 기능 구분
- 로그아웃 시 세션 정보 초기화

현재 로그인 기능은 프론트엔드 테스트를 위한 임시 인증 방식이며, 추후 백엔드 인증 API와 연동할 예정이다.

### 4-2. 위험성 평가 작성 흐름

현재 구현 중인 위험성 평가 작성 과정은 다음과 같다.

1. 사용자가 작업명, 작업장소 및 작업 내용을 자연어로 입력한다.
2. 입력 내용을 바탕으로 관련 위험요인을 추천한다.
3. 추천된 위험요인 중 평가에 포함할 항목을 선택한다.
4. 선택한 위험요인을 다음 페이지로 전달한다.
5. 위험성 평가 초안 작성 페이지에서 전달받은 항목을 확인한다.
6. 위험성 평가 내용을 작성하고 저장하는 기능으로 확장할 예정이다.

※ 현재 위험요인 추천 및 응답은 Mock 데이터를 활용한 임시 기능이며, 실제 AI 분석 및 백엔드 API는 추후 연동할 예정이다.

### 4-3. 위험성 평가표 목록 관리

작성된 위험성 평가표를 목록 형태로 조회하고 관리하는 페이지이다.

**주요 기능**

- localStorage에 저장된 평가표 목록 조회
- 작업명 검색
- 작성 기간별 필터링
  - 전체
  - 최근 1개월
  - 최근 3개월
- 평가 상태별 필터링
  - 전체
  - 완료
  - 미완료
- 작성일 기준 최신순 정렬
- 페이지네이션을 통한 목록 표시 (페이지당 5개)
- 평가표 선택 시 상세 수정 화면으로 이동
- 완료된 평가표 CSV 파일 다운로드

**사용자 역할별 기능 구분**

| 기능 | 관리자 | 실무자 |
|---|---|---|
| 평가표 목록 조회 | O | O |
| 작업명 검색 | O | O |
| 기간 및 상태 필터링 | O | O |
| 평가표 상세 화면 이동 | O | O |
| 미완료 평가표 작성 알림 | O | X |
| 완료 평가표 CSV 다운로드 | O | O |

관리자는 미완료 상태의 평가표에 대해 실무자에게 작성 알림을 보낼 수 있다. 완료된 평가표는 CSV 파일로 다운로드할 수 있다.

### 4-4. 알림 기능

Header에 배치된 알림 아이콘을 통해 사용자에게 전달된 알림을 확인할 수 있도록 구성한다.

**주요 기능**

- Header의 알림 아이콘을 통한 알림 모달 표시
- 사용자 역할에 따른 알림 구분
- 관리자가 실무자에게 미완료 평가표 작성 알림 전송
- 알림 생성일 기준 최신순 표시
- 알림 확인 시 읽음 상태 변경

현재 알림 데이터는 `localStorage`에 저장하여 테스트하고 있으며, 추후 실제 사용자 간 알림 전달을 위해 백엔드와 연동할 예정이다.

### 4-5. 공통 레이아웃 및 컴포넌트

**공통 레이아웃**

- `AppLayout`: 전체 페이지의 공통 레이아웃
- `Header`: 상단 공통 영역 및 알림 기능
- `Sidebar`: 메뉴 및 페이지 이동 영역

**공통 컴포넌트**

- `Button`: 공통 버튼
- `Input`: 공통 입력창
- `Modal`: 모달 창
- `Toast`: 사용자 안내 메시지

공통 UI를 별도 컴포넌트로 분리하여 여러 페이지에서 재사용할 수 있도록 구성한다.

---

## 5. 데이터 및 상태 관리

현재는 백엔드 연동 전 단계이므로 브라우저 저장소를 활용하여 임시 데이터를 관리한다.

| 구분 | 저장 위치 | 용도 |
|---|---|---|
| 사용자 역할 | sessionStorage | 로그인 사용자 역할 관리 |
| 위험성 평가표 | localStorage | 평가표 목록 및 작성 내용 저장 |
| 알림 | localStorage | 알림 목록 및 읽음 상태 관리 |
| 위험요인 추천 | Mock 데이터 | 위험요인 추천 화면 테스트 |

### 5-1. sessionStorage

로그인한 사용자의 역할을 브라우저 세션 동안 유지하기 위해 사용한다.

```javascript
// 로그인 성공 시 사용자 역할 저장
sessionStorage.setItem("userRole", "admin");

// 사용자 역할 조회
const userRole = sessionStorage.getItem("userRole");

// 로그아웃 시 세션 초기화
sessionStorage.clear();
```

### 5-2. localStorage

위험성 평가표 및 알림 데이터를 브라우저에 저장하여 페이지를 새로고침해도 데이터가 유지되도록 한다.

```javascript
// 평가표 데이터 저장
localStorage.setItem(
  "assessments",
  JSON.stringify(assessments)
);

// 평가표 데이터 조회
const assessments = JSON.parse(
  localStorage.getItem("assessments") || "[]"
);
```

※ 현재 저장 방식은 동일한 브라우저 및 출처에서만 데이터를 공유할 수 있는 임시 방식이다. 실제 서비스에서는 백엔드 API 및 데이터베이스를 통해 데이터를 관리할 예정이다.

---

## 6. 개발 환경 설정 및 실행

**① Node.js 및 npm 설치 확인**

```bash
node -v
npm -v
```

**② 프로젝트 폴더에서 라이브러리 설치**

```bash
npm install
```

**③ 개발 서버 실행**

```bash
npm run dev
```

**④ 브라우저 접속**

```text
http://localhost:8000/
```

### Vite 포트 설정

`vite.config.js`에서 개발 서버 포트를 8000으로 설정한다.

```javascript
export default defineConfig({
  plugins: [react()],
  server: {
    port: 8000,
  },
});
```

※ FastAPI 백엔드도 8000번 포트를 사용하는 경우 포트 충돌이 발생하므로 한쪽의 포트를 변경해야 한다.

---

## 7. 현재 개발 진행 상황

### 7-1. 개발 환경 및 공통 UI

- React 및 Vite 개발 환경 구성
- React Router 기반 페이지 이동 구조 설정
- Header, Sidebar 공통 레이아웃 구성
- Button, Input, Modal, Toast 공통 컴포넌트 구성
- 로그인 페이지 및 메인 페이지 UI 구현
- CSS 파일 분리 및 기본 스타일 설정
- 관리자 및 실무자 역할 구분을 위한 임시 로그인 기능 구현

### 7-2. 위험성 평가 작성 기능

- 작업정보 입력을 위한 채팅형 UI 구현
- 사용자 입력 메시지 및 임시 AI 응답 표시
- Mock 데이터를 활용한 위험요인 추천 카드 구현
- 체크박스를 이용한 위험요인 선택 기능 구현
- 선택한 위험요인 개수 실시간 표시
- 위험요인 미선택 시 다음 단계 버튼 비활성화
- 선택한 위험요인 데이터를 React Router의 `navigate` state로 전달
- `useLocation`을 이용한 페이지 간 데이터 전달 구조 구성
- 위험성 평가 초안 작성 페이지 생성 및 라우팅 연결

### 7-3. 위험성 평가표 목록 및 알림 기능

- localStorage를 활용한 평가표 목록 조회
- 작업명 검색 기능 구현
- 작성 기간 및 평가 상태별 필터링 구현
- 작성일 기준 최신순 정렬 구현
- 페이지네이션 구현 (페이지당 5개)
- 평가표 선택 시 수정 화면으로 이동하는 기능 구현
- 완료된 평가표 CSV 다운로드 기능 구현
- 관리자 전용 미완료 평가표 작성 알림 기능 구현
- Header 알림 아이콘 및 알림 모달 구성
- 사용자 역할에 따른 알림 구분
- 알림 읽음 상태 관리

### 7-4. 향후 작업

- 위험성 평가 초안 작성 페이지 UI 구현 및 세부 항목 구성
- 선택한 위험요인을 활용한 위험성 평가 초안 화면 구현
- 평가표 작성 및 저장 기능 고도화
- 임시 데이터를 활용한 전체 사용자 흐름 테스트
- 데이터 분석 결과 반영 및 실제 위험요인 추천 기능 연결
- FastAPI 백엔드 API 연동
- 실제 데이터베이스 저장 및 조회 기능 구현
- 실제 사용자 인증 및 권한 관리 기능 연동
- 사용자 간 알림 전달 기능 구현

---

## 8. 데이터 및 기능 연동 계획

현재는 프론트엔드 화면과 사용자 흐름을 우선 구현하고 있으며, 실제 데이터 및 AI 기능은 추후 연결할 예정이다.

| 개발 영역 | 현재 상태 | 향후 작업 |
|---|---|---|
| 화면 및 레이아웃 | 구현 진행 중 | UI 개선 및 반응형 대응 |
| 로그인 및 권한 관리 | 프론트엔드 임시 인증 구현 | 백엔드 인증 API 연동 |
| 페이지 이동 | React Router 구성 | 페이지 간 데이터 전달 확장 |
| 위험요인 추천 | Mock 데이터 사용 | 데이터 분석 결과 및 AI 연동 |
| 위험요인 선택 | 프론트엔드 기능 구현 | 실제 평가 데이터와 연결 |
| 위험성 평가 초안 | 페이지 및 라우팅 생성 | 초안 작성 및 저장 기능 구현 |
| 평가표 목록 | 검색, 필터, 정렬, 페이지네이션 구현 | 백엔드 데이터 조회 연동 |
| CSV 다운로드 | 프론트엔드 기능 구현 | 실제 저장 데이터 기반 다운로드 |
| 알림 | localStorage 기반 임시 기능 구현 | 백엔드 알림 API 연동 |
| 백엔드 API | 미연동 | FastAPI 연동 |
| 데이터 저장 | sessionStorage / localStorage 사용 | DB 저장 및 조회 기능 구현 |
