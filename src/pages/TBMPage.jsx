
import { useState } from "react";
import {
  FileText,
  CalendarDays,
  MapPin,
  ClipboardList,
  Plus,
  Trash2,
  Presentation,
  Sparkles,
  ShieldCheck,
} from "lucide-react";

import Button from "../components/common/Button";
import Input from "../components/common/Input";
import Toast from "../components/common/Toast";

import "../styles/TBMPage.css";

// 임시 위험성평가표 데이터
// 추후 백엔드 API로 대체
const assessmentList = [
  {
    id: "assessment-001",
    name: "롤테이너 화물 운반 작업",
    hazards: [
      {
        hazard: "롤테이너 이동 중 작업자 충돌",
        measure:
          "이동 동선을 사전에 확인하고 보행자와 운반 작업자의 동선을 분리한다.",
      },
      {
        hazard: "화물 적재 불량으로 인한 낙하",
        measure:
          "화물의 무게와 크기를 고려하여 적재하고 이동 전 고정 상태를 확인한다.",
      },
    ],
  },
  {
    id: "assessment-002",
    name: "지게차 화물 상하차 작업",
    hazards: [
      {
        hazard: "지게차와 작업자 간 충돌",
        measure:
          "지게차 작업 반경 내 출입을 통제하고 안전거리를 확보한다.",
      },
      {
        hazard: "화물 운반 중 낙하",
        measure:
          "화물의 적재 상태와 포크의 고정 상태를 확인한다.",
      },
    ],
  },
];

function TBMPage() {
  // 기본 작업 정보
  const [workInfo, setWorkInfo] = useState({
    workName: "",
    workPlace: "",
    workDate: new Date().toLocaleDateString("sv-SE"),
    workContent: "",
  });

  // 선택한 위험성평가표
  const [selectedAssessment, setSelectedAssessment] = useState("");

  // 위험요인 및 안전대책
  const [hazards, setHazards] = useState([
    { hazard: "", measure: "" },
  ]);

  // 교육자료 설정
  const [educationInfo, setEducationInfo] = useState({
    target: "현장 근로자",
    slideCount: "5~7장",
    additionalRequest: "",
  });

  // Toast 메시지
  const [toast, setToast] = useState({
    message: "",
    type: "success",
  });

  // 기본 작업 정보 변경
  const handleWorkInfoChange = (name, value) => {
    setWorkInfo((prev) => ({
      ...prev,
      [name]: value,
    }));
  };

  // 교육자료 설정 변경
  const handleEducationChange = (e) => {
    const { name, value } = e.target;

    setEducationInfo((prev) => ({
      ...prev,
      [name]: value,
    }));
  };

  // 기존 위험성평가표 선택
  const handleAssessmentChange = (e) => {
    const id = e.target.value;

    setSelectedAssessment(id);

    const selected = assessmentList.find(
      (item) => item.id === id
    );

    if (selected) {
      setWorkInfo((prev) => ({
        ...prev,
        workName: selected.name,
      }));

      setHazards(
        selected.hazards.map((item) => ({
          hazard: item.hazard,
          measure: item.measure,
        }))
      );
    } else {
      setHazards([{ hazard: "", measure: "" }]);
    }
  };

  // 위험요인 및 안전대책 변경
  const handleHazardChange = (index, field, value) => {
    setHazards((prev) =>
      prev.map((item, i) =>
        i === index
          ? { ...item, [field]: value }
          : item
      )
    );
  };

  // 위험요인 추가
  const addHazard = () => {
    setHazards((prev) => [
      ...prev,
      { hazard: "", measure: "" },
    ]);
  };

  // 위험요인 삭제
  const removeHazard = (index) => {
    setHazards((prev) =>
      prev.filter((_, i) => i !== index)
    );
  };

  // TBM 자료 생성 요청
  const handleSubmit = (e) => {
    e.preventDefault();

    if (!workInfo.workName.trim()) {
      setToast({
        message: "작업명을 입력해 주세요.",
        type: "error",
      });
      return;
    }

    if (!workInfo.workContent.trim()) {
      setToast({
        message: "작업 내용을 입력해 주세요.",
        type: "error",
      });
      return;
    }

    if (
      hazards.some(
        (item) =>
          !item.hazard.trim() || !item.measure.trim()
      )
    ) {
      setToast({
        message: "위험요인과 안전대책을 모두 입력해 주세요.",
        type: "error",
      });
      return;
    }

    // 추후 FastAPI에 전달할 데이터
    const requestData = {
      ...workInfo,
      selectedAssessment,
      hazards,
      ...educationInfo,
    };

    console.log("TBM 자료 생성 요청:", requestData);

    setToast({
      message:
        "입력 정보가 준비되었습니다. 실제 PPT 생성 기능은 추후 연결할 예정입니다.",
      type: "success",
    });
  };

  return (
    <div className="tbm-page">
      {/* 페이지 헤더 */}
      <div className="tbm-header">
        <div>
          <h1>TBM 자료 생성</h1>
          <p>
            작업 정보를 입력하면 AI가 TBM 교육자료를 생성합니다.
          </p>
        </div>
      </div>

      <form className={"tbm-form"} onSubmit={handleSubmit}>
        {/* 1. 기본 작업 정보 */}
        <section className="tbm-card">
          <div className="tbm-section-title">
            <div className="tbm-icon">
              <FileText size={20} />
            </div>

            <div>
              <h2>기본 작업 정보</h2>
              <p>
                TBM 교육의 기본이 되는 작업 정보를 입력해 주세요.
              </p>
            </div>
          </div>

          {/* 작업명 */}
          <Input
            label="작업명"
            value={workInfo.workName}
            onChange={(value) =>
              handleWorkInfoChange("workName", value)
            }
            placeholder="예: 롤테이너 화물 운반 작업"
            required
          />

          {/* 작업 장소 및 일자 */}
          <div className="tbm-form-row">
            <div className="tbm-form-group">
              <label>
                <MapPin size={15} />
                작업 장소
              </label>

              <input
                type="text"
                name="workPlace"
                className="common-input"
                value={workInfo.workPlace}
                onChange={(e) =>
                  handleWorkInfoChange(
                    "workPlace",
                    e.target.value
                  )
                }
                placeholder="예: 물류창고 A구역"
              />
            </div>

            <div className="tbm-form-group">
              <label>
                <CalendarDays size={15} />
                작업 일자
              </label>

              <input
                type="date"
                name="workDate"
                className="common-input"
                value={workInfo.workDate}
                onChange={(e) =>
                  handleWorkInfoChange(
                    "workDate",
                    e.target.value
                  )
                }
              />
            </div>
          </div>

          {/* 작업 내용 */}
          <div className="tbm-form-group">
            <label>
              작업 내용 <span className="required">*</span>
            </label>

            <textarea
              name="workContent"
              value={workInfo.workContent}
              onChange={(e) =>
                handleWorkInfoChange(
                  "workContent",
                  e.target.value
                )
              }
              placeholder="오늘 진행할 작업의 순서와 주요 내용을 입력해 주세요."
              rows={4}
            />
          </div>
        </section>

        {/* 2. 위험요인 및 안전대책 */}
        <section className="tbm-card">
          <div className="tbm-section-title">
            <div className="tbm-icon">
              <ShieldCheck size={20} />
            </div>

            <div>
              <h2>위험요인 및 안전대책</h2>
              <p>
                기존 위험성평가표를 불러오거나 직접 입력할 수 있습니다.
              </p>
            </div>
          </div>

          {/* 기존 위험성평가표 선택 */}
          <div className="tbm-form-group">
            <label>기존 위험성평가표 불러오기</label>

            <select
              value={selectedAssessment}
              onChange={handleAssessmentChange}
            >
              <option value="">위험성평가표 선택</option>

              {assessmentList.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>

            <span className="tbm-help">
              선택한 평가표의 위험요인과 안전대책이 자동으로 입력됩니다.
            </span>
          </div>

          {/* 위험요인 목록 */}
          <div className="tbm-hazard-list">
            {hazards.map((item, index) => (
              <div className="tbm-hazard-item" key={index}>
                <div className="tbm-hazard-header">
                  <span>위험요인 {index + 1}</span>

                  {hazards.length > 1 && (
                    <Button
                      type="button"
                      variant="secondary"
                      className="tbm-delete-btn"
                      onClick={() => removeHazard(index)}
                    >
                      <Trash2 size={15} />
                      삭제
                    </Button>
                  )}
                </div>

                <div className="tbm-form-group">
                  <label>주요 위험요인</label>

                  <textarea
                    value={item.hazard}
                    onChange={(e) =>
                      handleHazardChange(
                        index,
                        "hazard",
                        e.target.value
                      )
                    }
                    placeholder="예: 화물 운반 중 작업자와 충돌할 위험"
                    rows={2}
                  />
                </div>

                <div className="tbm-form-group">
                  <label>안전대책</label>

                  <textarea
                    value={item.measure}
                    onChange={(e) =>
                      handleHazardChange(
                        index,
                        "measure",
                        e.target.value
                      )
                    }
                    placeholder="예: 이동 동선을 분리하고 주변 작업자를 확인"
                    rows={2}
                  />
                </div>
              </div>
            ))}
          </div>

          {/* 위험요인 추가 */}
          <Button
            type="button"
            variant="secondary"
            className="tbm-add-btn"
            onClick={addHazard}
          >
            <Plus size={17} />
            위험요인 추가
          </Button>
        </section>

        {/* 3. 교육자료 설정 */}
        <section className="tbm-card">
          <div className="tbm-section-title">
            <div className="tbm-icon">
              <ClipboardList size={20} />
            </div>

            <div>
              <h2>교육자료 설정</h2>
              <p>
                생성할 TBM 자료의 구성을 설정해 주세요.
              </p>
            </div>
          </div>

          <div className="tbm-form-row">
            {/* 교육 대상 */}
            <div className="tbm-form-group">
              <label>교육 대상</label>

              <select
                name="target"
                value={educationInfo.target}
                onChange={handleEducationChange}
              >
                <option value="현장 근로자">현장 근로자</option>
                <option value="관리감독자">관리감독자</option>
                <option value="전체 작업자">전체 작업자</option>
              </select>
            </div>

            {/* 슬라이드 구성 */}
            <div className="tbm-form-group">
              <label>슬라이드 구성</label>

              <select
                name="slideCount"
                value={educationInfo.slideCount}
                onChange={handleEducationChange}
              >
                <option value="3~5장">3~5장</option>
                <option value="5~7장">5~7장</option>
                <option value="8~10장">8~10장</option>
              </select>
            </div>
          </div>

          {/* 추가 요청사항 */}
          <div className="tbm-form-group">
            <label>추가 요청사항</label>

            <textarea
              name="additionalRequest"
              value={educationInfo.additionalRequest}
              onChange={handleEducationChange}
              placeholder="AI에게 추가로 요청하고 싶은 내용을 입력해 주세요. (선택)"
              rows={3}
            />
          </div>
        </section>

        {/* PPT 생성 */}
        <div className="tbm-submit-area">
          <Button
            type="submit"
            variant="primary"
            className="tbm-submit-btn"
          >
            <Sparkles size={19} />
            TBM PPT 자료 생성
          </Button>

          <p className="tbm-submit-help">
            입력한 작업 정보를 바탕으로 TBM 교육용 PPT를 생성합니다.
          </p>
        </div>
      </form>

      {/* 공통 Toast */}
      <Toast
        message={toast.message}
        type={toast.type}
        onClose={() =>
          setToast({
            message: "",
            type: "success",
          })
        }
      />
    </div>
  );
}

export default TBMPage;
