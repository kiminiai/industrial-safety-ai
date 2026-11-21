// An explicit absence is a supplied fact, never a guessed transport method.
export function equipmentAbsenceConfirmed(work) {
    const rows = String(work ?? '').normalize('NFC').split(/\r?\n/);
    const answers = rows.map(line => line.match(/^\s*(?:사용\s*장비|장비)\s*[:：]\s*(.*?)\s*$/u)).filter(Boolean);
    if (!answers.length) return false;
    return /^(?:장비\s*없음|없음|없습니다|사용\s*안\s*함|사용하지\s*않음)[.!]?$/u.test(answers.at(-1)[1]);
}
export function coverageGuidance(data, work) {
    if (!data.insufficient) return {askEquipment: false, warning: '', help: ''};
    if (equipmentAbsenceConfirmed(work)) return {
        askEquipment: false,
        warning: '장비 없음으로 확인했습니다. 장비를 다시 묻지 않습니다. 현재 작업조건에 연결할 수 있는 작업별 원문 근거를 찾지 못해 교육자료 생성을 보류합니다.',
        help: '공통 TBM 자료는 열람할 수 있습니다. 실제 물품·적재 방법 등 추가로 확인한 사실이 있으면 작업조건을 수정해 다시 검색해 주세요. 장비나 안전수칙을 임의로 추가하지 않습니다.'
    };
    return {askEquipment: true,
        warning: '현재 조건으로는 작업별 교육 근거가 부족합니다. 먼저 아래 추가 질문에 답해 주세요. 진행자료만 선택하면 교육자료 작성 보류 안내만 출력합니다.',
        help: '공통 TBM 자료는 열람용입니다. 교육자료 생성은 위 선택지로 작업방식을 확인해 직접 근거를 찾은 뒤 진행합니다.'};
}
