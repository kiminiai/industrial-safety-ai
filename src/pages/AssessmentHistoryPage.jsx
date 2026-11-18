
import { useEffect, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { getApi, errorMessage } from '../api/connection';
import { compareAssessments } from '../utils/assessmentHistory.mjs';
import '../styles/assessment-history.css';

/* =====================================
   공통 표시 함수
===================================== */

function revisionLabel(version) {
    return `저장본 ${version}`;
}

function FieldValue({ value }) {
    if (Array.isArray(value) && value.length > 0) {
        return (
            <ol>
                {value.map((line, index) => (
                    <li key={index}>{line}</li>
                ))}
            </ol>
        );
    }

    if (
        value === null ||
        value === undefined ||
        value === '' ||
        (Array.isArray(value) && value.length === 0)
    ) {
        return <span className="revision-empty">미입력</span>;
    }

    return <span>{String(value)}</span>;
}

/* =====================================
   저장본 비교
===================================== */

function Comparison({ id, before, after }) {
    const [result, setResult] = useState(null);
    const [error, setError] = useState('');
    const [attempt, setAttempt] = useState(0);

    useEffect(() => {
        const controller = new AbortController();
        const api = getApi();

        Promise.all(
            [before, after].map(version =>
                api.revision(id, version, {
                    signal: controller.signal
                })
            )
        )
            .then(([older, newer]) => {
                if (controller.signal.aborted) return;

                if (
                    older.version !== before ||
                    newer.version !== after ||
                    older.assessment_id !== id ||
                    newer.assessment_id !== id
                ) {
                    throw new Error(
                        '선택한 저장본과 서버 응답이 다릅니다. 다시 조회해 주세요.'
                    );
                }

                setResult({
                    changes: compareAssessments(older, newer),
                    title: newer.title
                });
            })
            .catch(reason => {
                if (!controller.signal.aborted) {
                    setError(errorMessage(reason));
                }
            });

        return () => controller.abort();
    }, [id, before, after, attempt]);

    function handleRetry() {
        setError('');
        setResult(null);
        setAttempt(n => n + 1);
    }

    if (error) {
        return (
            <div className="revision-message" role="alert">
                <p>{error}</p>
                <button type="button" onClick={handleRetry}>
                    다시 조회
                </button>
            </div>
        );
    }

    if (!result) {
        return (
            <p className="revision-message" role="status">
                저장본 비교 내용을 불러오는 중…
            </p>
        );
    }

    return (
        <section className="revision-comparison" aria-label="비교 결과">

            <div className="revision-comparison-header">
                <p className="revision-compare-label">
                    {revisionLabel(before)}
                    <span aria-hidden="true"> → </span>
                    {revisionLabel(after)}
                </p>
            </div>

            {!result.changes.length && (
                <p className="revision-no-changes">
                    두 저장본의 작성 내용이 같습니다.
                </p>
            )}

            {result.changes.map((group, index) => (
                <article
                    key={index}
                    className={`revision-group revision-${group.kind}`}
                >
                    <h4>
                        <span className="revision-kind">
                            {group.kind}
                        </span>
                        {group.title}
                    </h4>

                    {group.fields.map(field => (
                        <section
                            key={field.label}
                            className="revision-field"
                        >
                            <h5>{field.label}</h5>

                            <dl>
                                {group.kind !== '추가' && (
                                    <div className="revision-before">
                                        <dt>
                                            변경 전 · {revisionLabel(before)}
                                        </dt>
                                        <dd>
                                            <FieldValue value={field.before} />
                                        </dd>
                                    </div>
                                )}

                                {group.kind !== '제외' && (
                                    <div className="revision-after">
                                        <dt>
                                            변경 후 · {revisionLabel(after)}
                                        </dt>
                                        <dd>
                                            <FieldValue value={field.after} />
                                        </dd>
                                    </div>
                                )}
                            </dl>
                        </section>
                    ))}
                </article>
            ))}
        </section>
    );
}

/* =====================================
   수정 이력 페이지
===================================== */

function History({ id }) {
    const { state } = useLocation();

    const [versions, setVersions] = useState(null);
    const [pair, setPair] = useState(null);
    const [error, setError] = useState('');
    const [attempt, setAttempt] = useState(0);

    useEffect(() => {
        const controller = new AbortController();

        getApi()
            .revisions(id, {
                signal: controller.signal
            })
            .then(({ items }) => {
                if (controller.signal.aborted) return;

                const sorted = [...items].sort(
                    (a, b) => a.version - b.version
                );

                setVersions(sorted);

                if (sorted.length >= 2) {
                    setPair({
                        before: sorted[sorted.length - 2].version,
                        after: sorted[sorted.length - 1].version
                    });
                }
            })
            .catch(reason => {
                if (!controller.signal.aborted) {
                    setError(errorMessage(reason));
                }
            });

        return () => controller.abort();
    }, [id, attempt]);

    /* 변경 후 저장본 선택 */
    function selectAfter(after) {
        const availableVersions = versions.filter(
            item => item.version < after
        );

        const before = availableVersions.some(
            item => item.version === pair.before
        )
            ? pair.before
            : availableVersions[availableVersions.length - 1].version;

        setPair({ before, after });
    }

    /* 저장본 선택 옵션 */
    function renderOptions(rows) {
        return rows.map(row => (
            <option
                key={row.version}
                value={row.version}
            >
                {revisionLabel(row.version)}
            </option>
        ));
    }

    /* 재조회 */
    function handleRetry() {
        setError('');
        setVersions(null);
        setPair(null);
        setAttempt(n => n + 1);
    }

    return (
        <section className="revision-page">

            <Link to="/assessments" className="revision-back-link">
                ← 평가표 목록
            </Link>

            <h2>수정 이력</h2>

            {error ? (
                <div className="revision-message" role="alert">
                    <p>{error}</p>
                    <button type="button" onClick={handleRetry}>
                        다시 조회
                    </button>
                </div>
            ) : !versions ? (
                <p className="revision-message" role="status">
                    저장 이력을 불러오는 중…
                </p>
            ) : versions.length === 0 ? (
                <div className="revision-empty-state">
                    <p>저장 이력이 없습니다.</p>
                </div>
            ) : versions.length === 1 ? (
                <div className="revision-empty-state">
                    <h3>저장 이력이 1건 있습니다.</h3>
                    <p>
                        {state?.title && `${state.title} · `}
                        {revisionLabel(versions[0].version)}만 저장되어 있습니다.
                    </p>
                    <p>
                        다음 저장본이 생성되면 변경 내용을 비교할 수 있습니다.
                    </p>
                </div>
            ) : (
                <>
                    <div className="revision-selectors">
                        <label>
                            <span>변경 전 저장본</span>

                            <select
                                aria-label="변경 전 저장본 선택"
                                value={pair?.before ?? ''}
                                onChange={e =>
                                    setPair({
                                        ...pair,
                                        before: Number(e.target.value)
                                    })
                                }
                                disabled={!pair}
                            >
                                {pair && renderOptions(
                                    versions.filter(
                                        item => item.version < pair.after
                                    )
                                )}
                            </select>
                        </label>

                        <label>
                            <span>변경 후 저장본</span>

                            <select
                                aria-label="변경 후 저장본 선택"
                                value={pair?.after ?? ''}
                                onChange={e =>
                                    selectAfter(Number(e.target.value))
                                }
                                disabled={!pair}
                            >
                                {pair && renderOptions(
                                    versions.slice(1)
                                )}
                            </select>
                        </label>
                    </div>

                    {pair && (
                        <Comparison
                            key={`${pair.before}:${pair.after}`}
                            id={id}
                            {...pair}
                        />
                    )}
                </>
            )}
        </section>
    );
}


export default function AssessmentHistoryPage() {
    const { id } = useParams();

    return <History key={id} id={id} />;
}
