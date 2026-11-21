import React, {useEffect, useRef, useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {mountTbmReference} from '../tbm/reference-controller.mjs';
import '../styles/tbm-reference.css';
import "../styles/work-context-input.css"
import WorkContextInput from '../components/WorkContextInput';


export default function TbmReferencePage() {
    const root = useRef(null);
    const navigate = useNavigate();
    const guidedApplied = useRef(false);
    const [isPreviewReady, setIsPreviewReady] = useState(false);
    const [activeStep, setActiveStep] = useState(1);
    const [inputBusy, setInputBusy] = useState(false);
    const [isWorkInfoApplied, setIsWorkInfoApplied] = useState(false);

    const invalidateGuidedWork = () => {
        setIsWorkInfoApplied(false);

        if (!guidedApplied.current || !root.current) return;

        guidedApplied.current = false;

        for (const id of ['message', 'work']) {
            const field = root.current.querySelector('#' + id);
            field.value = '';
            field.dispatchEvent(new Event('input', {bubbles: true}));
        }

        root.current.querySelector('#confirmed').checked = false;
        setIsPreviewReady(false);
    };

    const applyWorkContext = (context) => {
        const element = root.current;
        if (!element) return;

        for (const id of ['message', 'work']) {
            const field = element.querySelector('#' + id);
            field.value = context.contextText;
            field.dispatchEvent(new Event('input', {bubbles: true}));
        }

        const confirmed = element.querySelector('#confirmed');
        confirmed.checked = false;
        confirmed.dispatchEvent(new Event('change', {bubbles: true}));

        setIsPreviewReady(false);
        guidedApplied.current = true;

        // Applying the guided input opens its own next panel; never append fields below it.
        setIsWorkInfoApplied(true);
        goStep(2);
    };

    const stepInfo = [
        {title: '작업정보 선택', number: 1},
        {title: '작업조건 확인', number: 2},
        {title: '공식 자료 선택', number: 3},
        {title: '교육자료 확인', number: 4},
        {title: '저장·출력', number: 5},
    ];

    const validateStep1 = () => {
        const element = root.current;
        if (!element) return false;

        const requiredFields = [
            {id: 'message', name: '작업 내용'},
            {id: 'title', name: '자료 제목'},
            {id: 'date', name: '작업 날짜'},
            {id: 'work', name: '확인한 작업조건'},
        ];

        let firstInvalid = null;

        requiredFields.forEach(({id, name}) => {
            const field = element.querySelector(`#${id}`);
            if (!field) return;

            const invalid = !field.value.trim();

            field.classList.toggle('field-invalid', invalid);
            field.setAttribute('aria-invalid', String(invalid));

            field.parentElement
                .querySelector('.tbm-required-error')
                ?.remove();

            if (invalid) {
                const error = document.createElement('p');
                error.className = 'tbm-required-error';
                error.textContent = `* ${name}을(를) 입력해 주세요.`;

                field.parentElement.appendChild(error);
                if (!firstInvalid) firstInvalid = field;
            }
        });

        const confirmed = element.querySelector('#confirmed');

        element.querySelector('.tbm-confirmed-error')?.remove();

        if (!confirmed.checked) {
            const error = document.createElement('p');
            error.className = 'tbm-confirmed-error';
            error.textContent = '* 작업조건 확인 항목을 체크해 주세요.';

            confirmed.parentElement.appendChild(error);
            if (!firstInvalid) firstInvalid = confirmed;
        }

        if (firstInvalid) {
            firstInvalid.focus();
            firstInvalid.scrollIntoView({
                block: 'center',
                behavior: 'smooth',
            });
            return false;
        }

        return true;
    };

    const goStep = (nextStep) => {
        const element = root.current;
        if (!element) return;

        if (nextStep === 2 && !guidedApplied.current) return;
        if (nextStep >= 3 && !validateStep1()) return;
        if (nextStep >= 4 && element.querySelector('#save').disabled) return;
        if (!stepInfo[nextStep - 1]) return;

        // 숨겨질 패널 안에 포커스가 남아 있다면 먼저 제거
        const activeElement = document.activeElement;
        const activePanel = activeElement?.closest('[data-step-panel]');

        if (
            activePanel &&
            Number(activePanel.dataset.stepPanel) !== nextStep
        ) {
            activeElement.blur();
        }

        setActiveStep(nextStep);
        element.dataset.step = String(nextStep);

        // 단계 표시 업데이트
        element.querySelectorAll('[data-step-indicator]').forEach((step) => {
            const isActive =
                Number(step.dataset.stepIndicator) === nextStep;

            step.classList.toggle('active', isActive);
        });

        // 패널 표시 업데이트
        element.querySelectorAll('[data-step-panel]').forEach((panel) => {
            const isActive =
                Number(panel.dataset.stepPanel) === nextStep;

            panel.hidden = !isActive;
            panel.setAttribute('aria-hidden', String(!isActive));
        });

        // 새 단계 제목으로 포커스 이동
        const nextPanel = element.querySelector(
            `[data-step-panel="${nextStep}"]`
        );

        const heading = nextPanel?.querySelector('h2');

        if (heading) {
            heading.setAttribute('tabindex', '-1');
            heading.focus({preventScroll: true});
        }

        // 콘텐츠 스크롤 초기화
        // The app layout owns scrolling; a sticky tab bar alone cannot reset it.
        for (let container = element; container; container = container.parentElement) {
            if (container.scrollHeight > container.clientHeight) container.scrollTo({top: 0, behavior: 'instant'});
        }
        window.scrollTo({top: 0, behavior: 'instant'});
    };

    useEffect(() => {
        const element = root.current;
        if (!element) return;

        const handleInvalidated = () => setIsPreviewReady(false);
        element.addEventListener('tbm:preview-invalidated', handleInvalidated);
        const handlePreviewReady = () => {
            setIsPreviewReady(true);
            goStep(4);
        };

        const handleFieldChange = (event) => {
            const field = event.target;

            if (!field.matches(
                '#message, #title, #date, #work, #confirmed'
            )) return;

            const valid = field.type === 'checkbox'
                ? field.checked
                : field.value.trim();

            if (!valid) return;

            field.classList.remove('field-invalid');
            field.removeAttribute('aria-invalid');

            field.parentElement
                .querySelector('.tbm-required-error')
                ?.remove();

            if (field.id === 'confirmed') {
                field.parentElement
                    .querySelector('.tbm-confirmed-error')
                    ?.remove();
            }
        };

        element.addEventListener('tbm:preview-ready', handlePreviewReady);
        element.addEventListener('input', handleFieldChange);
        element.addEventListener('change', handleFieldChange);

        // Existing controller marks an active action with this exact label.
        const watchBusy = () => setInputBusy([...element.querySelectorAll('#classify, #search, #preview, #save, #intake-send')].some(button => button.disabled && button.textContent === '처리 중…'));
        const observer = new MutationObserver(watchBusy);
        observer.observe(element, {
            subtree: true,
            attributes: true,
            attributeFilter: ['disabled'],
            childList: true,
            characterData: true
        });
        const unmount = mountTbmReference(element);

        return () => {
            element.removeEventListener(
                'tbm:preview-ready',
                handlePreviewReady
            );
            element.removeEventListener('input', handleFieldChange);
            element.removeEventListener('change', handleFieldChange);
            element.removeEventListener('tbm:preview-invalidated', handleInvalidated);
            observer.disconnect();
            unmount?.();
        };
    }, []);

    return (
        <div
            className="tbm-reference-page"
            ref={root}
            data-step={activeStep}
        >
            <main className="tbm-content">

                <div className="tbm-page-intro">
                    <span className="tbm-eyebrow">TOOLBOX · TBM</span>
                    <h1>작업 전 안전점검회의 자료</h1>
                    <p>
                        작업조건과 공식 자료를 확인하고,
                        현장에 맞는 교육자료를 준비하세요.
                    </p>
                </div>

                {/* 단계 표시 */}
                <nav className="tbm-step-indicator" role="tablist" aria-label="TBM 진행 단계">
                    {stepInfo.map((step, index) => (
                        <React.Fragment key={step.number}>
                            <button
                                type="button"
                                role="tab"
                                id={`tbm-tab-${step.number}`}
                                aria-controls={`tbm-panel-${step.number}`}
                                aria-selected={activeStep === step.number}
                                tabIndex={activeStep === step.number ? 0 : -1}
                                onKeyDown={event => {
                                    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
                                    event.preventDefault();
                                    const tabs = [...root.current.querySelectorAll('[role="tab"]:not(:disabled)')];
                                    const index = tabs.indexOf(event.currentTarget);
                                    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 :
                                        (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
                                    tabs[next]?.click();
                                    tabs[next]?.focus();
                                }}
                                disabled={inputBusy || (step.number >= 2 && !isWorkInfoApplied) || (step.number >= 4 && !isPreviewReady)}
                                onClick={() => goStep(step.number)}
                                className={`tbm-step ${
                                    activeStep === step.number
                                        ? 'active'
                                        : ''
                                }`}
                                data-step-indicator={step.number}
                            >
                <span className="tbm-step-number">
                    {step.number}
                </span>

                                <span className="tbm-step-text">
                    <strong>{step.title}</strong>
                    <small>
                        {step.number === 1 && '작업·장비·현장 선택'}
                        {step.number === 2 && '작업 설명·기본정보'}
                        {step.number === 3 && '관련 자료 선택'}
                        {step.number === 4 && '내용·근거 검토'}
                        {step.number === 5 && 'PPT 저장·다운로드'}
                    </small>
                </span>
                            </button>

                            {index < stepInfo.length - 1 && (
                                <div className="tbm-step-line"/>
                            )}
                        </React.Fragment>
                    ))}
                </nav>

                <div
                    id="feedback"
                    className="tbm-feedback"
                    role="status"
                    aria-live="polite"
                />

                {/* STEP 1 */}
                <section
                    className="tbm-step-panel"
                    data-step-panel="1"
                    id="tbm-panel-1"
                    role="tabpanel"
                    aria-labelledby="tbm-tab-1"
                    hidden={activeStep !== 1}
                >
                    <div className="tbm-section-heading">
                        <div>
                            <span className="tbm-section-label">STEP 01</span>
                            <h2>작업정보 선택</h2>
                            <p>
                                오늘 진행할 작업의 내용과 실제 현장 조건을
                                입력해 주세요.
                            </p>
                        </div>
                    </div>
                    <div className="work-input-dock">
                    <WorkContextInput purpose="tbm" busy={inputBusy} onSubmit={applyWorkContext}
                                      onEdit={invalidateGuidedWork}/>
                    </div>
                </section>

                <section className="tbm-step-panel" data-step-panel="2" id="tbm-panel-2"
                         role="tabpanel" aria-labelledby="tbm-tab-2" hidden={activeStep !== 2}>
                    <div className="tbm-section-heading"><div>
                        <span className="tbm-section-label">STEP 02</span>
                        <h2>작업조건 확인</h2>
                        <p>선택한 작업정보를 확인하고 필요한 내용을 수정해 주세요.</p>
                    </div></div>
                    <div className="tbm-card">
                        <div className="tbm-card-heading">
                            <h3>작업 설명 · 직접 수정 가능</h3>
                            <span className="tbm-required">*</span>
                        </div>

                        <label className="tbm-field">
                            <span>작업 내용</span>
                            <textarea
                                id="message"
                                rows="4"
                                placeholder="예: 물류창고에서 지게차로 팔레트를 운반합니다. 보행자와 이동 동선이 겹칩니다."
                            />
                        </label>

                        <button
                            id="classify"
                            type="button"
                            className="tbm-button tbm-button-primary"
                        >
                            AI와 작업조건 확인
                        </button>

                        <p id="classification" className="tbm-helper"/>

                        <div
                            id="intake-panel"
                            className="tbm-intake-panel hidden"
                            aria-live="polite"
                        >
                            <div className="tbm-card-heading">
                                <h3>AI 추가 질문</h3>
                            </div>

                            <div
                                id="intake-history"
                                className="tbm-intake-history"
                            />

                            <p
                                id="intake-question"
                                className="tbm-intake-question"
                            />

                            <div id="intake-answer-box">
                                <label className="tbm-field">
                                    <span>답변</span>
                                    <textarea
                                        id="intake-answer"
                                        rows="2"
                                        maxLength="500"
                                        placeholder="실제 작업조건을 답해주세요."
                                    />
                                </label>

                                <button
                                    id="intake-send"
                                    type="button"
                                    className="tbm-button tbm-button-primary"
                                >
                                    답변 보내기
                                </button>
                            </div>

                            <p
                                id="intake-feedback"
                                className="tbm-helper"
                                role="status"
                            />
                        </div>
                    </div>

                    <div className="tbm-card">
                        <div className="tbm-card-heading">
                            <h3>작업 기본정보</h3>
                            <span className="tbm-required">*</span>
                        </div>

                        <div className="tbm-field-grid">
                            <div>
                                <label className="tbm-field">
                                    <span>자료 제목</span>
                                    <input
                                        id="title"
                                        aria-describedby="title-error"
                                        maxLength="120"
                                        defaultValue="작업 전 안전점검회의 검토자료"
                                    />
                                </label>
                                <p
                                    id="title-error"
                                    className="tbm-field-error"
                                    role="alert"
                                />
                            </div>

                            <div>
                                <label className="tbm-field">
                                    <span>작업 날짜</span>
                                    <input
                                        id="date"
                                        aria-describedby="date-error"
                                        type="date"
                                    />
                                </label>
                                <p
                                    id="date-error"
                                    className="tbm-field-error"
                                    role="alert"
                                />
                            </div>
                        </div>

                        <label className="tbm-field">
                            <span>확인한 작업조건</span>
                            <textarea
                                id="work"
                                rows="4"
                                placeholder="AI가 정리한 작업조건을 확인하거나 직접 입력해 주세요."
                            />
                        </label>

                        <label className="tbm-check">
                            <input id="confirmed" type="checkbox"/>
                            <span>위 작업조건을 직접 확인했습니다.</span>
                        </label>
                    </div>
                    <div className="tbm-step-actions">
                        <button type="button" className="tbm-button tbm-button-secondary"
                                disabled={inputBusy} onClick={() => goStep(1)}>이전 단계</button>
                        <button type="button" className="tbm-button tbm-button-primary"
                                disabled={inputBusy} onClick={() => goStep(3)}>다음 단계 <span>→</span></button>
                    </div>
                </section>

                {/* STEP 2 */}
                <section
                    className="tbm-step-panel"
                    data-step-panel="3"
                    id="tbm-panel-3"
                    role="tabpanel"
                    aria-labelledby="tbm-tab-3"
                    hidden={activeStep !== 3}
                >
                    <div className="tbm-section-heading">
                        <div>
                            <span className="tbm-section-label">STEP 03</span>
                            <h2>공식 자료 검색 및 선택</h2>
                            <p>
                                확인한 작업조건을 바탕으로 관련 공식 자료를 검색합니다.
                            </p>
                        </div>
                    </div>

                    <div className="tbm-card">
                        <div className="tbm-card-heading">
                            <h3>공식 자료 검색</h3>
                        </div>

                        <p className="tbm-description">
                            작업별 위험요인과 안전수칙을 확인할 수 있는
                            공식 자료를 검색합니다.
                        </p>

                        <button
                            id="search"
                            type="button"
                            className="tbm-button tbm-button-primary"
                        >
                            공식 자료 검색
                        </button>

                        <p
                            id="search-feedback"
                            className="tbm-helper"
                            role="status"
                            aria-live="polite"
                        />
                    </div>

                    <div className="tbm-card">
                        <div className="tbm-card-heading">
                            <h3>검색 결과</h3>
                        </div>

                        <div id="results" className="tbm-results">
                            <p className="empty">
                                검색한 공식 자료가 여기에 표시됩니다.
                            </p>
                        </div>

                        <p id="preview-help" className="tbm-helper">
                            검색 결과에서 원문을 선택하면 교육자료를 생성할 수 있습니다.
                        </p>

                        <div className="tbm-action-divider"/>

                        <button
                            id="preview"
                            type="button"
                            className="tbm-button tbm-button-primary"
                            disabled
                        >
                            교육자료 생성
                        </button>

                        <p
                            id="preview-feedback"
                            className="tbm-helper"
                            role="status"
                            aria-live="polite"
                        />
                    </div>

                    <div className="tbm-step-actions">
                        <button
                            type="button"
                            className="tbm-button tbm-button-secondary"
                            onClick={() => goStep(2)}
                        >
                            이전 단계
                        </button>
                        <button
                            type="button"
                            className="tbm-button tbm-button-primary"
                            disabled={!isPreviewReady}
                            onClick={() => goStep(4)}
                        >
                            다음 단계 <span>→</span>
                        </button>
                    </div>
                </section>


                {/* STEP 3 */}
                <section
                    className="tbm-step-panel"
                    data-step-panel="4"
                    id="tbm-panel-4"
                    role="tabpanel"
                    aria-labelledby="tbm-tab-4"
                    hidden={activeStep !== 4}
                >
                    <div className="tbm-section-heading">
                        <div>
                            <span className="tbm-section-label">STEP 04</span>
                            <h2>교육자료 확인</h2>
                        </div>
                    </div>

                    {/* 1. TBM 자료 미리보기 */}
                    <div className="tbm-card">
                        <div className="tbm-card-heading">
                            <h3>TBM 자료 미리보기</h3>
                        </div>

                        <div
                            id="tbm-preview"
                            className="tbm-tbm-preview"
                        />

                    </div>

                    <details className="tbm-card tbm-evidence-details">
                        <summary>관련 근거 확인</summary>

                        <div
                            id="source-review"
                            className="tbm-source-review"
                            aria-live="polite"
                        />
                    </details>

                    <div className="tbm-step-actions">
                        <button
                            type="button"
                            className="tbm-button tbm-button-secondary"
                            onClick={() => goStep(3)}
                        >
                            이전 단계
                        </button>

                        <button
                            type="button"
                            className="tbm-button tbm-button-primary"
                            onClick={() => goStep(5)}
                        >
                            다음 단계 <span>→</span>
                        </button>
                    </div>
                </section>

                <section className="tbm-step-panel" data-step-panel="5"
                         id="tbm-panel-5" role="tabpanel" aria-labelledby="tbm-tab-5"
                         hidden={activeStep !== 5}>
                    <div className="tbm-section-heading"><div>
                        <span className="tbm-section-label">STEP 05</span>
                        <h2>저장·출력</h2>
                        <p>확인한 교육자료를 저장한 뒤 PPTX 파일을 다운로드하세요.</p>
                    </div></div>
                    <div className="tbm-card">
                        {/* 2. 저장 버튼 */}
                        <button
                            id="save"
                            type="button"
                            className="tbm-button tbm-button-save"
                            disabled
                        >
                            PPTX로 저장
                        </button>

                        <p id="saved" className="tbm-helper"/>

                        <p
                            id="save-feedback"
                            className="tbm-helper"
                            role="status"
                        />

                        {/* 3. 다운로드 */}
                        <a
                            id="download"
                            className="tbm-button tbm-button-secondary hidden"
                        >
                            PPTX 다운로드
                        </a>

                    </div>
                    <div className="tbm-step-actions">
                        <button type="button" className="tbm-button tbm-button-secondary"
                                onClick={() => goStep(4)}>이전 단계</button>
                        <button type="button" className="tbm-button tbm-button-primary"
                                onClick={() => navigate('/tbm-management')}>저장 자료 관리 <span>→</span></button>
                    </div>
                </section>

                {/* 컨트롤러 상태 표시용 */}
                <div className="hidden" aria-hidden="true">
                    <p id="status"/>
                </div>
            </main>

            <footer className="tbm-footer">
                공식 자료: 고용노동부 · 대한민국 정책브리핑 · 국가법령정보센터
                <br/>
                준비자료 저장과 실제 교육 실시를 구분합니다.
            </footer>
        </div>
    );
}


