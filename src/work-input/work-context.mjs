export const OPTIONS = {
  tasks: ['화물 운반', '상하차', '적재'],
  equipment: ['지게차', '핸드파레트', '수동 대차', '수작업', '장비 없음'],
  location: ['창고 내부', '야외 적재장', '차량 주변'],
  conditions: ['보행자와 동선 겹침', '화물을 높게 쌓음', '바닥이 젖음'],
};
export const emptyContext = () => ({tasks: [], equipment: [], location: '', conditions: [], customTask: '', customEquipment: '', customLocation: '', notes: ''});
const clean = (s, n) => typeof s === 'string' ? s.trim().slice(0, n) : '';
export function normalizeContext(value = {}) {
  const result = emptyContext();
  for (const key of ['tasks', 'equipment', 'conditions']) result[key] = OPTIONS[key].filter(x => Array.isArray(value[key]) && value[key].includes(x));
  if (result.equipment.includes('장비 없음')) result.equipment = ['장비 없음'];
  result.location = OPTIONS.location.includes(value.location) ? value.location : '';
  for (const [key, limit] of Object.entries({customTask:120, customEquipment:80, customLocation:80, notes:800})) result[key] = clean(value[key], limit);
  if (result.equipment.includes('장비 없음')) result.customEquipment = '';
  if (result.customLocation) result.location = '';
  return result;
}
export function toggleChoice(draft, key, option) {
  if (!OPTIONS[key]?.includes(option) || key === 'location') return draft;
  let values = draft[key].includes(option) ? draft[key].filter(x => x !== option) : [...draft[key], option];
  if (key === 'equipment' && option === '장비 없음' && values.includes(option)) values = [option];
  else if (key === 'equipment' && option !== '장비 없음') values = values.filter(x => x !== '장비 없음');
  return {...draft, [key]:values, ...(key === 'equipment' && values.includes('장비 없음') ? {customEquipment:''} : {})};
}
export function buildWorkContext(raw) {
  const draft = normalizeContext(raw);
  const title = [...draft.tasks, draft.customTask].filter(Boolean).join(' · ');
  const equipment = [...draft.equipment, draft.customEquipment].filter(Boolean).join(', ');
  const location = draft.customLocation || draft.location;
  const work = [title && `작업: ${title}`, equipment && `사용 장비: ${equipment}`, location && `작업 장소: ${location}`].filter(Boolean).join('\n');
  const conditions = [...draft.conditions, draft.notes].filter(Boolean).join('\n');
  const structuredText = [`작업명: ${title}`, `작업 내용: ${work}`, `작업 조건: ${conditions}`].join('\n');
  return {draft, title, work, conditions, structuredText, contextText:[work, conditions].filter(Boolean).join('\n')};
}
const storageKey = user => user ? `safemate:work-context:v1:${user}` : null;
export function saveContext(storage, user, draft, now = Date.now()) {
  try { if (storageKey(user)) storage.setItem(storageKey(user), JSON.stringify({version:1, at:now, draft:normalizeContext(draft)})); } catch { /* Optional session reuse must never block a search. */ }
}
export function loadContext(storage, user, now = Date.now()) {
  try {
    if (!storageKey(user)) return null;
    const saved = JSON.parse(storage.getItem(storageKey(user)));
    if (saved?.version !== 1 || !Number.isFinite(saved.at) || now < saved.at || now-saved.at > 86400000 || !saved.draft) return null;
    const draft = normalizeContext(saved.draft);
    return buildWorkContext(draft).title ? draft : null;
  } catch { return null; }
}
