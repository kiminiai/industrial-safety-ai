const documentFields = [
  ['title', '평가표 제목'], ['site_name', '현장'], ['site_location', '현장 위치'],
  ['author_name', '작성자'], ['assessment_date', '평가일'], ['document_state', '작성 상태'],
];
const taskFields = [['name', '작업명'], ['description', '작업 내용'], ['conditions', '작업조건']];
const riskFields = [
  ['hazard', '위험요인'], ['current_measures', '현재 안전보건조치'], ['measures', '추가 위험 감소 대책'],
  ['current_risk_level', '현재 위험성 수준'], ['expected_risk_level', '개선 후 위험성 수준'],
  ['assignee_name', '담당자'], ['assignee_department', '담당부서'],
  ['due_date', '개선 예정일'], ['completed_date', '완료일'],
];

function value(row, field) {
  if (field === 'measures') return (row?.measures ?? []).map(measure => measure.text);
  if (field === 'document_state') return ({draft:'작성 중', saved:'저장본'})[row?.document_state] ?? '';
  return row?.[field] ?? '';
}

function fieldChanges(oldRow, newRow, fields) {
  return fields.flatMap(([field, label]) => {
    const before = value(oldRow, field);
    const after = value(newRow, field);
    return JSON.stringify(before) === JSON.stringify(after) ? [] : [{label, before, after}];
  });
}

function indexBy(rows, key) {
  const index = new Map();
  for (const row of rows) {
    if (!row[key] || index.has(row[key])) throw new Error('저장 이력에서 항목을 구분할 수 없습니다.');
    index.set(row[key], row);
  }
  return index;
}

function compareRows(before, after, key, name, fields, group, changes, visit) {
  const older = indexBy(before, key);
  const newer = indexBy(after, key);
  const ambiguous = new Set();
  for (const rows of [before, after]) {
    const seen = new Set();
    for (const row of rows) {
      if (seen.has(row[name])) ambiguous.add(row[name]);
      seen.add(row[name]);
    }
  }
  const originalPosition = new Map(before.map((row,i) => [row[key],i+1]));
  const newPosition = new Map(after.map((row,i) => [row[key],i+1]));
  function displayName(row) {
    if (!ambiguous.has(row[name])) return row[name];
    const id = row[key];
    const position = originalPosition.has(id) ? '이전 '+originalPosition.get(id)+'번' : '이후 '+newPosition.get(id)+'번';
    return row[name]+' ('+position+')';
  }
  const oldOrder = [...older.keys()].filter(id => newer.has(id));
  const newOrder = [...newer.keys()].filter(id => older.has(id));
  if (oldOrder.some((id, i) => id !== newOrder[i])) {
    changes.push({title:group, kind:'변경', fields:[{label:'순서',
      before:oldOrder.map(id => displayName(older.get(id))), after:newOrder.map(id => displayName(newer.get(id)))}]});
  }
  for (const id of new Set([...newer.keys(), ...older.keys()])) {
    const oldRow = older.get(id);
    const newRow = newer.get(id);
    const title = group + ' · ' + displayName(newRow ?? oldRow);
    const details = fieldChanges(oldRow, newRow, fields);
    if (details.length) changes.push({title, kind:!oldRow ? '추가' : !newRow ? '제외' : '변경', fields:details});
    visit?.(oldRow, newRow, title);
  }
}

export function compareAssessments(before, after) {
  if (!before.assessment_id || before.assessment_id !== after.assessment_id || before.version >= after.version) {
    throw new Error('같은 평가표의 이전 버전과 이후 버전을 선택해 주세요.');
  }
  const changes = [];
  const details = fieldChanges(before, after, documentFields);
  if (before.site_id !== after.site_id && before.site_name === after.site_name) {
    details.push({label:'현장 식별번호', before:before.site_id, after:after.site_id});
  }
  if (details.length) changes.push({title:'평가표 정보', kind:'변경', fields:details});
  compareRows(before.tasks, after.tasks, 'task_id', 'name', taskFields, '작업', changes,
    (oldTask, newTask, title) => {
      compareRows(oldTask?.risk_items ?? [], newTask?.risk_items ?? [], 'risk_item_id', 'hazard',
        riskFields, title + ' / 위험요인', changes);
    });
  return changes;
}
