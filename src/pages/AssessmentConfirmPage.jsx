import {useLocation, useNavigate} from "react-router-dom";
import {Pencil} from "lucide-react";
import {useState} from "react";
import "../styles/confirm.css";

function AssessmentConfirmPage() {
    const location = useLocation();
    const navigate = useNavigate();

    const [selectedHazards, setSelectedHazards] = useState(
        location.state?.selectedHazards || []
    );

    const [measurements, setMeasurements] = useState(
        location.state?.measurements || []
    );

    const [workName, setWorkName] = useState(
        location.state?.workName || "창고 물품 적재 작업"
    );

    const assessmentId = location.state?.assessmentId;

    // 위험요인 삭제
    const handleDelete = (index) => {
        if (!window.confirm("이 위험요인을 삭제하시겠습니까?")) {
            return;
        }

        setSelectedHazards((prev) =>
            prev.filter((_, i) => i !== index)
        );

        setMeasurements((prev) =>
            prev.filter((_, i) => i !== index)
        );
    };

    // 새로운 위험요인 추가
    const handleAddHazard = () => {
        navigate("/assessment/draft", {
            state: {
                assessmentId,
                workName,
                selectedHazards,
                measurements,
                isAdding: true
            }
        });
    };

    // 특정 위험요인 수정하기
    const handleEdit = (index) => {
        navigate("/assessment/draft", {
            state: {
                assessmentId,
                workName,
                selectedHazards,
                measurements,
                currentIndex: index
            }
        });
    };

    // 최종 평가표 저장하기
    const handleSave = () => {
        const savedAssessments = JSON.parse(
            localStorage.getItem("assessments") || "[]"
        );

        const isCompleted = measurements.every((item) =>
            (item.currentMeasures || "").trim() !== "" &&
            (item.additionalMeasures || "").trim() !== "" &&
            item.riskLevel !== ""
        );

        const updatedAssessment = {
            id: assessmentId || Date.now(),
            workName,
            createdAt: new Date().toLocaleDateString("ko-KR"),
            createdAtISO: new Date().toISOString(),
            status: isCompleted ? "완료" : "미완료",
            selectedHazards,
            measurements
        };

        let newAssessments;

        if (assessmentId) {
            // 기존 평가표 수정
            newAssessments = savedAssessments.map((item) =>
                item.id === assessmentId
                    ? updatedAssessment
                    : item
            );
        } else {
            // 신규 평가표 추가
            newAssessments = [
                ...savedAssessments,
                updatedAssessment
            ];
        }

        localStorage.setItem(
            "assessments",
            JSON.stringify(newAssessments)
        );

        alert(
            isCompleted
                ? "평가표 저장이 완료되었습니다!"
                : "평가표가 미완료 상태로 저장되었습니다."
        );

        navigate("/assessments");
    };

    return (
    <div className="assessment-confirm-page">
        <h2>최종 확인 및 수정</h2>

        {/* 작업명 수정 */}
        <div className="confirm-work-name">
            <span>작업명</span>
            <input
                type="text"
                value={workName}
                onChange={(e) => setWorkName(e.target.value)}
                placeholder="작업명을 입력하세요"
            />
        </div>

        {/* 위험요인 목록 */}
        <h3>위험요인 ({selectedHazards.length})</h3>

        {selectedHazards.map((hazard, index) => (
            <div className="confirm-hazard-card" key={hazard.id}>
                <div className="confirm-hazard-header">
                    <div className="confirm-hazard-title">
                        <span className="hazard-number">
                            {index + 1}
                        </span>
                        <strong>{hazard.hazard}</strong>
                    </div>

                    <div className="hazard-actions">
                        <button
                            type="button"
                            onClick={() => handleEdit(index)}
                            className="edit-button"
                        >
                            <Pencil size={16} />
                        </button>

                        <button
                            type="button"
                            onClick={() => handleDelete(index)}
                            className="delete-button"
                        >
                            ×
                        </button>
                    </div>
                </div>

                <p>
                    위험성 수준:{" "}
                    {measurements[index]?.riskLevel || "미입력"}
                </p>

                <p>
                    현재 안전조치:{" "}
                    {measurements[index]?.currentMeasures || "미입력"}
                </p>

                <p>
                    추가 위험 감소 대책:{" "}
                    {measurements[index]?.additionalMeasures || "미입력"}
                </p>
            </div>
        ))}

        {/* 위험요인 추가 */}
        <button
            type="button"
            className="add-hazard-button"
            onClick={handleAddHazard}
        >
            + 위험요인 추가
        </button>

        {/* 하단 버튼 */}
        <div className="confirm-actions">
            <button
                type="button"
                onClick={() => navigate("/assessment/new")}
            >
                처음으로
            </button>

            <button
                type="button"
                onClick={handleSave}
            >
                저장하기
            </button>
        </div>
    </div>
);
}

export default AssessmentConfirmPage;
