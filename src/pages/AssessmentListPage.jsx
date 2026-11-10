import {useEffect, useMemo, useState} from "react";
import {
    Search,
    RotateCcw,
    Download,
    Bell,
    FolderOpen
} from "lucide-react";
import "../styles/assessment-list.css";
import {useNavigate} from "react-router-dom";


function AssessmentListPage() {
    const [assessments, setAssessments] = useState([]);
    const [searchTerm, setSearchTerm] = useState("");
    const [period, setPeriod] = useState("all");
    const [status, setStatus] = useState("all");
    const [currentPage, setCurrentPage] = useState(1);
    const [selectedAssessments, setSelectedAssessments] = useState([]);

    const itemsPerPage = 5;

    const navigate = useNavigate();
    const userRole = sessionStorage.getItem("userRole");
    const isAdmin = userRole === "admin";

    // 저장된 평가표 불러오기
    useEffect(() => {
        const savedAssessments = JSON.parse(
            localStorage.getItem("assessments") || "[]"
        );

        setAssessments(savedAssessments);
    }, []);

    // 작성일을 Date 형식으로 변환
    const getCreatedDate = (assessment) => {
        if (assessment.createdAtISO) {
            return new Date(assessment.createdAtISO);
        }

        return new Date(assessment.createdAt);
    };

    // 검색 및 필터링
    const filteredAssessments = useMemo(() => {
        const today = new Date();

        return assessments.filter((assessment) => {
            const matchesSearch = assessment.workName
                ?.toLowerCase()
                .includes(searchTerm.toLowerCase());

            const matchesStatus =
                status === "all" || assessment.status === status;

            const createdDate = getCreatedDate(assessment);
            const diffDays =
                (today - createdDate) / (1000 * 60 * 60 * 24);

            let matchesPeriod = true;

            if (period === "month") {
                matchesPeriod = diffDays <= 30 && diffDays >= 0;
            } else if (period === "threeMonths") {
                matchesPeriod = diffDays <= 90 && diffDays >= 0;
            }

            return (
                matchesSearch &&
                matchesStatus &&
                matchesPeriod
            );
        }).sort((a, b)=>getCreatedDate(b) - getCreatedDate(a))
    }, [assessments, searchTerm, period, status]);

    // 페이지네이션
    const totalPages = Math.ceil(
        filteredAssessments.length / itemsPerPage
    );

    const currentItems = filteredAssessments.slice(
        (currentPage - 1) * itemsPerPage,
        currentPage * itemsPerPage
    );

    // 필터 초기화
    const handleReset = () => {
        setSearchTerm("");
        setPeriod("all");
        setStatus("all");
        setCurrentPage(1);
    };

    // CSV 다운로드
    const handleDownload = (assessment) => {
        const rows = [
            ["작업명", assessment.workName],
            ["작성일자", assessment.createdAt],
            ["상태", assessment.status],
            [],
            ["위험요인", "위험성 수준", "현재 안전조치", "추가 위험 감소 대책"]
        ];

        assessment.selectedHazards.forEach((hazard, index) => {
            const measurement = assessment.measurements[index] || {};

            rows.push([
                hazard.hazard,
                measurement.riskLevel || "미입력",
                measurement.currentMeasures || "미입력",
                measurement.additionalMeasures || "미입력"
            ]);
        });

        const csvContent = rows
            .map((row) =>
                row.map((cell) =>
                    `"${String(cell ?? "").replace(/"/g, '""')}"`
                ).join(",")
            )
            .join("\n");

        // 한글이 깨지지 않도록 BOM 추가
        const blob = new Blob(
            ["\uFEFF" + csvContent],
            {type: "text/csv;charset=utf-8;"}
        );

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = `${assessment.workName}_위험성평가표.csv`;
        link.click();

        URL.revokeObjectURL(url);
    };

    // 미완료 알림
    // 미완료 알림 보내기
    const handleNotify = (assessment) => {

        // 기존 알림 목록 불러오기
        const notifications = JSON.parse(
            localStorage.getItem("notifications") || "[]"
        );

        // 새로운 알림 생성
        const newNotification = {
            id: crypto.randomUUID(),
            assessmentId: assessment.id,
            message: `"${assessment.workName}" 위험성평가표를 작성해 주세요.`,
            createdAt: new Date().toISOString(),
            isRead: false,
            recipient: "worker"
        };

        // 기존 알림에 새로운 알림 추가
        const updatedNotifications = [
            newNotification,
            ...notifications
        ];

        // localStorage 저장
        localStorage.setItem(
            "notifications",
            JSON.stringify(updatedNotifications)
        );

        alert("알림을 보냈습니다.");
    };

    const handleSelectAssessment = (assessmentId) => {
        setSelectedAssessments((prev) =>
            prev.includes(assessmentId)
                ? prev.filter((id) => id !== assessmentId)
                : [...prev, assessmentId]
        );
    };

    // 미완료 평가표 수정하기
    const handleEditAssessment = (assessment) => {
        navigate("/assessment/draft", {
            state: {
                assessmentId: assessment.id,
                selectedHazards: assessment.selectedHazards,
                measurements: assessment.measurements,
                currentIndex: 0,
                workName: assessment.workName,
            }
        });
    };

    // 페이지 변경 시 첫 페이지로 이동
    const handleFilterChange = (setter, value) => {
        setter(value);
        setCurrentPage(1);
    };

    return (
        <div className="assessment-list-page">
            <div className="assessment-list-header">
                <FolderOpen size={22}/>
                <h2>평가표 목록</h2>
            </div>

            {/* 검색 및 필터 */}
            <div className="assessment-filter-area">
                <div className="assessment-search">
                    <Search size={18}/>
                    <input
                        type="text"
                        placeholder="검색어를 입력하세요"
                        value={searchTerm}
                        onChange={(e) =>
                            handleFilterChange(setSearchTerm, e.target.value)
                        }
                    />
                </div>

                <select
                    value={period}
                    onChange={(e) =>
                        handleFilterChange(setPeriod, e.target.value)
                    }
                >
                    <option value="all">전체 기간</option>
                    <option value="month">최근 1개월</option>
                    <option value="threeMonths">최근 3개월</option>
                </select>

                <select
                    value={status}
                    onChange={(e) =>
                        handleFilterChange(setStatus, e.target.value)
                    }
                >
                    <option value="all">전체 상태</option>
                    <option value="완료">완료</option>
                    <option value="미완료">미완료</option>
                </select>

                <button
                    type="button"
                    className="filter-reset-button"
                    onClick={handleReset}
                >
                    <RotateCcw size={15}/>
                    초기화
                </button>
            </div>

            {/* 평가표 목록 */}
            <div className="assessment-table-wrapper">
                <table className="assessment-table">
                    <thead>
                    <tr>
                        <th>번호</th>
                        <th>작업명</th>
                        <th>작성일자</th>
                        <th>상태</th>
                        {isAdmin && <th>미완료 알림</th>}
                        <th>파일 다운로드</th>
                    </tr>
                    </thead>

                    <tbody>
                    {currentItems.length > 0 ? (
                        currentItems.map((assessment, index) => (
                            <tr key={assessment.id}>
                                <td>
                                    {filteredAssessments.length -
                                        ((currentPage - 1) * itemsPerPage + index)}
                                </td>

                                <td className="work-name-cell">
                                    <button
                                        type="button"
                                        className="work-name-button"
                                        onClick={() => handleEditAssessment(assessment)}
                                    >
                                        {assessment.workName}
                                    </button>
                                </td>

                                <td>{assessment.createdAt}</td>

                                <td>
                                    <button
                                        type="button"
                                        className={`status-badge ${
                                            assessment.status === "완료"
                                                ? "completed"
                                                : "incomplete"
                                        }`}
                                        onClick={() => {
                                            if (assessment.status === "미완료") {
                                                handleEditAssessment(assessment);
                                            }
                                        }}
                                        disabled={assessment.status === "완료"}
                                    >
                                        {assessment.status}
                                    </button>
                                </td>

                                {isAdmin && (
                                    <td>
                                        {assessment.status === "미완료" ? (
                                            <button
                                                type="button"
                                                className="notify-button"
                                                onClick={() => handleNotify(assessment)}
                                            >
                                                <Bell size={15}/>
                                                알림 보내기
                                            </button>
                                        ) : (
                                            <span className="empty-cell">-</span>
                                        )}
                                    </td>
                                )}

                                <td>
                                    {assessment.status === "완료" ? (
                                        <button
                                            type="button"
                                            className="download-button"
                                            onClick={() =>
                                                handleDownload(assessment)
                                            }
                                        >
                                            <Download size={15}/>
                                            CSV 다운로드
                                        </button>
                                    ) : (
                                        <span className="empty-cell">-</span>
                                    )}
                                </td>
                            </tr>
                        ))
                    ) : (
                        <tr>
                            <td colSpan={isAdmin ? 6 : 5} className="empty-list">
                                검색 결과가 없습니다.
                            </td>
                        </tr>
                    )}
                    </tbody>
                </table>
            </div>

            {/* 페이지네이션 */}
            {totalPages > 1 && (
                <div className="assessment-pagination">
                    <button
                        type="button"
                        onClick={() =>
                            setCurrentPage((prev) => Math.max(prev - 1, 1))
                        }
                        disabled={currentPage === 1}
                    >
                        ‹
                    </button>

                    {Array.from(
                        {length: totalPages},
                        (_, index) => index + 1
                    ).map((page) => (
                        <button
                            type="button"
                            key={page}
                            className={
                                currentPage === page ? "active" : ""
                            }
                            onClick={() => setCurrentPage(page)}
                        >
                            {page}
                        </button>
                    ))}

                    <button
                        type="button"
                        onClick={() =>
                            setCurrentPage((prev) =>
                                Math.min(prev + 1, totalPages)
                            )
                        }
                        disabled={currentPage === totalPages}
                    >
                        ›
                    </button>
                </div>
            )}
        </div>
    );
}

export default AssessmentListPage;
