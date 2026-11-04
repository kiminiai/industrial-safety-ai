# SafeFlow 프론트엔드 개발 환경 및 구조 정리

## 1. 프로젝트 개요

### 1-1. 프로젝트 목적
NeuroFlow의 산업 안전 관리 서비스인 SafeFlow의 프론트엔드를 개발한다.

현재 단계에서는 백엔드 API 및 데이터 분석 기능이 완성되기 전이므로, 먼저 화면 레이아웃과 페이지 구조를 구현하여 서비스의 전체적인 UI를 확인하는 것을 목표로 한다.

### 1-2. 개발 방향
- 프론트엔드 화면 및 페이지 레이아웃 우선 구현
- 공통 컴포넌트를 분리하여 재사용성 확보
- React Router를 이용한 페이지 이동 구조 구성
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
| 개발 도구 | PyCharm | 코드 작성 및 관리 |
| 형상 관리 | Git / GitHub | 코드 버전 관리 |

## 3. 폴더 및 파일별 역할

| 구분 | 역할 |
|---|---|
| components/common | 버튼, 입력창, 모달 등 공통 UI |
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

## 4. 주요 페이지 및 화면 구성

| 페이지 | URL | 기능 |
|---|---|---|
| HomePage | `/` | 서비스 메인 화면 |
| TaskInputPage | `/assessment/new` | 위험성 평가 작성 |
| AssessmentListPage | `/assessments` | 평가표 목록 조회 |
| SettingsPage | `/settings` | 서비스 설정 |

공통 레이아웃인 `AppLayout`에 Header와 Sidebar를 배치하고, URL에 따라 각 페이지를 표시하는 구조이다.

## 5. 개발 환경 설정 및 실행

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

## 6. 현재 개발 진행 상황

- React 및 Vite 개발 환경 구성
- React Router 기반 페이지 이동 구조 설정
- Header, Sidebar 공통 레이아웃 구성
- Button, Input, Modal, Toast 공통 컴포넌트 구성
- 메인 페이지 UI 구현
- CSS 파일 분리 및 기본 스타일 설정

**향후 작업**
- 위험성 평가 작성 및 목록 페이지 UI 구현
- 임시 데이터를 활용한 화면 테스트
- 데이터 분석 결과 반영
- FastAPI 백엔드 API 연동 및 기능 구현