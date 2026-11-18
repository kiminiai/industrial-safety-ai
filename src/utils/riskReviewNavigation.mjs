export const reviewKey=(taskIndex,riskIndex)=>`${taskIndex}:${riskIndex}`;
export const reviewSignature=(task,risk)=>JSON.stringify([task.name,task.description,task.conditions,risk]);
export function reviewSteps(payload,confirmed={}) {
    return (payload.tasks||[]).flatMap((task,t)=>(task.risk_items||[]).map((risk,r)=>({
        taskIndex:t,riskIndex:r,key:reviewKey(t,r),
        confirmed:confirmed[reviewKey(t,r)]===reviewSignature(task,risk)
    })));
}
export function nextUnconfirmed(steps,taskIndex,riskIndex) {
    const position=steps.findIndex(s=>s.taskIndex===taskIndex&&s.riskIndex===riskIndex);
    if(position<0)return null;
    return [...steps.slice(position+1),...steps.slice(0,position)].find(s=>!s.confirmed)||null;
}
export function removeReviewAt(confirmed,taskIndex,riskIndex) {
    return Object.fromEntries(Object.entries(confirmed).flatMap(([key,value])=>{
        const [t,r]=key.split(':').map(Number);
        return t!==taskIndex?[[key,value]]:r===riskIndex?[]:[[reviewKey(t,r>riskIndex?r-1:r),value]];
    }));
}
