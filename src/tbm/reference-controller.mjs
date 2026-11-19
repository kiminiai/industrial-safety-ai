// Ported from the reviewed TBM screen; all DOM/state belongs to this React mount.
// No global script, iframe, navigation interception or remote HTML is loaded.
import {telemetry} from '../telemetry';
import {referenceTelemetry} from './reference-telemetry.mjs';

export function mountTbmReference(root) {
    const measurement = referenceTelemetry(telemetry);
    measurement.start();
    const call = (...args) => measurement.wait(() => request(...args));
    let active = true;
    const listeners = [],
        controllers = new Set(),
        intervals = new Set();

    const listen = (node, event, handler) => {
        node.addEventListener(event, handler);
        listeners.push(() => node.removeEventListener(event, handler));
    };

    const trackedInterval = (fn, ms) => {
        const id = setInterval(fn, ms);
        intervals.add(id);
        return id;
    };

    const stopInterval = id => {
        clearInterval(id);
        intervals.delete(id);
    };

    const $ = id => root.querySelector('#' + id);
    const apiUrl = path => '/tbm/api/' + path;

    // 관련 공식 참고자료 표시
    function resourceLinks(target, resources, title) {
        if (!target || !Array.isArray(resources) || resources.length === 0) {
            return;
        }

        const details = document.createElement('details');
        details.className = 'management-resource-details';

        const summary = document.createElement('summary');
        summary.textContent = `${title} · ${resources.length}건`;

        details.append(summary);

        for (const item of resources) {
            const p = document.createElement('p');

            const a = document.createElement('a');
            a.textContent = item.title || '참고자료';
            a.href = item.url;
            a.target = '_blank';
            a.rel = 'noopener noreferrer';

            const note = document.createElement('small');
            note.textContent =
                ` · ${item.publisher || ''} | ${item.rights_status || ''}`;

            p.append(a, note);
            details.append(p);
        }

        target.append(details);
    }

    function showRelatedResources(data) {
        if (data.related_resources?.length) {
            resourceLinks(
                $('results'),
                data.related_resources,
                '관련 공식 원문·추가 참고자료'
            );
        }
    }


    function showSourceReview(data) {
        const previewArea = $('tbm-preview');
        const sourceArea = $('source-review');

        previewArea.replaceChildren();
        sourceArea.replaceChildren();

        // 미리보기용 카드
        const addPreview = (title, text) => {
            const box = document.createElement('article');
            box.className = 'card';

            const heading = document.createElement('h3');
            heading.textContent = title;

            const content = document.createElement('pre');
            content.className = 'tbm-reference-excerpt';
            content.textContent = text;

            box.append(heading, content);
            previewArea.append(box);
        };

        const addSource = (title, text, summaryText) => {
            const box = document.createElement('article');
            box.className = 'card';

            const heading = document.createElement('h3');
            heading.textContent = title;
            heading.className = 'tbm-source-title';

            const details = document.createElement('details');
            details.className = 'tbm-reference-details';

            const summary = document.createElement('summary');
            summary.textContent = summaryText;

            const content = document.createElement('pre');
            content.className = 'tbm-reference-excerpt';
            content.textContent = text;

            details.append(summary, content);
            box.append(heading, details);
            sourceArea.append(box);
        };

        // 추가 확인이 필요한 현장정보
        if (data.lesson?.missing_information?.length) {
            addPreview(
                '추가 확인이 필요한 현장정보',
                data.lesson.missing_information.join('\n')
            );
        }

        // 위험 위치 및 안전 행동 설명 이미지
        for (const visual of data.visual_assets || []) {
            const figure = document.createElement('figure');
            const img = document.createElement('img');

            img.src = apiUrl(
                'visuals/' + encodeURIComponent(visual.key) + '.png'
            );

            img.alt = '위험 위치와 안전한 행동 설명 이미지';
            img.style.width = '100%';
            img.style.height = 'auto';

            const caption = document.createElement('figcaption');
            caption.textContent =
                '';

            figure.append(img, caption);
            previewArea.append(figure);
        }

        const basis = data.review_basis;

        if (!basis) {
            addSource(
                '기존 저장본',
                '원문과 선택 기록을 확인하려면 초안을 다시 준비해 주세요.',
                '추가 정보 확인하기'
            );
            return;
        }

        if (basis.insufficient) {
            addPreview(
                '작업별 근거 부족',
                '작업별 근거가 부족하여 교육자료 작성을 보류했습니다. 실제 장비와 작업 단계를 확인한 뒤 다시 진행해 주세요.'
            );
        }

        // 원본 참고자료
        for (const ref of basis.references || []) {
            addSource(
                '원본 참고자료 · ' + ref.tag,
                ref.text + '\n출처: ' + ref.source_url + ' / ' + ref.page + '쪽',
                '원본 참고자료 내용 확인하기'
            );
        }

        // AI가 선택한 인용 근거
        for (const proposal of basis.ai_selections || []) {
            addSource(
                'LLM 교육 초안의 인용 근거',
                proposal.quote + '\n연결 근거: ' + proposal.reference_id,
                '인용 근거 확인하기'
            );
        }

        if (!previewArea.children.length) {
            addPreview(
                '교육자료 확인',
                '현재 표시할 추가 현장정보나 설명 이미지가 없습니다. 저장 가능한 교육자료인지 확인해 주세요.'
            );
        }
    }


    let token = '',
        documentId = null,
        version = 0,
        prepared = false,
        previewId = '',
        stateCounter = 0,
        requestId = crypto.randomUUID();

    let intakeTurn = null,
        intakeReady = null,
        intakeGeneration = 0,
        intakePending = false,
        intakeAnswers = [];

    const feedback = text => {
        if (active) $('feedback').textContent = text;
    };

    const fieldError = (fieldId, message) =>
        Object.assign(new Error(message), {fieldId});

    function showCoverageQuestion(data) {
        if (!data.followup_question) return;

        const card = document.createElement('article');
        card.className = 'card';

        const heading = document.createElement('p');
        heading.textContent =
            '장비의 정식 이름을 몰라도 됩니다. 실제 사용하는 모양·방식을 하나 선택해 주세요.';

        card.append(heading);

        const options = [
            [
                '사람이 직접 미는 바퀴 달린 대차·카트',
                '확인한 운반도구: 수동 대차 (사람이 직접 밀어 이동)'
            ],
            [
                '철망·울타리가 달린 롤테이너',
                '확인한 운반도구: 롤테이너'
            ],
            [
                '포크로 화물을 들어 옮기는 지게차',
                '확인한 운반도구: 지게차'
            ],
            [
                '장비 없이 손으로 들어 운반',
                '확인한 운반방법: 수작업으로 물품 운반'
            ]
        ];

        for (const [name, value] of options) {
            const choice = document.createElement('button');
            choice.type = 'button';
            choice.textContent = name;
            choice.className = 'equipment-choice';

            choice.onclick = () => busy(choice, async () => {
                const prior = $('work').value;
                const next = prior + '\n' + value;

                $('work').value = next;
                intakeReady = null;
                intakeTurn = null;
                intakeAnswers = [];

                $('intake-panel').classList.add('hidden');
                $('confirmed').checked = true;

                await $('search').onclick();

                feedback(
                    '선택한 실제 작업방식으로 자료를 찾았습니다. 검색 결과의 원문을 선택한 뒤 교육자료 생성을 눌러 주세요.'
                );
            });

            card.append(choice);
        }

        const unknown = document.createElement('button');
        unknown.type = 'button';
        unknown.textContent = '모양·사용법도 아직 확인하지 못했습니다';

        unknown.onclick = () => {
            card.replaceChildren();

            const note = document.createElement('p');
            note.textContent =
                '장비 미확인으로 기록합니다. 같은 질문은 반복하지 않습니다. 장비별 안전수칙을 임의로 만들 수 없어 교육자료 생성은 보류합니다. 아래 공통 TBM 진행자료는 열람할 수 있습니다. 장비를 확인한 뒤 작업조건을 수정해 다시 검색할 수 있습니다.';

            card.append(note);
        };

        card.append(unknown);

        const label = document.createElement('label');
        label.textContent =
            '선택지와 다르다면 모양이나 사용법을 직접 설명해 주세요. 이미 입력한 장비 이름은 다시 쓰지 않아도 됩니다.';

        const answer = document.createElement('textarea');
        answer.id = 'coverage-answer';
        answer.placeholder =
            '실제 장비명·사용 단계·작업 방법을 입력하세요. 수작업만 한다면 그대로 답해 주세요.';

        label.append(answer);

        const button = document.createElement('button');
        button.textContent = '답변으로 작업조건 다시 확인';
        button.id = 'coverage-send';

        button.onclick = () => busy(button, async () => {
            if (!answer.value.trim()) {
                throw Error('실제 작업조건에 답해 주세요.');
            }

            if (
                intakeAnswers.some(
                    row =>
                        normalizeAnswer(row.answer) ===
                        normalizeAnswer(answer.value)
                )
            ) {
                throw Error(
                    '이미 작성한 답변입니다. 새로운 작업 정보만 추가해 주세요.'
                );
            }

            if (intakeReady) {
                const data = await call('intake', {
                    context_id: intakeReady,
                    answer: answer.value.trim()
                });

                invalidate();
                showIntake(data);
            } else {
                const message =
                    ($('work').value.trim() || $('message').value.trim()) +
                    '\n추가로 확인한 실제 작업: ' +
                    answer.value.trim();

                $('message').value = message;
                await startIntake(message);
            }
        });

        const duplicateNote = document.createElement('p');
        duplicateNote.setAttribute('role', 'status');

        button.disabled = true;

        listen(answer, 'input', () => {
            const duplicate = intakeAnswers.some(
                row =>
                    normalizeAnswer(row.answer) ===
                    normalizeAnswer(answer.value)
            );

            button.disabled = !answer.value.trim() || duplicate;

            duplicateNote.textContent = duplicate
                ? '이미 작성한 답변입니다. 새로운 작업 정보만 추가할 수 있습니다.'
                : '';
        });

        card.append(label, button, duplicateNote);
        $('results').append(card);
    }

    async function request(path, data, retried = false) {
        if (!active) {
            throw new DOMException('Unmounted', 'AbortError');
        }

        const controller = new AbortController();
        controllers.add(controller);

        const timer = setTimeout(
            () => controller.abort(),
            path === 'preview' ? 435000 : path === 'intake' ? 25000 : 320000
        );

        let response;

        try {
            response = await fetch(apiUrl(path), {
                method: data ? 'POST' : 'GET',
                headers: {
                    'Content-Type': 'application/json',
                    'X-TBM-Token': token
                },
                body: data ? JSON.stringify(data) : undefined,
                signal: controller.signal
            });
        } catch (error) {
            if (error.name === 'AbortError') {
                throw Error(
                    '응답 대기시간을 초과했습니다. 자동 저장하지 않았습니다. 입력은 유지됩니다. 잠시 후 다시 시도해 주세요.'
                );
            }

            throw error;
        } finally {
            clearTimeout(timer);
            controllers.delete(controller);
        }

        if (!active) {
            throw new DOMException('Unmounted', 'AbortError');
        }

        if (response.status === 403 && data && !retried) {
            const session = await call('status');

            if (session.token) {
                token = session.token;
                return call(path, data, true);
            }
        }

        if (!response.ok) {
            let error;

            try {
                error = await response.json();
            } catch {
                error = {
                    detail: '요청이 거절되었습니다.'
                };
            }

            throw Error(
                typeof error.detail === 'string'
                    ? error.detail
                    : '입력 내용과 필수 항목을 확인해 주세요.'
            );
        }

        return response.json();
    }

    function reset() {
        stateCounter++;
        $('source-review').replaceChildren();

        prepared = false;
        documentId = null;
        version = 0;
        previewId = '';
        requestId = crypto.randomUUID();

        $('save').disabled = true;
        $('download').classList.add('hidden');
        $('saved').textContent = '';
    }

    function resultMessage(text) {
        const note = document.createElement('p');
        note.className = 'empty';
        note.textContent = text;
        $('results').replaceChildren(note);
    }

    function invalidate() {
        reset();

        resultMessage(
            '작업조건을 확인한 뒤 공식 자료 검색을 눌러 주세요.'
        );

        $('preview').disabled = true;
        $('preview-help').textContent =
            '검색 결과에서 원문을 선택하면 초안을 준비할 수 있습니다.';

        for (const id of [
            'search-feedback',
            'preview-feedback',
            'save-feedback'
        ]) {
            $(id).textContent = '';
        }
    }

    for (const id of ['work', 'confirmed']) {
        $(id).addEventListener('input', () => {
            if (id === 'work') {
                $('classification').textContent =
                    '직접 수정한 작업조건입니다. 확인 후 검색해 주세요.';

                $('confirmed').checked = false;
                intakeReady = null;
                intakeTurn = null;
                intakeGeneration++;

                $('intake-panel').classList.add('hidden');
            }

            invalidate();
        });
    }

    for (const id of ['title', 'date']) {
        $(id).addEventListener('input', () => {
            $(id).removeAttribute('aria-invalid');
            $(id + '-error').textContent = '';
            $('preview-feedback').textContent = '';

            reset();

            const selected =
                $('confirmed').checked &&
                Boolean(root.querySelector('.reference:checked'));

            $('preview').disabled = !selected;

            $('preview-help').textContent = selected
                ? '제목 또는 날짜가 변경됐습니다. 선택한 원문은 유지됩니다. 초안을 다시 준비해 주세요.'
                : '작업조건을 확인하고 검색 결과의 원문을 선택하면 초안을 준비할 수 있습니다.';

            feedback($('preview-help').textContent);
        });
    }

    function payload() {
        return {
            title: $('title').value,
            work_date: $('date').value,
            work_text: $('work').value,
            conditions_confirmed: $('confirmed').checked,

            ...(intakeReady
                ? {intake_id: intakeReady}
                : {}),

            reference_ids: [
                ...root.querySelectorAll('.reference:checked')
            ].map(e => e.value)
        };
    }

    async function busy(button, action) {
        measurement.button(button.id || 'reference_action');

        if (button.disabled) return;

        const local = $({
            search: 'search-feedback',
            preview: 'preview-feedback',
            save: 'save-feedback',
            classify: 'intake-feedback',
            'intake-send': 'intake-feedback'
        }[button.id] || 'feedback');

        local.textContent = '';

        const before = button.textContent;
        button.disabled = true;
        button.textContent = '처리 중…';

        const started = Date.now();

        const progress = trackedInterval(() => {
            local.textContent =
                '처리 중 · ' +
                Math.floor((Date.now() - started) / 1000) +
                '초 경과. ' +
                (button.id === 'preview'
                    ? ''
                    : '응답을 기다리고 있습니다.');
        }, 1000);

        try {
            await action();
        } catch (error) {
            feedback(error.message);
            local.textContent = error.message;
            if (button.id === 'classify') {
                $('intake-question').textContent = '작업조건 확인을 완료하지 못했습니다. 입력은 유지됩니다. 다시 확인해 주세요.';
                $('classification').textContent = error.message;
            }

            if (button.id === 'search') {
                resultMessage(error.message);

                $('preview-help').textContent =
                    '먼저 위 안내를 확인한 뒤 다시 검색해 주세요.';
            }

            const field = error.fieldId && $(error.fieldId);

            if (field) {
                field.setAttribute('aria-invalid', 'true');

                $(error.fieldId + '-error').textContent =
                    error.message;

                field.scrollIntoView({
                    block: 'center',
                    behavior: 'instant'
                });

                field.focus({
                    preventScroll: true
                });
            } else {
                local.scrollIntoView({
                    block: 'center',
                    behavior: 'smooth'
                });
            }
        } finally {
            stopInterval(progress);

            if (local.textContent.startsWith('처리 중 ·')) {
                local.textContent = '';
            }

            button.textContent = before;

            button.disabled =
                button.id === 'intake-send' &&
                (!intakeTurn || Boolean(intakeReady));
        }
    }

    function normalizeAnswer(value) {
        const text = value
            .replace(/\s+/g, '')
            .toLowerCase()
            .replace(/[ .!?。]+$/, '');

        return [
            '모름',
            '모르겠음',
            '모르겠습니다',
            '모르겠어요',
            '잘모르겠어요',
            '모른다'
        ].includes(text)
            ? 'unknown'
            : text;
    }

    function showIntake(data) {
        intakeAnswers = data.answers;
        intakeTurn = data.turn_id;
        intakeReady = data.status === 'ready' ? data.turn_id : null;

        $('intake-panel').classList.remove('hidden');
        $('intake-history').replaceChildren();

        for (const row of data.answers) {
            const p = document.createElement('p');
            p.textContent =
                'AI: ' + row.question + '\n답변: ' + row.answer;

            $('intake-history').append(p);
        }

        $('intake-answer').value = '';
        $('intake-send').disabled = data.status !== 'asking';

        $('intake-answer-box').classList.toggle(
            'hidden',
            data.status === 'ready'
        );

        if (data.status === 'asking') {
            $('intake-question').textContent = data.question;

            $('intake-feedback').textContent =
                data.question_origin === 'reviewed_question_fallback'
                    ? 'AI 응답이 지연되거나 질문을 확인하지 못해 기본 확인 질문을 표시했습니다. 실제 조건에 답해 주세요.'
                    : data.question_origin === 'llm_hypothesis_confirmation'
                        ? 'AI가 추정한 후보입니다. 실제 장비가 맞는지 확인해 주세요.'
                        : '';

            feedback(
                '작업조건을 더 확인하겠습니다. AI 질문에 답해 주세요.'
            );

            $('intake-answer').focus();
        } else {
            $('intake-question').textContent =
                '답변을 정리했습니다. 아래 작업조건을 확인한 뒤 공식 자료를 검색해 주세요.';

            $('work').value = data.work_text;
            $('confirmed').checked = false;

            $('classification').textContent =
                '조건 확인 완료 · 사용자 답변만 반영했습니다.';

            feedback(
                '조건 확인 완료. 날짜와 정리된 작업조건을 확인하고 공식 자료 검색을 눌러 주세요.'
            );

            $('work').scrollIntoView({
                block: 'center',
                behavior: 'smooth'
            });
        }
    }

    async function startIntake(message) {
        const generation = ++intakeGeneration;

        intakeAnswers = [];
        $('classification').textContent = '';

        intakeTurn = null;
        intakeReady = null;

        invalidate();

        $('confirmed').checked = false;
        $('intake-panel').classList.remove('hidden');

        $('intake-question').textContent =
            'AI가 필요한 작업조건을 확인하고 있습니다…';

        $('intake-answer-box').classList.add('hidden');
        $('intake-history').replaceChildren();

        const data = await call('intake', {message});

        if (generation !== intakeGeneration) {
            throw Error(
                '입력이 변경됐습니다. 변경한 내용으로 다시 확인해 주세요.'
            );
        }

        showIntake(data);
    }

    $('classify').onclick = () =>
        busy(
            $('classify'),
            () => startIntake($('message').value)
        );

    $('intake-send').onclick = () =>
        busy($('intake-send'), async () => {
            if (intakePending) return;

            const generation = intakeGeneration;
            const answer = $('intake-answer').value.trim();

            if (!answer) {
                throw Error('AI 질문에 대한 답변을 입력해 주세요.');
            }

            intakePending = true;
            $('intake-answer').disabled = true;

            let data;

            try {
                data = await call('intake', {
                    turn_id: intakeTurn,
                    answer
                });
            } finally {
                intakePending = false;
                $('intake-answer').disabled = false;
            }

            if (generation !== intakeGeneration) {
                throw Error('입력이 변경됐습니다. 다시 시작해 주세요.');
            }

            invalidate();
            showIntake(data);
        });

    listen($('message'), 'input', () => {
        $('classification').textContent = '';
        $('work').value = '';

        intakeGeneration++;
        intakeTurn = null;
        intakeReady = null;

        $('intake-panel').classList.add('hidden');
        $('confirmed').checked = false;

        invalidate();
    });

    $('search').onclick = () =>
        busy($('search'), async () => {
            const work =
                $('work').value.trim() ||
                $('message').value.trim();

            if (
                !intakeReady &&
                !/지게차|컨베이어|크레인|수동\s*대차|롤테이너|수작업/.test(work) &&
                !/(?:사용 장비|정확한 장비명):/.test(work)
            ) {
                await startIntake(work);

                $('search-feedback').textContent =
                    'AI가 추가 질문을 준비했습니다. 질문에 답하면 검색할 작업조건이 정리됩니다.';

                $('intake-panel').scrollIntoView({
                    block: 'center',
                    behavior: 'smooth'
                });

                return;
            }

            if (!$('confirmed').checked) {
                $('confirmed').focus();

                throw Error(
                    '검색이 아직 실행되지 않았습니다. 바로 위의 ‘위 작업조건을 직접 확인했습니다’에 체크한 뒤 검색해 주세요.'
                );
            }

            reset();
            $('preview').disabled = true;

            resultMessage('공식 자료를 검색하고 있습니다…');

            const data = await call('search', {
                work_text: $('work').value
            });

            measurement.sources();

            if (
                data.normalized_work_text &&
                data.normalized_work_text !== $('work').value
            ) {
                $('work').value = data.normalized_work_text;
                intakeReady = null;
            }

            $('results').replaceChildren();

            showRelatedResources(data);

            if (data.insufficient) {
                const p = document.createElement('p');
                p.className = 'warning';

                p.textContent =
                    '현재 조건으로는 작업별 교육 근거가 부족합니다. 먼저 아래 추가 질문에 답해 주세요. 진행자료만 선택하면 교육자료 작성 보류 안내만 출력합니다.';

                $('results').append(p);
                showCoverageQuestion(data);
            }

            const searchResults = [
                ...data.results,
                ...data.general_guides
            ].filter(row => {
                const title = (row.title || '')
                    .replace(/\s+/g, '')
                    .replace(/[·.ㆍ|()[\]-]/g, '');

                // TBM 교육시간 인정 안내 자료 제외
                const isTbmEducationTimeGuide =
                    title.includes('TBM') &&
                    title.includes('교육시간인정안내');

                return !isTbmEducationTimeGuide;
            });

                for (const row of searchResults) {
                    const card = document.createElement('article');
                    card.className = 'card';

                    const label = document.createElement('label');
                    label.className = 'check';

                    const check = document.createElement('input');
                    check.type = 'checkbox';
                    check.className = 'reference';
                    check.value = row.id;
                    check.disabled = !row.selectable;

                    check.onchange = () => {
                        $('preview-help').textContent =
                            '원문을 선택했습니다. 제목과 날짜를 확인하고 교육자료 생성 버튼을 눌러 주세요.';

                        stateCounter++;
                        prepared = false;
                        previewId = '';

                        $('save').disabled = true;

                        $('preview').disabled =
                            !root.querySelector('.reference:checked');

                        $('download').classList.add('hidden');
                    };

                    label.append(
                        check,
                        document.createTextNode(
                            row.tag + ' · ' + row.kind + ' | ' + row.title
                        )
                    );

                    const meta = document.createElement('p');
                    meta.className = 'meta';

                    meta.textContent =
                        row.publisher +
                        ' | ' +
                        (row.published || '발행일 확인 필요') +
                        ' | PDF ' +
                        row.page +
                        '쪽 | ' +
                        row.license +
                        '\n' +
                        row.limitation;

                    const link = document.createElement('a');
                    link.href = row.source_url;
                    link.target = '_blank';
                    link.rel = 'noopener noreferrer';
                    link.textContent = '공식 원문 열기';

                    // 공식 원문 내용 접기 / 펼치기
                    const excerptDetails =
                        document.createElement('details');

                    excerptDetails.className = 'tbm-reference-details';

                    const excerptSummary =
                        document.createElement('summary');

                    excerptSummary.textContent = '점검표 내용 확인하기';

                    const excerpt = document.createElement('pre');
                    excerpt.className = 'tbm-reference-excerpt';
                    excerpt.textContent = row.text;

                    excerptDetails.append(excerptSummary, excerpt);

                    card.append(
                        label,
                        meta,
                        link,
                        excerptDetails
                    );

                    $('results').append(card);
                }

                $('preview').disabled = true;

                $('search-feedback').textContent = '';

                $('preview-help').textContent = data.insufficient
                    ? '공통 TBM 자료는 열람용입니다. 교육자료 생성은 위 선택지로 작업방식을 확인해 직접 근거를 찾은 뒤 진행합니다.'
                    : '원문 선택 → 제목·날짜 확인 → 교육자료 생성 → 내용 검토·저장 순서입니다.';

                $('results').scrollIntoView({
                    block: 'start',
                    behavior: 'smooth'
                });
            }
        )
            ;

            $('preview').onclick = () =>
                busy($('preview'), async () => {
                    if (!$('date').value) {
                        throw fieldError(
                            'date',
                            '교육자료에 표시할 작업 날짜를 입력해 주세요.'
                        );
                    }

                    if (!$('title').value.trim()) {
                        throw fieldError(
                            'title',
                            '교육자료 제목을 입력해 주세요.'
                        );
                    }

                    const stamp = stateCounter;

                    feedback(
                        ''
                    );

                    const data = await call('preview', payload());

                    if (stamp !== stateCounter) {
                        throw Error(
                            ''
                        );
                    }

                    showSourceReview(data);

                    previewId = data.preview_id;
                    prepared = data.education_ready === true;

                    $('save').disabled = !prepared;

                    requestId = crypto.randomUUID();

                    feedback(data.notice);

                    root.dispatchEvent(
                        new CustomEvent('tbm:preview-ready')
                    );
                    measurement.review();
                });

            $('save').onclick = () =>
                busy($('save'), async () => {
                    if (!prepared) {
                        throw Error('먼저 초안을 준비해 주세요.');
                    }

                    const data = await call('documents', {
                        ...payload(),
                        preview_id: previewId,
                        reviewed: false,
                        review_text: '',
                        expected_version: version,
                        document_id: documentId,
                        request_id: requestId,
                        measurement_context: measurement.context()
                    });

                    measurement.saved();

                    documentId = data.tbm_id;
                    version = data.version;

                    $('saved').textContent =
                        '저장 완료 · 버전 ' +
                        version +
                        ' · ' +
                        documentId;

                    $('download').href =
                        apiUrl(
                            'documents/' +
                            documentId +
                            '/export.pptx?version=' +
                            version
                        );

                    $('download').classList.remove('hidden');

                    requestId = crypto.randomUUID();

                    feedback(
                        'MySQL 저장 완료. 저장된 버전의 PPTX를 다운로드할 수 있습니다.'
                    );
                });

            call('status')
                .then(data => {
                    token = data.token;

                    $('status').textContent =
                        '연결됨 · ' +
                        data.database +
                        ' · 공식 문서 ' +
                        data.documents +
                        '건 / 발췌 ' +
                        data.passages +
                        '건 · ' +
                        data.model +
                        ' · ' +
                        (data.intake_prompt_version || data.prompt_version);
                })
                .catch(error => feedback(error.message));

            return () => {
                measurement.leave();
                active = false;

                for (const controller of controllers) {
                    controller.abort();
                }

                for (const id of intervals) {
                    clearInterval(id);
                }

                for (const remove of listeners) {
                    remove();
                }

                for (const node of root.querySelectorAll('*')) {
                    node.onclick = null;
                    node.onchange = null;
                }
            };
        }
