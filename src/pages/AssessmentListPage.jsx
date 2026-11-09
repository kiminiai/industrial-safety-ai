import { useEffect, useState } from "react";

function AssessmentListPage() {
    const [assessments, setAssessments] = useState([]);

    useEffect(() => {
        const savedAssessments = JSON.parse(
            localStorage.getItem("assessments") || "[]"
        );

        setAssessments(savedAssessments);
    }, []);

    return (
        <div>
            <h2>평가표 목록</h2>

            {assessments.length === 0 ? (
                <p>저장된 평가표가 없습니다.</p>
            ) : (
                assessments.map((assessment) => (
                    <div key={assessment.id}>
                        <h3>{assessment.workName}</h3>
                        <p>작성일: {assessment.createdAt}</p>
                        <p>상태: {assessment.status}</p>
                        <p>
                            위험요인: {assessment.selectedHazards.length}개
                        </p>
                    </div>
                ))
            )}
        </div>
    );
}

export default AssessmentListPage;