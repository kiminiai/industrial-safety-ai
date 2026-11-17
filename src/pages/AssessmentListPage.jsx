
import { useEffect, useState } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import {
    Search,
    RotateCcw,
    Download,
    FolderOpen,
    Bell,
} from "lucide-react";

import {
    getApi,
    errorMessage,
    editableAssessment,
    capabilities,
    downloadFile,
} from "../api/connection";

import "../styles/assessment-list.css";
import { telemetry } from "../telemetry";

function AssessmentListPage() {
    const navigate = useNavigate();
    const { state } = useLocation();

    // 로그인 사용자 권한 확인
    const userRole = sessionStorage.getItem("userRole");
    const isAdmin = userRole === "admin";

    // .env 사용자 정보
    const adminId = import.meta.env.VITE_ADMIN_ID;
    const workerId = import.meta.env.VITE_WORKER_ID;

    const [items, setItems] = useState([]);
    const [total, setTotal] = useState(0);

    const [searchTerm, setSearchTerm] = useState("");
    const [status, setStatus] = useState("");
    const [from, setFrom] = useState("");
    const [to, setTo] = useState("");

    const [currentPage, setCurrentPage] = useState(0);

    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");

    const itemsPerPage = 10;
    const totalPages = Math.ceil(total / itemsPerPage);

    // 서버에서 평가표 목록 조회
    useEffect(() => {
        let active = true;

        async function fetchAssessments() {
            setBusy(true);
            setError("");

            try {
                const response = await getApi().listAssessments({
                    q: searchTerm,
                    document_state: status || undefined,
                    date_from: from || undefined,
                    date_to: to || undefined,
                    limit: itemsPerPage,
                    offset: currentPage * itemsPerPage,
                });

                if (active) {
                    setItems(response.items);
                    setTotal(response.total);
                }
            } catch (e) {
                if (active) {
                    setError(errorMessage(e));
                }
            } finally {
                if (active) {
                    setBusy(false);
                }
            }
        }

        fetchAssessments();

        return () => {
            active = false;
        };
    }, [searchTerm, status, from, to, currentPage]);

    // 필터 초기화
    const handleReset = () => {
        setSearchTerm("");
        setStatus("");
        setFrom("");
        setTo("");
        setCurrentPage(0);
    };

    // 평가표 상세 조회 및 수정
    async function handleEditAssessment(item) {
        setBusy(true);
        setError("");

        try {
            const data = await getApi().getAssessment(item.assessment_id);

            navigate("/assessment/draft", {
                state: {
                    payload: editableAssessment(data),
                    assessmentId: data.assessment_id,
                    version: data.version,
                },
            });
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // Excel / CSV 다운로드
    async function handleDownload(item, csv) {
        setBusy(true);
        setError("");

        try {
            telemetry.enter(
                "assessment",
                csv ? "csv" : "excel",
                { resume: true }
            );

            const file = await telemetry.wait(() => (
                csv
                    ? getApi().downloadAssessmentCsv(
                        item.assessment_id,
                        item.version
                    )
                    : getApi().downloadAssessment(
                        item.assessment_id,
                        item.version
                    )
            ));

            downloadFile(file);
            telemetry.finish("assessment", { whole: false });
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // ==================================
    // 관리자 전용: 작성 중인 평가표 알림
    // ==================================
    const handleNotify = (item) => {
        // 관리자만 알림 전송 가능
        if (!isAdmin) {
            alert("관리자만 알림을 보낼 수 있습니다.");
            return;
        }

        // 작성 중인 평가표만 알림 가능
        if (item.document_state !== "draft") {
            alert("작성 중인 평가표에만 알림을 보낼 수 있습니다.");
            return;
        }

        // .env 수신자 정보 확인
        if (!workerId) {
            alert("작업자 계정 정보(VITE_WORKER_ID)를 확인해 주세요.");
            return;
        }

        try {
            const notifications = JSON.parse(
                localStorage.getItem("notifications") || "[]"
            );

            if (!Array.isArray(notifications)) {
                throw new Error("알림 데이터 형식이 올바르지 않습니다.");
            }

            const newNotification = {
                id:
                    typeof crypto !== "undefined" && crypto.randomUUID
                        ? crypto.randomUUID()
                        : `${Date.now()}-${Math.random()}`,

                assessmentId: item.assessment_id,
                title: item.title,
                message: `"${item.title}" 위험성평가표 작성이 필요합니다.`,
                sender: adminId || "admin",
                recipient: workerId,
                createdAt: new Date().toISOString(),
                isRead: false,
            };

            const updatedNotifications = [
                newNotification,
                ...notifications,
            ];

            localStorage.setItem(
                "notifications",
                JSON.stringify(updatedNotifications)
            );

            alert(`${workerId} 작업자에게 알림을 보냈습니다.`);
        } catch (e) {
            console.error("알림 저장 실패:", e);
            alert("알림 전송에 실패했습니다.");
        }
    };

    // 다운로드 기능 활성화 여부
    const excelEnabled = capabilities()?.assessment_excel?.enabled;
    const csvEnabled = capabilities()?.assessment_csv?.enabled;

    // 페이지 번호 변경
    const handlePageChange = (page) => {
        if (page >= 0 && page < totalPages) {
            setCurrentPage(page);
        }
    };

    return (
        <div className="assessment-list-page">

            {/* 페이지 제목 */}
            <div className="assessment-list-header">
                <FolderOpen size={22} />

                <div className="assessment-list-title">
                    <h2>평가표 목록</h2>
                    <p>저장된 평가표 조회</p>
                </div>
            </div>

            {state?.message && (
                <p role="status" className="api-notice">
                    {state.message}
                </p>
            )}

            {/* 검색 및 필터 */}
            <div className="assessment-filter-area">

                <div className="assessment-search">
                    <Search size={18} />

                    <input
                        type="text"
                        placeholder="검색어를 입력하세요"
                        value={searchTerm}
                        onChange={(e) => {
                            setSearchTerm(e.target.value);
                            setCurrentPage(0);
                        }}
                    />
                </div>

                <select
                    value={status}
                    onChange={(e) => {
                        setStatus(e.target.value);
                        setCurrentPage(0);
                    }}
                >
                    <option value="">전체 상태</option>
                    <option value="draft">작성중</option>
                    <option value="saved">저장본</option>
                </select>

                <label className="date-filter">
                    평가일 시작
                    <input
                        type="date"
                        value={from}
                        onChange={(e) => {
                            setFrom(e.target.value);
                            setCurrentPage(0);
                        }}
                    />
                </label>

                <label className="date-filter">
                    평가일 종료
                    <input
                        type="date"
                        value={to}
                        onChange={(e) => {
                            setTo(e.target.value);
                            setCurrentPage(0);
                        }}
                    />
                </label>

                <button
                    type="button"
                    className="filter-reset-button"
                    onClick={handleReset}
                >
                    <RotateCcw size={15} />
                    초기화
                </button>

            </div>

            {/* 오류 및 로딩 */}
            {error && (
                <p role="alert" className="api-notice api-error">
                    {error}
                </p>
            )}

            {busy && (
                <p role="status" className="api-notice">
                    서버 처리 중...
                </p>
            )}

            {/* 평가표 목록 */}
            <div className="assessment-table-wrapper">
                <table className="assessment-table">

                    <thead>
                        <tr>
                            <th>번호</th>
                            <th>버전</th>
                            <th>작업명</th>
                            <th>평가일</th>
                            <th>상태</th>
                            <th>관리</th>

                            {/* 관리자에게만 알림 열 표시 */}
                            {isAdmin && (
                                <th>알림</th>
                            )}

                            <th>파일 다운로드</th>
                        </tr>
                    </thead>

                    <tbody>
                        {items.length > 0 ? (
                            items.map((item, index) => (
                                <tr key={item.assessment_id}>

                                    {/* 번호 */}
                                    <td>
                                        {currentPage * itemsPerPage + index + 1}
                                    </td>

                                    {/* 버전 */}
                                    <td>
                                        <span className="version-number">
                                            v{item.version}
                                        </span>
                                    </td>

                                    {/* 작업명 */}
                                    <td className="work-name-cell">
                                        <button
                                            type="button"
                                            className="work-name-button"
                                            disabled={busy}
                                            onClick={() =>
                                                handleEditAssessment(item)
                                            }
                                        >
                                            {item.title}
                                        </button>
                                    </td>

                                    {/* 평가일 */}
                                    <td>
                                        {item.assessment_date || "미입력"}
                                    </td>

                                    {/* 상태 */}
                                    <td>
                                        <span
                                            className={`status-badge ${
                                                item.document_state === "saved"
                                                    ? "saved"
                                                    : "draft"
                                            }`}
                                        >
                                            {item.document_state === "saved"
                                                ? "저장본"
                                                : "작성중"}
                                        </span>
                                    </td>

                                    {/* 수정 이력 / 현장 검토 */}
                                    <td>
                                        <div className="assessment-manage-links">
                                            <Link
                                                className="history-text-link"
                                                to={`/assessments/${encodeURIComponent(
                                                    item.assessment_id
                                                )}/history`}
                                            >
                                                수정 이력
                                            </Link>

                                            <span className="manage-divider">
                                                |
                                            </span>

                                            <Link
                                                className="review-text-link"
                                                to={`/assessments/${encodeURIComponent(
                                                    item.assessment_id
                                                )}/reviews/${item.version}`}
                                            >
                                                현장 검토
                                            </Link>
                                        </div>
                                    </td>

                                    {/* 관리자 전용 알림 */}
                                    {isAdmin && (
                                        <td>
                                            {item.document_state === "draft" ? (
                                                <button
                                                    type="button"
                                                    className="notify-button"
                                                    disabled={busy}
                                                    onClick={() =>
                                                        handleNotify(item)
                                                    }
                                                >
                                                    <Bell size={14} />
                                                    알림 보내기
                                                </button>
                                            ) : (
                                                <span className="empty-cell">
                                                    -
                                                </span>
                                            )}
                                        </td>
                                    )}

                                    {/* Excel / CSV 다운로드 */}
                                    <td>
                                        <div className="api-actions">

                                            <button
                                                type="button"
                                                className="download-button"
                                                disabled={
                                                    busy ||
                                                    item.document_state !== "saved" ||
                                                    !excelEnabled
                                                }
                                                onClick={() =>
                                                    handleDownload(item, false)
                                                }
                                            >
                                                <Download size={14} />
                                                Excel
                                            </button>

                                            <button
                                                type="button"
                                                className="download-button"
                                                disabled={
                                                    busy ||
                                                    item.document_state !== "saved" ||
                                                    !csvEnabled
                                                }
                                                onClick={() =>
                                                    handleDownload(item, true)
                                                }
                                            >
                                                <Download size={14} />
                                                CSV
                                            </button>

                                        </div>
                                    </td>

                                </tr>
                            ))
                        ) : (
                            !busy && (
                                <tr>
                                    <td
                                        colSpan={isAdmin ? 8 : 7}
                                        className="empty-list"
                                    >
                                        검색 결과가 없습니다.
                                    </td>
                                </tr>
                            )
                        )}
                    </tbody>

                </table>
            </div>

            {/* 페이지네이션 */}
            <div className="assessment-pagination">

                <button
                    type="button"
                    onClick={() => handlePageChange(currentPage - 1)}
                    disabled={busy || currentPage === 0}
                >
                    ‹
                </button>

                {Array.from(
                    { length: totalPages },
                    (_, index) => index
                ).map((page) => (
                    <button
                        key={page}
                        type="button"
                        className={currentPage === page ? "active" : ""}
                        onClick={() => handlePageChange(page)}
                        disabled={busy}
                    >
                        {page + 1}
                    </button>
                ))}

                <button
                    type="button"
                    onClick={() => handlePageChange(currentPage + 1)}
                    disabled={
                        busy ||
                        currentPage >= totalPages - 1 ||
                        totalPages === 0
                    }
                >
                    ›
                </button>

                <span className="total-count">
                    총 {total}건
                </span>

            </div>

        </div>
    );
}

export default AssessmentListPage;
