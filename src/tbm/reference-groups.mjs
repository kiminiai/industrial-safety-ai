// Presentation-only grouping. Never rewrite source passages or API reference IDs.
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
    const doc = target.ownerDocument;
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
            const item = doc.createElement('section');
            item.className = 'tbm-reference-item';
            const label = doc.createElement('label');
            label.className = 'check';
            const check = doc.createElement('input');
            check.type = 'checkbox';
            check.className = 'reference';
            check.value = row.id;
            check.disabled = !row.selectable;
            check.onchange = onChange;
            const excerpt = normalized(row.text).replace(/^\d+[.)]\s*/u, '');
            const preview = excerpt.length > 70 ? excerpt.slice(0,70) + '…' : excerpt;
            label.append(check, textElement('span', `점검 항목 ${index + 1} · ${preview}`));
            const details = doc.createElement('details');
            details.className = 'tbm-reference-details';
            details.append(textElement('summary', '점검표 내용 확인하기'), textElement('pre', row.text, 'tbm-reference-excerpt'));
            item.append(label, textElement('p', `${row.tag} · ${row.kind} · PDF ${row.page}쪽`, 'meta'), details);
            card.append(item);
        });
        target.append(card);
    }
    return groups;
}
