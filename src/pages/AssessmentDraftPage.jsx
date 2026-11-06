import { useLocation } from "react-router-dom";

function AssessmentDraftPage() {
    const location = useLocation();

    const selectedHazards = location.state?.selectedHazards || [];

    return (
        <div>
            <h2>위험성 평가 초안 작성</h2>

            <h3>선택한 위험요인</h3>

            {selectedHazards.map((haz) => (
                <div key={haz.id}>
                    <strong>{haz.hazard}</strong>
                    <p>{haz.description}</p>
                    <span>{haz.accident_type}</span>
                </div>
            ))}
        </div>
    );
}

export default AssessmentDraftPage;