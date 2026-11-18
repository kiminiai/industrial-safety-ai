// Static measurement codes only; route IDs remain outside event payloads.
export function servicePage(path) {
    if (/^\/assessments\/[^/]+\/reviews\/[1-9]\d*$/.test(path)) return {step:'saved_review',page:'assessment_saved_review'};
    if (/^\/assessments\/[^/]+\/history$/.test(path)) return {step:'assessment_history',page:'assessment_history'};
    return ({'/homepage':{step:'home',page:'home'},'/assessments':{step:'assessment_list',page:'assessment_list'},
        '/kpi':{step:'kpi_measurement',page:'kpi_measurement'},
        '/observations/new':{step:'work_observation',page:'work_observation'}})[path] ?? null;
}

export const ownsCoreFlow = path => ['/assessment/new','/assessment/draft','/assessment/confirm','/tbm','/tbm-classic'].includes(path);
