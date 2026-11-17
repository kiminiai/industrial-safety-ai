import {useEffect, useRef, useState} from "react";
import {useNavigate} from "react-router-dom";

import {
    getApi,
    errorMessage,
    capabilities,
} from "../api/connection";

import {newRequestKey} from "../api/risk-api.mjs";
import SiteEditor from "../components/SiteEditor";
import {telemetry} from '../telemetry';

import "../styles/pages.css";

export default function TaskInputPage() {
    const navigate = useNavigate();

    const messagesEndRef = useRef(null);
    const generation = useRef(null);

    const [sites, setSites] = useState([]);
    const [site, setSite] = useState("");
    const [siteName, setSiteName] = useState("");
    const [siteOpen, setSiteOpen] = useState(false);

    const [input, setInput] = useState("");
    const [title, setTitle] = useState("");
    const [work, setWork] = useState("");
    const [conditions, setConditions] = useState("");
    const [author, setAuthor] = useState("");

    const [messages, setMessages] = useState([
        {
            id: 1,
            role: "assistant",
            content: `안녕하세요! SafeMate AI입니다. 👋
정확한 위험요인을 탐색할 수 있도록 아래 내용을 입력해 주세요.

1. 작업명
어떤 작업을 수행하는지 간단하게 작성해 주세요.
예) 물류창고 물품 운반 작업

2. 작업 내용
작업 순서와 구체적인 작업 방법을 작성해 주세요.
예) 수동 운반 대차를 이용해 물품을 이동하고 지정된 장소에 적재합니다.

3. 작업조건
위험요인 탐색에 참고할 현장 상황이나 작업 환경을 작성해 주세요.
예) 창고 내부 통로가 좁고, 작업자와 운반 대차가 같은 통로를 이용합니다.`
        },
    ]);

    const [results, setResults] = useState(null);
    const [selected, setSelected] = useState([]);

    const [draft, setDraft] = useState(null);
    const [picks, setPicks] = useState([]);

    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    useEffect(() => {
        telemetry.enter('assessment', 'task_input');
        telemetry.pageEnter('assessment_input');
    }, []);

    // 현장 목록 불러오기
    useEffect(() => {
        let live = true;

        getApi()
            .listSites({limit: 100})
            .then((r) => {
                if (live) {
                    setSites(r.items || []);
                    setSite(r.items?.[0]?.site_id || "");
                }
            })
            .catch((e) => live && setError(errorMessage(e)));

        return () => {
            live = false;
        };
    }, []);

    // 새 메시지가 추가되면 아래로 스크롤
    useEffect(() => {
        messagesEndRef.current?.scrollIntoView({
            behavior: "smooth",
            block: "end",
        });
    }, [messages, results, draft]);

    // 메시지 추가
    function addMessage(role, content) {
        setMessages((prev) => [
            ...prev,
            {
                id: Date.now() + Math.random(),
                role,
                content,
            },
        ]);
    }

    // 입력한 메시지에서 작업 정보 구분
    function parseWorkInfo(text) {
        const lines = text.split("\n");

        function getField(label) {
            const startIndex = lines.findIndex((line) =>
                new RegExp(`^\\s*${label}\\s*[:：]`).test(line)
            );

            if (startIndex === -1) return "";

            const firstLine = lines[startIndex].replace(
                new RegExp(`^\\s*${label}\\s*[:：]\\s*`),
                ""
            );

            const followingLines = [];

            for (
                let i = startIndex + 1;
                i < lines.length;
                i++
            ) {
                if (
                    /^\s*(작업명|작업\s*내용|작업조건)\s*[:：]/.test(
                        lines[i]
                    )
                ) {
                    break;
                }

                followingLines.push(lines[i]);
            }

            return [firstLine, ...followingLines].join("\n").trim();
        }

        const parsedTitle =
            getField("작업명") ||
            lines[0]?.trim() ||
            "위험성평가 작업";

        const parsedWork =
            getField("작업 내용") || text.trim();

        const parsedConditions = getField("작업조건");

        return {
            title: parsedTitle,
            work: parsedWork,
            conditions: parsedConditions,
        };
    }

    // 새 현장 등록
    async function addSite() {
        if (!siteName.trim()) return;

        setBusy(true);
        setError("");

        try {
            const s = await getApi().createSite({
                name: siteName.trim(),
            });

            setSites((prev) => [s, ...prev]);
            setSite(s.site_id);
            setSiteName("");
            setSiteOpen(false);

            addMessage(
                "assistant",
                `새 현장 '${s.name}'이 등록되었습니다.`
            );
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // 위험요인 검색
    async function searchRisk(message) {
        const info = parseWorkInfo(message);

        setTitle(info.title);
        setWork(info.work);
        setConditions(info.conditions);

        setResults(null);
        setSelected([]);
        setDraft(null);
        setPicks([]);
        generation.current = null;

        const query = [
            info.title,
            info.work,
            info.conditions,
        ]
            .filter(Boolean)
            .join("\n");

        const next = capabilities()?.risk_candidates?.enabled
            ? await getApi().searchRiskCandidates({query})
            : await getApi().search(query, 5);

        if (!Array.isArray(next?.items)) {
            throw new Error(
                "검색 결과 형식을 확인할 수 없습니다. 다시 시도해 주세요."
            );
        }

        setResults(next);

        addMessage(
            "assistant",
            next.items.length
                ? `작업 정보를 확인했습니다.

관련 위험요인 ${next.items.length}개를 찾았습니다. 아래 카드에서 위험성평가에 포함할 근거를 선택해 주세요.`
                : "입력하신 작업 정보와 관련된 위험요인을 찾지 못했습니다. 작업 내용을 구체적으로 입력하거나 다시 검색해 주세요."
        );
    }

    // 채팅 메시지 전송
    async function handleSend() {
        const message = input.trim();

        if (!message || busy) return;

        if (!site) {
            setError("먼저 현장을 선택해 주세요.");
            return;
        }

        setInput("");
        setError("");

        addMessage("user", message);

        setBusy(true);

        try {
            telemetry.enter('assessment', 'task_input');
            telemetry.pageEnter('assessment_input');

            telemetry.buttonClick('search_hazards');

            await telemetry.wait(() => searchRisk(message));

            telemetry.advance('assessment', 'hazard_search');
            telemetry.pageEnter('assessment_input');
        } catch (e) {
            setError(errorMessage(e));
            addMessage(
                "assistant",
                "위험요인을 탐색하는 중 문제가 발생했습니다. 잠시 후 다시 시도해 주세요."
            );
        } finally {
            setBusy(false);
        }
    }

    // 위험요인 후보 선택 및 해제
    function toggleSelected(id) {
        setSelected((prev) =>
            prev.includes(id)
                ? prev.filter((x) => x !== id)
                : prev.length < 10
                    ? [...prev, id]
                    : prev
        );

        setDraft(null);
        setPicks([]);
        generation.current = null;
    }

    // 선택한 근거로 AI 초안 생성
    async function generate() {
        if (!results || !selected.length || busy) return;

        setBusy(true);
        setError("");
        telemetry.buttonClick('generate_draft');

        try {
            const inputText = [
                title,
                work,
                conditions,
            ]
                .filter(Boolean)
                .join("\n");

            const refs = [
                ...new Map(
                    results.items
                        .flatMap((x) => [
                            x,
                            ...(x.supporting_documents || []),
                        ])
                        .filter((x) =>
                            selected.includes(x.evidence.chunk_id)
                        )
                        .map((x) => [x.evidence.chunk_id, x])
                ).values(),
            ];

            const signature = JSON.stringify([
                inputText,
                selected,
            ]);

            if (
                generation.current?.signature !== signature
            ) {
                generation.current = {
                    signature,
                    key: newRequestKey(),
                };
            }

            const d = await telemetry.wait(() => getApi().draftFromSelection(
                inputText,
                refs,
                generation.current.key
            ));

            setDraft(d);
            telemetry.advance('assessment', 'draft_review');
            setPicks([]);

            addMessage(
                "assistant",
                d.data.candidates.length
                    ? `선택한 근거를 바탕으로 AI 초안을 생성했습니다.

아래 후보 중 평가표에 포함할 위험요인을 선택해 주세요.`
                    : "선택한 근거에 맞는 초안 후보가 없습니다. 다른 참고 근거를 선택해 주세요."
            );
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // AI 초안에서 위험요인 선택
    function togglePick(index) {
        setPicks((prev) =>
            prev.includes(index)
                ? prev.filter((x) => x !== index)
                : [...prev, index]
        );
    }

    // 선택한 초안 검토 화면으로 이동
    async function handleNext() {
        if (!draft || !picks.length || busy) return;

        setBusy(true);
        setError("");

        telemetry.buttonClick('generate_draft');

        try {
            const preview = await telemetry.wait(() =>
                getApi().previewAssessment(
                    draft.run_id,
                    {
                        site_id: site,
                        title: title.trim(),
                        task_name: title.trim(),
                        conditions,
                        author_name: author.trim() || null,
                        selected_candidate_indexes: picks,
                    }
                )
            );

            telemetry.advance('assessment', 'draft_review');

            navigate("/assessment/draft", {
                state: {
                    payload: preview.payload,
                    review: preview.review,
                },
            });
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // 선택된 현장 정보
    const selectedSite = sites.find(
        (s) => s.site_id === site
    );

    return (
        <div className="chat-page">

            {/* 채팅 헤더 */}
            <header className="chat-header">
                <div className="chat-profile">
                    <div>
                        <h2>SafeMate AI</h2>
                        <p>위험성평가 도우미</p>
                    </div>
                </div>
            </header>

            {/* 현장 선택 */}
            <div className="chat-site-area">
                <button
                    type="button"
                    className="site-toggle"
                    onClick={() => setSiteOpen((prev) => !prev)}
                    aria-expanded={siteOpen}
                    disabled={busy}
                >
                    <span className="site-toggle-info">
                        <strong>작업 현장</strong>
                        <span>
                            {selectedSite?.name || "현장을 선택해 주세요."}
                        </span>
                    </span>

                    <span className="site-toggle-arrow">
                        {siteOpen ? "접기 ▲" : "변경 ▼"}
                    </span>
                </button>

                {siteOpen && (
                    <div className="site-panel">
                        <label>
                            현장 선택

                            <select
                                value={site}
                                onChange={(e) => {
                                    setSite(e.target.value);
                                    setSiteOpen(false);
                                }}
                                disabled={busy}
                            >
                                <option value="">
                                    현장을 선택하세요.
                                </option>

                                {sites.map((s) => (
                                    <option
                                        key={s.site_id}
                                        value={s.site_id}
                                    >
                                        {s.name}
                                    </option>
                                ))}
                            </select>
                        </label>

                        <div className="chat-site-register">
                            <input
                                value={siteName}
                                onChange={(e) => setSiteName(e.target.value)}
                                placeholder="새 현장명"
                                disabled={busy}
                            />

                            <button
                                type="button"
                                onClick={addSite}
                                disabled={busy || !siteName.trim()}
                            >
                                현장 등록
                            </button>
                        </div>

                        {selectedSite && (
                            <SiteEditor
                                key={site}
                                site={selectedSite}
                                disabled={busy}
                                onSaved={(updated) =>
                                    setSites((rows) =>
                                        rows.map((s) =>
                                            s.site_id === updated.site_id
                                                ? updated
                                                : s
                                        )
                                    )
                                }
                            />
                        )}
                    </div>
                )}
            </div>

            {/* 대화 내용 */}
            <div className="chat-messages">

                {messages.map((message) => (
                    <div
                        key={message.id}
                        className={`chat-message ${message.role}`}
                    >
                        {message.content}
                    </div>
                ))}

                {/* 검색된 위험요인 */}
                {results && results.items.length > 0 && (
                    <div className="hazard-recommendations">

                        <div className="hazard-heading">
                            <div>
                                <h3>추천 위험요인</h3>
                                <p className="hazard-guide">
                                    평가표에 포함할 항목을 선택해 주세요.
                                </p>
                            </div>

                            <span className="hazard-limit">
                                최대 5개
                            </span>
                        </div>

                        {results.items.map((r, i) => {
                            const supportingDocs =
                                (r.supporting_documents || []).filter(
                                    (s) => s.document_id !== r.document_id
                                );

                            const isSelected = selected.includes(
                                r.evidence.chunk_id
                            );

                            return (
                                <div
                                    className={`api-candidate-group ${
                                        isSelected ? "is-selected" : ""
                                    }`}
                                    key={
                                        r.candidate_id ||
                                        r.evidence.chunk_id
                                    }
                                >
                                    {/* 위험요인 체크리스트 카드 */}
                                    <label className="hazard-card">
                                        <input
                                            type="checkbox"
                                            checked={isSelected}
                                            disabled={
                                                busy ||
                                                (!isSelected &&
                                                    selected.length >= 10)
                                            }
                                            onChange={() =>
                                                toggleSelected(
                                                    r.evidence.chunk_id
                                                )
                                            }
                                        />

                                        <div className="hazard-info">
                                            <strong>
                                                {r.risk_factor ||
                                                    r.metadata?.risk_factor ||
                                                    r.evidence.management_id ||
                                                    `위험요인 후보 ${i + 1}`}
                                            </strong>

                                            {r.review_flags?.includes(
                                                "REPRESENTATIVE_CURRENT_MEASURE_MISSING"
                                            )}

                                            {r.review_flags?.includes(
                                                "REPRESENTATIVE_ADDITIONAL_MEASURE_MISSING"
                                            )}

                                            <p>{r.evidence.text}</p>

                                            <small>
                                                {r.evidence.source_name}
                                                {" · "}
                                                관리번호 {r.evidence.management_id}
                                            </small>
                                        </div>
                                    </label>

                                    {/* 관련 근거 */}
                                    {supportingDocs.length > 0 && (
                                        <details className="api-reference">
                                            <summary>
                                                <span>
                                                    관련 근거
                                                </span>

                                                <span className="reference-count">
                                                    {supportingDocs.length}건 확인하기
                                                </span>
                                            </summary>

                                            <div className="api-reference-list">
                                                {supportingDocs.map((s, index) => (
                                                    <div
                                                        className="api-support"
                                                        key={
                                                            s.document_id ||
                                                            s.evidence.chunk_id ||
                                                            index
                                                        }
                                                    >
                                                        <strong>
                                                            {s.document_id}
                                                        </strong>

                                                        <p>
                                                            {s.evidence.text}
                                                        </p>
                                                    </div>
                                                ))}
                                            </div>
                                        </details>
                                    )}
                                </div>
                            );
                        })}

                        {/* 선택 개수 */}
                        <div className="hazard-count">
                            <span>선택한 위험요인</span>
                            <strong>{selected.length} / 5개</strong>
                        </div>

                        {/* AI 초안 생성 */}

                        <button
                            type="button"
                            className="gen-button"
                            disabled={
                                busy ||
                                !!draft ||
                                !selected.length ||
                                !capabilities()?.model_connected
                            }
                            onClick={generate}
                        >
                            {busy
                                ? "AI 초안 생성 중..."
                                : draft
                                    ? "AI 초안 생성 완료"
                                    : "선택한 근거로 AI 초안 생성"}
                        </button>


                        {!capabilities()?.model_connected && (
                            <p className="api-notice">
                                서버의 LLM이 연결되어 있지 않습니다.
                            </p>
                        )}
                    </div>
                )}

                {/* AI 초안 후보 */}
                {draft && (
                    <div className="hazard-recommendations">
                        <h3>AI 위험성평가 초안</h3>

                        <p className="hazard-guide">
                            평가표에 포함할 위험요인을 선택해 주세요.
                        </p>

                        {draft.data.candidates.map((c, i) => (
                            <label
                                className="hazard-card"
                                key={i}
                            >
                                <input
                                    type="checkbox"
                                    checked={picks.includes(i)}
                                    disabled={busy}
                                    onChange={() => togglePick(i)}
                                />

                                <div className="hazard-info">
                                    <strong>{c.hazard}</strong>

                                    <p>
                                        추가 위험 감소 대책:{" "}
                                        {c.proposed_reduction_measures?.join(" / ") ||
                                            "제안 대책 없음"}
                                    </p>

                                    <small>
                                        참고 근거:{" "}
                                        {c.citation_chunk_ids?.join(", ") ||
                                            "없음"}
                                    </small>
                                </div>
                            </label>
                        ))}

                        {!draft.data.candidates.length && (
                            <p className="hazard-guide">
                                생성된 초안 후보가 없습니다.
                            </p>
                        )}

                        <div className="hazard-count">
                            <span>선택한 위험요인</span>
                            <strong>{picks.length}개</strong>
                        </div>

                        <button
                            type="button"
                            className="gen-button"
                            disabled={busy || !picks.length}
                            onClick={handleNext}
                        >
                            선택한 위험요인으로 평가표 작성
                        </button>
                    </div>
                )}

                {/* 로딩 메시지 */}
                {busy && (
                    <div className="chat-message assistant chat-loading">
                        <span className="loading-dot"/>
                        처리 중입니다. 잠시만 기다려 주세요.
                    </div>
                )}

                <div ref={messagesEndRef}/>
            </div>

            {/* 오류 메시지 */}
            {error && (
                <p className="api-notice api-error chat-error">
                    {error}
                </p>
            )}

            {/* 메시지 입력 */}
            <div className="chat-input-area">
                <textarea
                    placeholder={`입력 예시
작업명: 물류창고 물품 운반 작업
작업 내용: 수동 운반 대차를 이용해 물품을 운반하고 적재합니다.
작업조건: 창고 내부 통로가 좁으며, 물품 운반 중 다른 작업자와 동선이 겹칠 수 있습니다.`}
                    value={input}
                    disabled={busy}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={(e) => {
                        if (
                            e.key === "Enter" &&
                            !e.shiftKey
                        ) {
                            e.preventDefault();
                            handleSend();
                        }
                    }}
                    rows={3}
                />

                <button
                    type="button"
                    onClick={handleSend}
                    disabled={busy || !input.trim()}
                >
                    전송
                </button>
            </div>

            <p className="chat-guide">
                AI 추천 결과는 참고자료이며 실제 현장 상황을 확인한 후 사용해 주세요.
            </p>
        </div>
    );
}
