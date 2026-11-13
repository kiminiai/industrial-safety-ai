
import { useEffect, useState } from "react";
import {
    Search,
    RotateCcw,
    Download,
    FolderOpen
} from "lucide-react";
import { useNavigate, useLocation, Link } from "react-router-dom";
import {
    getApi,
    errorMessage,
    editableAssessment,
    capabilities,
    downloadFile
} from "../api/connection";
import "../styles/assessment-list.css";

export default function AssessmentListPage() {
    const navigate = useNavigate();
    const { state } = useLocation();

    const [items, setItems] = useState([]);
    const [total, setTotal] = useState(0);
    const [page, setPage] = useState(0);

    const [q, setQ] = useState("");
    const [filter, setFilter] = useState("");
    const [from, setFrom] = useState("");
    const [to, setTo] = useState("");

    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");

    // 서버에서 평가표 목록 불러오기
    async function load() {
        setBusy(true);
        setError("");

        try {
            const r = await getApi().listAssessments({
                q,
                document_state: filter || undefined,
                date_from: from || undefined,
                date_to: to || undefined,
                limit: 10,
                offset: page * 10
            });

            setItems(r.items);
            setTotal(r.total);
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // 검색 및 필터 변경 시 목록 갱신
    useEffect(() => {
        let active = true;

        setBusy(true);
        setError("");

        getApi().listAssessments({
            q,
            document_state: filter || undefined,
            date_from: from || undefined,
            date_to: to || undefined,
            limit: 10,
            offset: page * 10
        })
            .then(r => {
                if (active) {
                    setItems(r.items);
                    setTotal(r.total);
                }
            })
            .catch(e => {
                if (active) {
                    setError(errorMessage(e));
                }
            })
            .finally(() => {
                if (active) {
                    setBusy(false);
                }
            });

        return () => {
            active = false;
        };
    }, [page, q, filter, from, to]);

    // 평가표 수정하기
    async function edit(item) {
        setBusy(true);
        setError("");

        try {
            const d = await getApi().getAssessment(item.assessment_id);

            navigate("/assessment/draft", {
                state: {
                    payload: editableAssessment(d),
                    assessmentId: d.assessment_id,
                    version: d.version
                }
            });
        } catch (e) {
            setError(errorMessage(e));
            setBusy(false);
        }
    }

    // 파일 다운로드
    async function download(item, csv) {
        setBusy(true);
        setError("");

        try {
            const file = csv
                ? await getApi().downloadAssessmentCsv(
                    item.assessment_id,
                    item.version
                )
                : await getApi().downloadAssessment(
                    item.assessment_id,
                    item.version
                );

            downloadFile(file);
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // 필터 초기화
    const handleReset = () => {
        setQ("");
        setFilter("");
        setFrom("");
        setTo("");
        setPage(0);
    };

    // 전체 페이지 수
    const totalPages = Math.ceil(total / 10);

    return (
        <div className="assessment-list-page">

            {/* 페이지 제목 */}
            <div className="assessment-list-header">
                <FolderOpen size={22} />
                <h2>평가표 목록</h2>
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
                        aria-label="검색어"
                        placeholder="제목·현장·작업명 검색"
                        value={q}
                        onChange={e => {
                            setQ(e.target.value);
                            setPage(0);
                        }}
                    />
                </div>

                <select
                    aria-label="문서 상태"
                    value={filter}
                    onChange={e => {
                        setFilter(e.target.value);
                        setPage(0);
                    }}
                >
                    <option value="">전체 상태</option>
                    <option value="draft">작성중</option>
                    <option value="saved">저장본</option>
                </select>

                <label className="date-filter">
                    평가 시작일
                    <input
                        type="date"
                        value={from}
                        onChange={e => {
                            setFrom(e.target.value);
                            setPage(0);
                        }}
                    />
                </label>

                <label className="date-filter">
                    평가 종료일
                    <input
                        type="date"
                        value={to}
                        onChange={e => {
                            setTo(e.target.value);
                            setPage(0);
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

            {/* 오류 메시지 */}
            {error && (
                <p role="alert" className="api-notice api-error">
                    {error}
                </p>
            )}

            {busy && (
                <p role="status">서버 처리 중…</p>
            )}

            {/* 평가표 목록 */}
            <div className="assessment-table-wrapper">

                <table className="assessment-table">

                    <thead>
                        <tr>
                            <th>번호</th>
                            <th>평가표</th>
                            <th>평가일</th>
                            <th>상태</th>
                            <th>버전</th>
                            <th>파일 다운로드</th>
                        </tr>
                    </thead>

                    <tbody>
                        {items.length > 0 ? (
                            items.map((a, index) => (
                                <tr key={a.assessment_id}>

                                    <td>
                                        {total - (page * 10 + index)}
                                    </td>

                                    <td className="work-name-cell">
                                        <button
                                            type="button"
                                            className="work-name-button"
                                            disabled={busy}
                                            onClick={() => edit(a)}
                                        >
                                            {a.title}
                                        </button>
                                    </td>

                                    <td>
                                        {a.assessment_date || "미입력"}
                                    </td>

                                    <td>
                                        <span
                                            className={`status-badge ${
                                                a.document_state === "saved"
                                                    ? "completed"
                                                    : "incomplete"
                                            }`}
                                        >
                                            {a.document_state === "saved"
                                                ? "저장본"
                                                : "작성중"}
                                        </span>
                                    </td>

                                    <td>
                                        <div className="revision-actions">
                                            <Link
                                                className="revision-link"
                                                aria-label={a.title + " 수정 이력"}
                                                state={{ title: a.title }}
                                                to={
                                                    "/assessments/" +
                                                    encodeURIComponent(a.assessment_id) +
                                                    "/history"
                                                }
                                            >
                                                버전 {a.version} · 이력
                                            </Link>

                                            <Link
                                                className="revision-link"
                                                aria-label={a.title + " 저장본 현장 검토"}
                                                to={
                                                    "/assessments/" +
                                                    encodeURIComponent(a.assessment_id) +
                                                    "/reviews/" +
                                                    a.version
                                                }
                                            >
                                                현장 검토
                                            </Link>
                                        </div>
                                    </td>

                                    <td>
                                        <div className="api-actions">

                                            <button
                                                type="button"
                                                className="download-button"
                                                disabled={
                                                    busy ||
                                                    a.document_state !== "saved" ||
                                                    !capabilities()?.assessment_excel?.enabled
                                                }
                                                onClick={() => download(a, false)}
                                            >
                                                <Download size={14} />
                                                Excel
                                            </button>

                                            <button
                                                type="button"
                                                className="download-button"
                                                disabled={
                                                    busy ||
                                                    a.document_state !== "saved" ||
                                                    !capabilities()?.assessment_csv?.enabled
                                                }
                                                onClick={() => download(a, true)}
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
                                    <td colSpan={6} className="empty-list">
                                        검색 결과가 없습니다.
                                    </td>
                                </tr>
                            )
                        )}
                    </tbody>

                </table>
            </div>

            {/* 페이지네이션 */}
            {totalPages > 1 && (
                <div className="assessment-pagination">

                    <button
                        type="button"
                        onClick={() => setPage(prev => Math.max(prev - 1, 0))}
                        disabled={busy || page === 0}
                    >
                        ‹
                    </button>

                    {Array.from(
                        { length: totalPages },
                        (_, index) => index
                    ).map(pageNumber => (
                        <button
                            type="button"
                            key={pageNumber}
                            className={page === pageNumber ? "active" : ""}
                            onClick={() => setPage(pageNumber)}
                            disabled={busy}
                        >
                            {pageNumber + 1}
                        </button>
                    ))}

                    <button
                        type="button"
                        onClick={() => setPage(prev =>
                            Math.min(prev + 1, totalPages - 1)
                        )}
                        disabled={busy || page === totalPages - 1}
                    >
                        ›
                    </button>

                </div>
            )}

        </div>
    );
}
