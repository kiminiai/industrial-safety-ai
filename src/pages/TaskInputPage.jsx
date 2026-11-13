
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  getApi,
  errorMessage,
  capabilities,
} from "../api/connection";

import { newRequestKey } from "../api/risk-api.mjs";
import SiteEditor from "../components/SiteEditor";
import WorkConditionQuestion from "../components/WorkConditionQuestion";

import "../styles/pages.css";

export default function TaskInputPage() {
  const navigate = useNavigate();

  const generation = useRef(null);
  const resultHeading = useRef(null);
  const titleInput = useRef(null);
  const workInput = useRef(null);

  const [sites, setSites] = useState([]);
  const [site, setSite] = useState("");
  const [siteName, setSiteName] = useState("");

  const [title, setTitle] = useState("");
  const [work, setWork] = useState("");
  const [conditions, setConditions] = useState("");
  const [author, setAuthor] = useState("");

  const [results, setResults] = useState(null);
  const [selected, setSelected] = useState([]);
  const [draft, setDraft] = useState(null);
  const [picks, setPicks] = useState([]);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // 현장 목록 불러오기
  useEffect(() => {
    let live = true;

    getApi()
      .listSites({ limit: 100 })
      .then((r) => {
        if (live) {
          setSites(r.items);
          setSite(r.items[0]?.site_id || "");
        }
      })
      .catch((e) => live && setError(errorMessage(e)));

    return () => {
      live = false;
    };
  }, []);

  // 검색 결과가 나타나면 결과 영역으로 이동
  useEffect(() => {
    if (results && resultHeading.current) {
      resultHeading.current.focus({ preventScroll: true });
      resultHeading.current.scrollIntoView({ block: "start" });
    }
  }, [results]);

  // 입력 내용이 변경되면 기존 검색 결과 초기화
  function invalidate() {
    setResults(null);
    setSelected([]);
    setDraft(null);
    setPicks([]);
    generation.current = null;
  }

  // 새 현장 등록
  async function addSite() {
    if (!siteName.trim()) return;

    setBusy(true);
    setError("");

    try {
      const s = await getApi().createSite({
        name: siteName,
      });

      setSites((v) => [s, ...v]);
      setSite(s.site_id);
      setSiteName("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  // 위험요인 검색
  async function search(e) {
    e.preventDefault();

    if (busy) return;

    if (!site) {
      setError("현장을 선택한 뒤 검색해 주세요.");
      return;
    }

    if (!title.trim()) {
      setError("작업명을 입력해 주세요.");
      titleInput.current?.focus();
      return;
    }

    if (!work.trim()) {
      setError(
        "작업 내용을 입력해 주세요. 예: 수동 대차로 물품을 옮기며 경사면을 통과합니다."
      );
      workInput.current?.focus();
      return;
    }

    setBusy(true);
    setError("");

    try {
      const query = [title.trim(), work.trim(), conditions.trim()]
        .filter(Boolean)
        .join("\n");

      const next = capabilities()?.risk_candidates?.enabled
        ? await getApi().searchRiskCandidates({ query })
        : await getApi().search(query, 5);

      if (!Array.isArray(next?.items)) {
        throw new Error(
          "검색 결과 형식을 확인할 수 없습니다. 다시 검색해 주세요."
        );
      }

      setResults(next);
      setSelected([]);
      setDraft(null);
      setPicks([]);
      generation.current = null;
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  // 검색 후보 제외
  async function excludeCandidate(candidateId) {
    if (!results || busy) return;

    setBusy(true);
    setError("");

    try {
      const next = await getApi().excludeRiskCandidates(
        results,
        [candidateId]
      );

      const valid = new Set(
        next.items
          .flatMap((item) => [
            item,
            ...(item.supporting_documents || []),
          ])
          .map((item) => item.evidence.chunk_id)
      );

      setResults(next);
      setSelected((old) => old.filter((id) => valid.has(id)));
      setDraft(null);
      setPicks([]);
      generation.current = null;
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  // 선택한 근거로 AI 초안 생성
  async function generate() {
    setBusy(true);
    setError("");

    try {
      const input = [title, work, conditions]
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

      const signature = JSON.stringify([input, selected]);

      if (generation.current?.signature !== signature) {
        generation.current = {
          signature,
          key: newRequestKey(),
        };
      }

      const d = await getApi().draftFromSelection(
        input,
        refs,
        generation.current.key
      );

      setDraft(d);
      setPicks([]);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  // 선택한 초안 검토 화면으로 이동
  async function edit() {
    setBusy(true);
    setError("");

    try {
      const preview = await getApi().previewAssessment(
        draft.run_id,
        {
          site_id: site,
          title: title.trim(),
          task_name: title.trim(),
          conditions,
          author_name: author.trim() || null,
          selected_candidate_indexes: picks,
        }
      );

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

  // 목록에서 항목 선택/해제
  const toggle = (list, set, id) =>
    set(
      list.includes(id)
        ? list.filter((x) => x !== id)
        : [...list, id]
    );

  // 위험요인 직접 작성
  function startManualDraft() {
    const payload = {
      site_id: site,
      title: title.trim(),
      author_name: author.trim() || null,
      assessment_date: null,
      document_state: "draft",
      tasks: [
        {
          name: title.trim(),
          description: work,
          conditions,
          risk_items: [
            {
              hazard: "",
              measures: [],
            },
          ],
        },
      ],
    };

    navigate("/assessment/draft", {
      state: { payload },
    });
  }

  return (
    <div className="task-input-page">
      {/* 페이지 제목 */}
      <div className="task-input-header">
        <h1 className="page-title">위험요인 탐색</h1>
        <p className="page-description">
          작업 정보를 입력하면 기존 위험성평가 자료를 바탕으로
          관련 위험요인을 탐색합니다.
        </p>
      </div>

      {/* 작업 정보 입력 */}
      <section className="content-card task-input-card">
        <div className="task-section-heading">
          <h2>작업 정보 입력</h2>
          <p>위험성평가를 진행할 작업의 정보를 입력해 주세요.</p>
        </div>

        <form
          onSubmit={search}
          noValidate
          className="api-fields task-input-form"
        >
          <label>
            현장 <span className="required-mark">*</span>
            <select
              aria-label="현장"
              value={site}
              onChange={(e) => setSite(e.target.value)}
              disabled={busy}
            >
              <option value="">현장을 선택하세요</option>
              {sites.map((s) => (
                <option key={s.site_id} value={s.site_id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>

          <div className="task-site-register">
            <label>
              새 현장명
              <input
                value={siteName}
                onChange={(e) => setSiteName(e.target.value)}
                disabled={busy}
                placeholder="등록할 현장명을 입력하세요."
              />
            </label>

            <button
              type="button"
              onClick={addSite}
              disabled={busy || !siteName.trim()}
            >
              현장 등록
            </button>
          </div>

          {sites.some((s) => s.site_id === site) && (
            <SiteEditor
              key={site}
              site={sites.find((s) => s.site_id === site)}
              disabled={busy}
              onSaved={(updated) =>
                setSites((rows) =>
                  rows.map((s) =>
                    s.site_id === updated.site_id ? updated : s
                  )
                )
              }
            />
          )}

          <label>
            작업명 <span className="required-mark">*</span>
            <input
              aria-label="작업명"
              ref={titleInput}
              value={title}
              required
              maxLength={300}
              disabled={busy}
              placeholder="예: 물류창고 물품 운반 작업"
              onChange={(e) => {
                setTitle(e.target.value);
                invalidate();
              }}
            />
          </label>

          <label>
            작성자 이름
            <input
              value={author}
              maxLength={100}
              disabled={busy}
              placeholder="작성자 이름을 입력하세요."
              onChange={(e) => setAuthor(e.target.value)}
            />
          </label>

          <label>
            작업 내용 <span className="required-mark">*</span>
            <textarea
              ref={workInput}
              aria-label="작업 내용"
              value={work}
              required
              maxLength={8000}
              disabled={busy}
              rows={5}
              placeholder="작업 순서와 사용 장비, 작업 방법 등을 구체적으로 입력해 주세요."
              onChange={(e) => {
                setWork(e.target.value);
                invalidate();
              }}
            />
          </label>

          <label>
            확인한 작업조건
            <textarea
              aria-label="확인한 작업조건"
              value={conditions}
              maxLength={1000}
              disabled={busy}
              rows={3}
              placeholder="작업 장소, 주변 환경, 작업 시간 등 확인한 조건을 입력해 주세요."
              onChange={(e) => {
                setConditions(e.target.value);
                invalidate();
              }}
            />
          </label>

          {capabilities()?.clarification?.available && (
            <WorkConditionQuestion
              title={title}
              conditions={conditions}
              disabled={busy}
              onApply={(value) => {
                setConditions(value);
                invalidate();
              }}
            />
          )}

          <div className="task-input-actions">
            <button
              type="submit"
              disabled={busy || !site}
            >
              {busy ? "처리 중…" : "위험요인 검색"}
            </button>

            <button
              type="button"
              className="secondary-action"
              disabled={busy || !site || !title.trim()}
              onClick={startManualDraft}
            >
              위험요인 직접 작성
            </button>
          </div>
        </form>
      </section>

      {/* 오류 메시지 */}
      {error && (
        <p className="api-notice api-error" role="alert">
          {error}
        </p>
      )}

      {/* 위험요인 검색 결과 */}
      {results && (
        <section className="content-card hazard-recommendations task-result-section">
          <div className="task-section-heading">
            <h2 ref={resultHeading} tabIndex={-1}>
              위험요인 검색 결과
            </h2>
            <p>
              검색된 후보 {results.items.length}개 중 위험성평가에
              포함할 근거를 선택해 주세요.
            </p>
          </div>

          <p className="api-notice">
            선택한 근거 {selected.length}/10개
          </p>

          <p className="api-notice">{results.notice}</p>

          {results.review_status === "needs_human_review" && (
            <p className="api-notice">
              추천은 현장 적합성 검토 전입니다. 작업과 맞지 않는
              후보는 제외하고, 필요한 위험요인이 빠졌는지도 확인하세요.
            </p>
          )}

          {results.review_flags?.includes(
            "RAW_POOL_DOMINATED_BY_DUPLICATE_RISKS"
          ) && (
            <p className="api-notice" role="status">
              비슷한 위험요인에 검색 문서가 집중돼 있습니다.
              추천 개수가 현장의 모든 위험을 뜻하지 않습니다.
            </p>
          )}

          {results.review_flags?.includes(
            "FEWER_THAN_FIVE_CANDIDATES"
          ) && results.items.length > 0 && (
            <p className="api-notice">
              현재 검색 범위에서 남은 후보는 {results.items.length}개입니다.
              부족한 위험요인은 작업조건을 보완하거나 직접 작성해 주세요.
            </p>
          )}

          {!!results.selection?.excluded_candidate_ids?.length && (
            <div className="api-actions">
              <p>
                직접 제외한 후보 {results.selection.excluded_candidate_ids.length}개
              </p>
              <button
                type="button"
                disabled={busy}
                onClick={search}
              >
                제외 초기화 후 다시 검색
              </button>
            </div>
          )}

          {!results.items.length && (
            <p role="status">
              {results.selection?.excluded_candidate_ids?.length
                ? "현재 검색 범위에서 남은 후보가 없습니다. 제외를 초기화하거나 작업조건을 바꿔 다시 검색해 주세요."
                : "검색 결과가 없습니다. 작업명과 조건을 바꿔 다시 검색해 주세요."}
            </p>
          )}

          {results.items.map((r, i) => (
            <div
              className="api-candidate-group"
              key={r.candidate_id || r.evidence.chunk_id}
            >
              <label className="hazard-card">
                <input
                  aria-label={`후보 ${i + 1} 대표 근거 선택`}
                  type="checkbox"
                  disabled={
                    busy ||
                    (!selected.includes(r.evidence.chunk_id) &&
                      selected.length >= 10)
                  }
                  checked={selected.includes(r.evidence.chunk_id)}
                  onChange={() => {
                    toggle(selected, setSelected, r.evidence.chunk_id);
                    setDraft(null);
                    setPicks([]);
                  }}
                />

                <div className="hazard-info">
                  <strong>
                    후보 {i + 1} ·{" "}
                    {r.risk_factor ||
                      r.metadata?.risk_factor ||
                      r.evidence.management_id}
                  </strong>

                  {r.review_flags?.includes(
                    "REPRESENTATIVE_CURRENT_MEASURE_MISSING"
                  ) && (
                    <p className="api-notice">
                      대표 사례에 현재 조치가 미기재돼 있습니다.
                      현장의 실제 조치를 직접 확인하세요.
                    </p>
                  )}

                  {r.review_flags?.includes(
                    "REPRESENTATIVE_ADDITIONAL_MEASURE_MISSING"
                  ) && (
                    <p className="api-notice">
                      대표 사례에 추가 대책이 미기재돼 있습니다.
                      대책이 불필요하다는 뜻은 아닙니다.
                    </p>
                  )}

                  {r.supporting_documents && (
                    <p>
                      문서 {r.supporting_documents.length}개 · 원본 행{" "}
                      {r.group_source_count}개 / 대표 문서 {r.document_id}
                    </p>
                  )}

                  <pre className="api-reference">
                    {r.evidence.text}
                  </pre>

                  <small>
                    {r.evidence.source_name} · 관리번호{" "}
                    {(r.source_ids || [r.evidence.management_id]).join(", ")}
                    {" · "}원본 행{" "}
                    {(r.source_records || [
                      { source_row: r.evidence.source_row },
                    ])
                      .map((x) => x.source_row)
                      .join(", ")}
                  </small>
                </div>
              </label>

              {r.supporting_documents?.length > 1 && (
                <details className="api-reference">
                  <summary>
                    보조 문서 {r.supporting_documents.length - 1}개 보기 ·
                    조치는 문서별 확인
                  </summary>

                  {r.supporting_documents
                    .filter((s) => s.document_id !== r.document_id)
                    .map((s) => (
                      <label className="api-support" key={s.document_id}>
                        <input
                          type="checkbox"
                          aria-label={`보조 근거 ${s.document_id}`}
                          disabled={
                            busy ||
                            (!selected.includes(s.evidence.chunk_id) &&
                              selected.length >= 10)
                          }
                          checked={selected.includes(s.evidence.chunk_id)}
                          onChange={() => {
                            toggle(
                              selected,
                              setSelected,
                              s.evidence.chunk_id
                            );
                            setDraft(null);
                            setPicks([]);
                          }}
                        />

                        <div>
                          <strong>{s.document_id}</strong>
                          <pre>{s.evidence.text}</pre>
                          <small>
                            관리번호 {s.source_ids.join(", ")} · 원본 행{" "}
                            {s.source_records
                              .map((x) => x.source_row)
                              .join(", ")}
                          </small>
                        </div>
                      </label>
                    ))}
                </details>
              )}

              {capabilities()?.risk_candidates?.human_exclusion &&
                r.candidate_id && (
                  <button
                    type="button"
                    disabled={busy}
                    aria-label={`후보 ${i + 1} 제외하고 다음 후보 보기`}
                    onClick={() => excludeCandidate(r.candidate_id)}
                  >
                    이 후보 제외하고 다음 후보 보기
                  </button>
                )}
            </div>
          ))}

          <button
            type="button"
            className="gen-button"
            disabled={
              busy ||
              !selected.length ||
              !capabilities()?.model_connected
            }
            onClick={generate}
          >
            선택한 근거로 AI 초안 생성
          </button>

          {!capabilities()?.model_connected && (
            <p className="api-notice">
              서버의 LLM이 연결되어 있지 않습니다. 검색 결과는 유지됩니다.
            </p>
          )}

          {error && generation.current && (
            <button
              type="button"
              onClick={() => {
                generation.current = null;
                setError(
                  "새 생성 요청을 준비했습니다. 생성 버튼을 눌러 주세요."
                );
              }}
              disabled={busy}
            >
              새 생성 요청 준비
            </button>
          )}
        </section>
      )}

      {/* AI 초안에서 위험요인 선택 */}
      {draft && (
        <section className="content-card task-result-section">
          <div className="task-section-heading">
            <h2>초안에서 사용할 위험요인 선택</h2>
            <p>{draft.notice}</p>
          </div>

          {draft.data.candidates.map((c, i) => (
            <label className="hazard-card" key={i}>
              <input
                type="checkbox"
                disabled={busy}
                checked={picks.includes(i)}
                onChange={() => toggle(picks, setPicks, i)}
              />

              <div className="hazard-info">
                <strong>{c.hazard}</strong>
                <p>
                  제안 대책:{" "}
                  {c.proposed_reduction_measures.join(" / ") || "없음"}
                </p>
                <small>
                  근거: {c.citation_chunk_ids.join(", ")}
                </small>
              </div>
            </label>
          ))}

          {!draft.data.candidates.length && (
            <p>
              근거에 맞는 초안 후보가 없습니다. 참고자료를 다시 선택해 주세요.
            </p>
          )}

          <button
            type="button"
            className="gen-button"
            onClick={edit}
            disabled={busy || !picks.length}
          >
            선택한 초안 검토·작성
          </button>
        </section>
      )}
    </div>
  );
}
