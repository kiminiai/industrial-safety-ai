import {useLocation, useNavigate} from "react-router-dom";
import {Pencil} from "lucide-react";
import "../styles/confirm.css";

function AssessmentConfirmPage() {
    const location = useLocation();
    const navigate = useNavigate();

    const selectedHazards = location.state?.selectedHazards || [];
    const measurements = location.state?.measurements || [];

    // 특정 위험요인 수정하기
    const handleEdit = (index) => {
        navigate("/assessment/draft", {
            state: {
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

        const newAssessment = {
            id: Date.now(),
            workName: "창고 물품 적재 작업",
            createdAt: new Date().toLocaleDateString("ko-KR"),
            status: "완료",
            selectedHazards,
            measurements
        };

        localStorage.setItem(
            "assessments",
            JSON.stringify([...savedAssessments, newAssessment])
        );

        alert("위험성 평가표가 저장되었습니다!");

        navigate("/assessments");
    };

    if (selectedHazards.length === 0) {
        return (
            <div>
                <h2>확인할 평가표가 없습니다.</h2>
                <button onClick={() => navigate("/assessment/new")}>
                    이전 화면으로
                </button>
            </div>
        );
    }

    return (
        <div className="assessment-confirm-page">
            <h2>최종 확인 및 수정</h2>

            <div className="confirm-work-name">
                <span>작업명</span>
                <strong>창고 물품 적재 작업</strong>
            </div>

            <h3>위험요인 ({selectedHazards.length})</h3>

            {selectedHazards.map((hazard, index) => (
                <div className="confirm-hazard-card" key={hazard.id}>
                    <div className="confirm-hazard-header">
                        <div className="confirm-hazard-title">
                            <span className="hazard-number">{index + 1}</span>
                            <strong>{hazard.hazard}</strong>
                        </div>

                        <button
                            type="button"
                            onClick={() => handleEdit(index)}
                            className="edit-button"
                            aria-label="위험요인 수정"
                        >
                            <Pencil size={16}/>
                        </button>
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

            <div className="confirm-actions">
                <button
                    type="button"
                    onClick={() => navigate("/assessment/new")}
                >
                    처음으로
                </button>

                <button type="button" onClick={handleSave}>
                    저장하기
                </button>
            </div>
        </div>
    )
        ;
}

export default AssessmentConfirmPage;
