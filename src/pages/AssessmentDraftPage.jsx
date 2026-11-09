
import {useLocation, useNavigate} from "react-router-dom";
import {useState} from "react";
import "../styles/draft.css";

function AssessmentDraftPage() {
    const location = useLocation();
    const navigate = useNavigate();

    const selectedHazards = location.state?.selectedHazards || [];
    const assessmentId = location.state?.assessmentId;
    const workName = location.state?.workName;
    const isAdding = location.state?.isAdding || false;

    const [currentIndex, setCurrentIndex] = useState(
        location.state?.currentIndex ?? 0
    );

    const [measurements, setMeasurements] = useState(
        location.state?.measurements ||
        selectedHazards.map(() => ({
            currentMeasures: "",
            additionalMeasures: "",
            riskLevel: ""
        }))
    );

    // 새 위험요인 입력 상태
    const [newHazard, setNewHazard] = useState("");

    // 새 위험요인 추가 모드가 아닌 경우에만 기존 위험요인 확인
    if (!isAdding && selectedHazards.length === 0) {
        return (
            <div>
                <h2>선택된 위험요인이 없습니다.</h2>
                <button onClick={() => navigate("/assessment/new")}>
                    이전 화면으로
                </button>
            </div>
        );
    }

    const currentHazard = selectedHazards[currentIndex];
    const currentMeasurement = measurements[currentIndex] || {
        currentMeasures: "",
        additionalMeasures: "",
        riskLevel: ""
    };

    // 입력값 변경
    const handleChange = (field, value) => {
        setMeasurements((prev) =>
            prev.map((item, index) =>
                index === currentIndex
                    ? {...item, [field]: value}
                    : item
            )
        );
    };

    // 다음 위험요인
    const handleNext = () => {
        if (currentIndex < selectedHazards.length - 1) {
            setCurrentIndex((prev) => prev + 1);
        }
    };

    // 이전 위험요인
    const handlePrevious = () => {
        if (currentIndex > 0) {
            setCurrentIndex((prev) => prev - 1);
        }
    };

    // 확인 페이지로 이동
    const handleConfirm = (hazards = selectedHazards, values = measurements) => {
        navigate("/assessment/confirm", {
            state: {
                assessmentId,
                workName,
                selectedHazards: hazards,
                measurements: values
            }
        });
    };

    // 새 위험요인 추가
    const handleAddHazard = () => {
        if (!newHazard.trim()) {
            alert("위험요인을 입력해 주세요.");
            return;
        }

        const updatedHazards = [
            ...selectedHazards,
            {
                id: Date.now(),
                hazard: newHazard.trim(),
                description: "",
                accident_type: ""
            }
        ];

        const updatedMeasurements = [
            ...measurements,
            {
                currentMeasures: "",
                additionalMeasures: "",
                riskLevel: ""
            }
        ];

        handleConfirm(updatedHazards, updatedMeasurements);
    };

    return (
        <div className="assessment-input-page">
            <h2>
                {isAdding
                    ? "새 위험요인 추가"
                    : "안전보건조치 및 위험성 수준 입력"}
            </h2>

            {/* 새 위험요인 추가 화면 */}
            {isAdding ? (
                <>
                    <div className="assessment-input-group">
                        <label>위험요인</label>
                        <textarea
                            placeholder="추가할 위험요인을 입력하세요."
                            value={newHazard}
                            onChange={(e) => setNewHazard(e.target.value)}
                        />
                    </div>

                    <div className="assessment-navigation">
                        <button
                            type="button"
                            onClick={() => navigate("/assessment/confirm", {
                                state: {
                                    assessmentId,
                                    workName,
                                    selectedHazards,
                                    measurements
                                }
                            })}
                        >
                            취소
                        </button>

                        <button
                            type="button"
                            onClick={handleAddHazard}
                        >
                            위험요인 추가 완료
                        </button>
                    </div>
                </>
            ) : (
                <>
                    <p>
                        {currentIndex + 1} / {selectedHazards.length} 위험요인
                    </p>

                    <div className="assessment-hazard-card">
                        <h3>{currentHazard.hazard}</h3>
                        <p>{currentHazard.description}</p>
                        <span>{currentHazard.accident_type}</span>
                    </div>

                    <div className="assessment-input-group">
                        <label>현재 안전보건조치</label>
                        <textarea
                            placeholder="현재 시행하고 있는 안전조치를 입력하세요."
                            value={currentMeasurement.currentMeasures}
                            onChange={(e) =>
                                handleChange("currentMeasures", e.target.value)
                            }
                        />
                    </div>

                    <div className="assessment-input-group">
                        <label>추가 위험 감소 대책</label>
                        <textarea
                            placeholder="추가로 필요한 안전조치를 입력하세요."
                            value={currentMeasurement.additionalMeasures}
                            onChange={(e) =>
                                handleChange("additionalMeasures", e.target.value)
                            }
                        />
                    </div>

                    <div className="assessment-input-group">
                        <label>위험성 수준</label>

                        <div className="risk-level-options">
                            {["상", "중", "하"].map((level) => (
                                <button
                                    key={level}
                                    type="button"
                                    className={
                                        currentMeasurement.riskLevel === level
                                            ? "selected"
                                            : ""
                                    }
                                    onClick={() =>
                                        handleChange("riskLevel", level)
                                    }
                                >
                                    {level}
                                </button>
                            ))}
                        </div>
                    </div>

                    <div className="assessment-navigation">
                        <button
                            type="button"
                            onClick={handlePrevious}
                            disabled={currentIndex === 0}
                        >
                            이전
                        </button>

                        {currentIndex < selectedHazards.length - 1 ? (
                            <button
                                type="button"
                                onClick={handleNext}
                            >
                                다음 위험요인
                            </button>
                        ) : (
                            <button
                                type="button"
                                onClick={() => handleConfirm()}
                            >
                                다음 단계
                            </button>
                        )}
                    </div>
                </>
            )}
        </div>
    );
}

export default AssessmentDraftPage;
