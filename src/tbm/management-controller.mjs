
export function mountTbmManagement(root) {
    let active = true;
    let token = '';

    const controllers = new Set();

    const $ = (id) => root.querySelector('#' + id);
    const apiUrl = (path) => '/tbm/api/' + path;

    async function request(path) {
        if (!active) {
            throw new DOMException('Unmounted', 'AbortError');
        }

        const controller = new AbortController();
        controllers.add(controller);

        try {
            const response = await fetch(apiUrl(path), {
                method: 'GET',
                headers: {
                    'Content-Type': 'application/json',
                    'X-TBM-Token': token,
                },
                signal: controller.signal,
            });

            if (!active) {
                throw new DOMException('Unmounted', 'AbortError');
            }

            if (!response.ok) {
                let error;

                try {
                    error = await response.json();
                } catch {
                    error = {
                        detail: '요청이 거절되었습니다.',
                    };
                }

                throw Error(
                    typeof error.detail === 'string'
                        ? error.detail
                        : '자료를 불러오지 못했습니다.'
                );
            }

            return response.json();
        } finally {
            controllers.delete(controller);
        }
    }

    function message(text, type = 'info') {
        const area = $('management-feedback');
        if (!area) return;

        area.textContent = text;
        area.dataset.type = type;
    }

    function resourceLinks(target, resources, title) {
        const details = document.createElement('details');
        details.className = 'management-resource-details';

        const summary = document.createElement('summary');
        summary.textContent = `${title} · ${resources.length}건`;

        details.append(summary);

        for (const item of resources || []) {
            const p = document.createElement('p');

            const a = document.createElement('a');
            a.textContent = item.title;
            a.href = item.url;
            a.target = '_blank';
            a.rel = 'noopener noreferrer';

            const note = document.createElement('small');
            note.textContent =
                ` — ${item.publisher} | ${item.rights_status}`;

            p.append(a, note);
            details.append(p);
        }

        target.append(details);
    }

    function renderEmpty(target, text) {
        const p = document.createElement('p');
        p.className = 'empty';
        p.textContent = text;
        target.replaceChildren(p);
    }

    async function showDetail(id, button) {
        const area = $('document-detail');

        try {
            button.disabled = true;
            button.textContent = '불러오는 중…';

            const saved = await request(
                'documents/' + encodeURIComponent(id)
            );

            area.replaceChildren();

            const heading = document.createElement('h3');
            heading.textContent = saved.input.title;

            const info = document.createElement('p');
            info.className = 'management-detail-meta';
            info.textContent =
                `작업 날짜: ${saved.input.work_date || '-'} · 버전: ${saved.version}`;

            const work = document.createElement('div');
            work.className = 'management-detail-section';

            const workTitle = document.createElement('h4');
            workTitle.textContent = '작업조건';

            const workText = document.createElement('pre');
            workText.textContent = saved.input.work_text || '-';

            work.append(workTitle, workText);

            const education = document.createElement('div');
            education.className = 'management-detail-section';

            const educationTitle = document.createElement('h4');
            educationTitle.textContent = '교육자료 내용';

            const educationText = document.createElement('pre');

            const reviewSection = saved.education?.sections?.find(
                section => section.kind === 'review_note'
            );

            educationText.textContent = reviewSection?.text || '저장된 검토 내용이 없습니다.';

            education.append(educationTitle, educationText);

            const download = document.createElement('a');
            download.className = 'tbm-button tbm-button-primary';
            download.textContent = 'PPTX 다운로드';
            download.href = apiUrl(
                'documents/' +
                encodeURIComponent(saved.tbm_id) +
                '/export.pptx?version=' +
                encodeURIComponent(saved.version)
            );

            area.append(
                heading,
                info,
                work,
                education,
                download
            );

            area.scrollIntoView({
                behavior: 'smooth',
                block: 'start',
            });

            message('저장된 TBM 자료를 불러왔습니다.');
        } catch (error) {
            if (error.name !== 'AbortError') {
                message(error.message, 'error');
            }
        } finally {
            button.disabled = false;
            button.textContent = '상세 보기';
        }
    }

    async function loadDocuments() {
        const area = $('documents');
        renderEmpty(area, '저장된 자료를 불러오는 중입니다.');

        try {
            const rows = await request('documents');

            area.replaceChildren();

            if (!rows.length) {
                renderEmpty(area, '저장된 TBM 자료가 없습니다.');
                return;
            }

            for (const row of rows) {
                const card = document.createElement('article');
                card.className = 'management-document-card';

                const info = document.createElement('div');
                info.className = 'management-document-info';

                const title = document.createElement('h3');
                title.textContent = row.title;

                const version = document.createElement('p');
                version.textContent = `저장 버전 v${row.version}`;

                info.append(title, version);

                const actions = document.createElement('div');
                actions.className = 'management-document-actions';

                const detailButton = document.createElement('button');
                detailButton.type = 'button';
                detailButton.className =
                    'tbm-button tbm-button-secondary';
                detailButton.textContent = '상세 보기';

                detailButton.onclick = () => {
                    showDetail(row.id, detailButton);
                };

                const download = document.createElement('a');
                download.className = 'tbm-button tbm-button-primary';
                download.textContent = 'PPTX 다운로드';
                download.href = apiUrl(
                    'documents/' +
                    encodeURIComponent(row.id) +
                    '/export.pptx?version=' +
                    encodeURIComponent(row.version)
                );

                actions.append(detailButton, download);
                card.append(info, actions);
                area.append(card);
            }

            message(`저장된 자료 ${rows.length}건을 불러왔습니다.`);
        } catch (error) {
            renderEmpty(area, '자료 목록을 불러오지 못했습니다.');
            message(error.message, 'error');
        }
    }

    async function loadResourceLibrary() {
        const area = $('resource-library');

        try {
            const data = await request('source-catalog');

            area.replaceChildren();

            const summary = document.createElement('p');
            summary.textContent =
                `생성용 본문: ${data.indexed_documents}문서 / ` +
                `${data.indexed_passages}개 항목`;

            area.append(summary);

            resourceLinks(
                area,
                data.resources,
                '물류 주제별 원문 자료'
            );
        } catch (error) {
            renderEmpty(area, '공식 자료 목록을 불러오지 못했습니다.');
            message(error.message, 'error');
        }
    }

    async function refresh() {
        const button = $('refresh');

        button.disabled = true;
        button.textContent = '새로고침 중…';

        try {
            await loadDocuments();
        } finally {
            button.disabled = false;
            button.textContent = '목록 새로고침';
        }
    }

    $('refresh').addEventListener('click', refresh);

    async function initialize() {
        try {
            const response = await fetch(apiUrl('status'));

            if (!response.ok) {
                throw Error('TBM 서버에 연결하지 못했습니다.');
            }

            const status = await response.json();
            token = status.token;

            $('status').textContent =
                `연결됨 · ${status.database} · 공식 문서 ` +
                `${status.documents}건 / 발췌 ${status.passages}건 · ` +
                `${status.model}`;

            await Promise.all([
                loadDocuments(),
                loadResourceLibrary(),
            ]);
        } catch (error) {
            message(error.message, 'error');
        }
    }

    initialize();

    return () => {
        active = false;

        for (const controller of controllers) {
            controller.abort();
        }

        $('refresh').removeEventListener('click', refresh);
    };
}
