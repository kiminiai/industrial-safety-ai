import {useLocation, useNavigate} from "react-router-dom";
import {useState} from "react";
import "../styles/draft.css"

function AssessmentDraftPage() {
    const location = useLocation();
    const navigate = useNavigate();

    const selectedHazards = location.state?.selectedHazards || [];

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

    // 선택한 위험요인이 없는 경우
    if (selectedHazards.length === 0) {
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
    const currentMeasurement = measurements[currentIndex];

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

    return (
        <div className="assessment-input-page">
            <h2>안전보건조치 및 위험성 수준 입력</h2>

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
                    <button type="button" onClick={handleNext}>
                        다음 위험요인
                    </button>
                ) : (
                    <button
                        type="button"
                        onClick={() => {
                            navigate("/assessment/confirm", {
                                state: {
                                    selectedHazards,
                                    measurements
                                }
                            });
                        }}
                    >
                        다음 단계
                    </button>
                )}
            </div>
        </div>
    );
}

export default AssessmentDraftPage;
