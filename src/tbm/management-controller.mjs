
export function mountTbmManagement(root) {
    let active = true;
    let token = '';

    const controllers = new Set();

    // 페이지네이션 상태
    const PAGE_SIZE = 5;
    let documents = [];
    let currentPage = 1;

    const $ = (id) => root.querySelector('#' + id);
    const apiUrl = (path) => '/tbm/api/' + path;

    // 페이지네이션 영역 생성
    const pagination = document.createElement('nav');
    pagination.className = 'management-pagination';
    pagination.setAttribute('aria-label', 'TBM 자료 목록 페이지');

    $('documents').insertAdjacentElement('afterend', pagination);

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

    // 페이지네이션 버튼 생성
    function createPageButton(label, onClick, options = {}) {
        const button = document.createElement('button');

        button.type = 'button';
        button.className = 'management-page-button';
        button.textContent = label;

        if (options.active) {
            button.classList.add('is-active');
            button.setAttribute('aria-current', 'page');
        }

        if (options.disabled) {
            button.disabled = true;
        }

        button.addEventListener('click', onClick);

        return button;
    }

    // 페이지네이션 UI 렌더링
    function renderPagination() {
        pagination.replaceChildren();

        const totalItems = documents.length;
        const totalPages = Math.ceil(totalItems / PAGE_SIZE);

        // 자료가 5개 이하면 페이지네이션 숨김
        if (totalPages <= 1) {
            pagination.hidden = true;
            return;
        }

        pagination.hidden = false;

        // 이전 버튼
        pagination.append(
            createPageButton(
                '‹',
                () => changePage(currentPage - 1),
                {
                    disabled: currentPage === 1,
                }
            )
        );

        // 최대 5개의 페이지 번호 표시
        const visiblePages = 5;

        let startPage = Math.max(
            1,
            currentPage - Math.floor(visiblePages / 2)
        );

        let endPage = Math.min(
            totalPages,
            startPage + visiblePages - 1
        );

        startPage = Math.max(
            1,
            endPage - visiblePages + 1
        );

        for (let page = startPage; page <= endPage; page++) {
            pagination.append(
                createPageButton(
                    String(page),
                    () => changePage(page),
                    {
                        active: page === currentPage,
                    }
                )
            );
        }

        // 다음 버튼
        pagination.append(
            createPageButton(
                '›',
                () => changePage(currentPage + 1),
                {
                    disabled: currentPage === totalPages,
                }
            )
        );

        // 현재 표시 범위
        const startIndex = (currentPage - 1) * PAGE_SIZE + 1;
        const endIndex = Math.min(
            currentPage * PAGE_SIZE,
            totalItems
        );

        const count = document.createElement('span');
        count.className = 'management-page-count';
        count.textContent =
            `${startIndex}–${endIndex} / 총 ${totalItems}개`;

        pagination.append(count);
    }

    // 페이지 변경
    function changePage(page) {
        const totalPages = Math.ceil(documents.length / PAGE_SIZE);

        if (page < 1 || page > totalPages || page === currentPage) {
            return;
        }

        currentPage = page;
        renderDocuments();
    }

    // 현재 페이지 자료 렌더링
    function renderDocuments() {
        const area = $('documents');

        area.replaceChildren();

        const startIndex = (currentPage - 1) * PAGE_SIZE;

        const pageRows = documents.slice(
            startIndex,
            startIndex + PAGE_SIZE
        );

        for (const row of pageRows) {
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

        renderPagination();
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

            educationText.textContent =
                reviewSection?.text || '저장된 검토 내용이 없습니다.';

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

    // 전체 자료 불러오기
    async function loadDocuments() {
        const area = $('documents');

        renderEmpty(area, '저장된 자료를 불러오는 중입니다.');
        pagination.hidden = true;

        try {
            const rows = await request('documents');

            if (!active) return;

            documents = Array.isArray(rows) ? rows : [];

            // 새로고침 시 첫 페이지부터 시작
            currentPage = 1;

            if (!documents.length) {
                renderEmpty(area, '저장된 TBM 자료가 없습니다.');
                pagination.hidden = true;
                message('저장된 TBM 자료가 없습니다.');
                return;
            }

            renderDocuments();

            message(`저장된 자료 ${documents.length}건을 불러왔습니다.`);
        } catch (error) {
            if (error.name === 'AbortError') return;

            renderEmpty(area, '자료 목록을 불러오지 못했습니다.');
            pagination.hidden = true;
            message(error.message, 'error');
        }
    }

    async function loadResourceLibrary() {
        const area = $('resource-library');

        try {
            const data = await request('source-catalog');

            if (!active) return;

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
            if (error.name !== 'AbortError') {
                renderEmpty(area, '공식 자료 목록을 불러오지 못했습니다.');
                message(error.message, 'error');
            }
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

            if (!active) return;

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
            if (error.name !== 'AbortError') {
                message(error.message, 'error');
            }
        }
    }

    initialize();

    return () => {
        active = false;

        for (const controller of controllers) {
            controller.abort();
        }

        $('refresh').removeEventListener('click', refresh);
        pagination.remove();
    };
}
