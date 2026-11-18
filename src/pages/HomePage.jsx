import {useNavigate} from "react-router-dom";
import {ClipboardPenLine, FolderOpen, Presentation} from "lucide-react";
import {capabilities} from "../api/connection";

import Button from "../components/common/Button";

function HomePage() {
    const navigate = useNavigate();
    const c = capabilities();

    return (
        <div>
            <h1 className="page-title">안녕하세요!</h1>

            <p className="page-description">
                SafeMate 산업 안전 관리 서비스입니다.
            </p>
            {/* 백엔드 연결 상태 */}
            <p className="api-notice">
                {c?.storage === "mysql" ? "MySQL 연결" : "시험용 저장소 연결"}
                {" · "}
                {c?.search_connected ? "검색 연결" : "검색 미연결"}
                {" · "}
                {c?.model_connected ? "로컬 모델 설정됨" : "모델 미연결"}
            </p>

            <div className="home-banner">
                <h2>오늘도 안전한 현장을 만들어 보세요.</h2>
                <p>AI 기반 위험성 평가를 시작할 수 있습니다.</p>
            </div>

            {/* 주요 기능 */}
            <div className="home-actions">
                <div className="content-card">
                    <ClipboardPenLine size={25} color="#376eea"/>

                    <h3>위험성 평가 작성</h3>
                    <p>새로운 위험성 평가표를 작성합니다.</p>

                    <Button data-telemetry-target="home_start_assessment" onClick={() => navigate("/assessment/new")}>
                        작성 시작
                    </Button>
                </div>

                <div className="content-card">
                    <FolderOpen size={25} color="#376eea"/>

                    <h3>평가표 목록</h3>
                    <p>기존에 작성한 평가표를 확인합니다.</p>

                    <Button
                        variant="outline"
                        data-telemetry-target="home_open_assessments"
                        onClick={() => navigate("/assessments")}
                    >
                        목록 조회
                    </Button>
                </div>
                <div className="content-card">
                    <Presentation size={25} color="#376eea"/>

                    <h3>TBM 자료 생성</h3>
                    <p>작업 전 안전 미팅(TBM)에 필요한 자료를 생성합니다.</p>

                    <Button
                        variant="outline"
                        data-telemetry-target="home_open_tbm"
                        onClick={() => navigate("/tbm")}
                    >
                        자료 생성
                    </Button>
                </div>
            </div>
        </div>
    );
}

export default HomePage;
