// Presentation-only grouping. Never rewrite source passages or API reference IDs.
let referenceTextId = 0;
const layoutObservers = new WeakMap();

const normalized = value => String(value ?? '').normalize('NFC').replace(/\s+/gu, ' ').trim();

function documentKey(row) {
    if (row.document_id && row.pdf_sha256) return JSON.stringify(['snapshot', row.document_id, row.pdf_sha256]);
    if (row.document_id && row.source_url) {
        return JSON.stringify(['source', row.document_id, String(row.source_url).split('#')[0], row.published ?? '']);
    }
    // A shared display title alone cannot establish that two sources are one PDF.
    return JSON.stringify(['unresolved', row.id]);
}

export function groupReferences(rows) {
    const groups = new Map();
    for (const row of rows) {
        const key = documentKey(row);
        if (!groups.has(key)) groups.set(key, {document: row, rows: [], duplicateReferenceIds: [], fingerprints: new Set()});
        const group = groups.get(key);
        // Different pages, numbers, negation and selection eligibility stay distinct.
        const fingerprint = JSON.stringify([row.page, normalized(row.text), row.tag, row.kind, Boolean(row.selectable)]);
        if (normalized(row.text) && group.fingerprints.has(fingerprint)) {
            group.duplicateReferenceIds.push(row.id);
            continue;
        }
        group.fingerprints.add(fingerprint);
        group.rows.push(row);
    }
    return [...groups.values()].map(({fingerprints, ...group}) => group);
}

export function renderReferenceGroups(target, rows, onChange) {
    layoutObservers.get(target)?.disconnect();
    const doc = target.ownerDocument;
    const view = doc.defaultView;
    const measurements = [];
    const measure = () => measurements.forEach(({text, button, item}) => {
        if (!text.isConnected || !text.clientWidth) return;
        const twoLines = parseFloat(view.getComputedStyle(text).lineHeight) * 2;
        const overflow = text.scrollHeight > twoLines + 1;
        button.hidden = !overflow;
        if (!overflow) {
            item.classList.remove('is-expanded');
            button.setAttribute('aria-expanded', 'false');
            button.children[0].textContent = '전체보기';
            button.children[1].textContent = '›';
        }
    });
    const textElement = (tag, text, className) => {
        const node = doc.createElement(tag);
        node.textContent = text;
        if (className) node.className = className;
        return node;
    };
    const groups = groupReferences(rows);
    for (const group of groups) {
        const first = group.document;
        const card = doc.createElement('article');
        card.className = 'card tbm-reference-document';
        card.append(textElement('h3', first.title || '공식 참고자료', 'tbm-reference-document-title'));
        card.append(textElement('p', `${first.publisher || ''} · ${first.published || '발행일 확인 필요'} · 점검 항목 ${group.rows.length}개`, 'meta'));
        const link = textElement('a', '공식 원문 열기');
        link.href = first.source_url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        card.append(link);
        const limitations = [...new Set(group.rows.map(row => row.limitation).filter(Boolean))];
        for (const value of limitations) card.append(textElement('p', value, 'meta'));
        const rights = [...new Set(group.rows.map(row => row.license).filter(Boolean))];
        if (rights.length) {
            const details = doc.createElement('details');
            details.className = 'tbm-reference-details tbm-reference-rights';
            details.append(textElement('summary', '자료 이용 안내'));
            for (const value of rights) details.append(textElement('p', value, 'meta'));
            card.append(details);
        }
        group.rows.forEach((row, index) => {
            const item = doc.createElement('div');
            item.className = 'tbm-reference-item';
            const label = doc.createElement('label');
            label.className = 'check';
            const check = doc.createElement('input');
            check.type = 'checkbox';
            check.className = 'reference';
            check.value = row.id;
            check.disabled = !row.selectable;
            check.onchange = onChange;
            const preview = String(row.text ?? '');
            const text = textElement('span', `점검 항목 ${index + 1} · ${preview}`);
            text.id = `tbm-reference-text-${++referenceTextId}`;
            label.append(check, text);
            const button = doc.createElement('button');
            button.type = 'button';
            button.className = 'tbm-reference-view-all';
            button.hidden = true;
            button.setAttribute('aria-expanded', 'false');
            button.setAttribute('aria-controls', text.id);
            const caption = textElement('span', '전체보기');
            const arrow = textElement('span', '›', 'tbm-reference-view-arrow');
            arrow.setAttribute('aria-hidden', 'true');
            button.append(caption, arrow);
            button.onclick = () => {
                const expanded = item.classList.toggle('is-expanded');
                button.setAttribute('aria-expanded', String(expanded));
                caption.textContent = expanded ? '접기' : '전체보기';
                arrow.textContent = expanded ? '⌃' : '›';
            };
            item.append(label, button, textElement('p', `${row.tag} · ${row.kind} · PDF ${row.page}쪽`, 'meta tbm-reference-item-meta'));
            measurements.push({text, button, item});
            card.append(item);
        });
        target.append(card);
    }
    const observer = view?.ResizeObserver ? new view.ResizeObserver(measure) : null;
    if (observer) {
        measurements.forEach(({text}) => observer.observe(text));
        layoutObservers.set(target, observer);
    }
    view?.requestAnimationFrame(measure);
    doc.fonts?.ready.then(measure);
    return groups;
}
