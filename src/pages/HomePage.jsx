
import { useState } from "react";
import { ClipboardPenLine, FolderOpen } from "lucide-react";
import { useNavigate } from "react-router-dom";

import Button from "../components/common/Button";
import Input from "../components/common/Input";
import Modal from "../components/common/Modal";
import Toast from "../components/common/Toast";

function HomePage() {
  const navigate = useNavigate();

  const [search, setSearch] = useState("");
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [toast, setToast] = useState("");

  return (
    <div>
      <h1 className="page-title">안녕하세요!</h1>
      <p className="page-description">
        NeuroFlow 산업 안전 관리 서비스입니다.
      </p>

      <div className="home-banner">
        <h2>오늘도 안전한 현장을 만들어 보세요.</h2>
        <p>AI 기반 위험성 평가를 시작할 수 있습니다.</p>
      </div>

      <div className="home-actions">
        <div className="content-card">
          <ClipboardPenLine size={25} color="#376eea" />
          <h3>위험성 평가 작성</h3>
          <p>새로운 위험성 평가표를 작성합니다.</p>

          <Button
            onClick={() => navigate("/assessment/new")}
          >
            작성 시작
          </Button>
        </div>

        <div className="content-card">
          <FolderOpen size={25} color="#376eea" />
          <h3>평가표 목록</h3>
          <p>기존에 작성한 평가표를 확인합니다.</p>

          <Button
            variant="outline"
            onClick={() => navigate("/assessments")}
          >
            목록 조회
          </Button>
        </div>
      </div>

      <div className="content-card home-test">
        <h3>공통 컴포넌트 테스트</h3>

        <Input
          label="검색 테스트"
          value={search}
          onChange={setSearch}
          placeholder="검색어를 입력하세요."
        />

        <Button onClick={() => setIsModalOpen(true)}>
          모달 열기
        </Button>

        <Button
          variant="outline"
          onClick={() => setToast("테스트 알림입니다.")}
        >
          알림 확인
        </Button>
      </div>

      <Modal
        isOpen={isModalOpen}
        title="테스트 모달"
        onClose={() => setIsModalOpen(false)}
      >
        <p>공통 모달이 정상적으로 작동합니다.</p>

        <Button
          onClick={() => setIsModalOpen(false)}
        >
          확인
        </Button>
      </Modal>

      <Toast
        message={toast}
        type="success"
        onClose={() => setToast("")}
      />
    </div>
  );
}

export default HomePage;
