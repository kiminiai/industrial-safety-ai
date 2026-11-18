export function createReviewLinks({storage,key,flushEvents,eventStatus,send,isOwner}) {
    const valid = v => v && /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(v.attempt_id) &&
        /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$/.test(v.assessment_id) &&
        Number.isSafeInteger(v.assessment_version) && v.assessment_version>0 && v.assessment_version<=2147483647;
    let pending=[];
    try { const value=JSON.parse(storage?.getItem(key));if(Array.isArray(value))pending=value.filter(valid).slice(0,100); } catch {}
    let draining=null;
    const persist=()=>{try{storage?.setItem(key,JSON.stringify(pending));}catch{}};
    async function flush() {
        if(draining)return draining;
        draining=(async()=>{
            if(!isOwner())return false;
            await flushEvents();
            if(!isOwner() || eventStatus().pending || eventStatus().lost)return false;
            while(pending.length && isOwner()) {
                const item=pending[0];
                try { const result=await send(item);if(result.attempt_id!==item.attempt_id || result.assessment_id!==item.assessment_id || result.assessment_version!==item.assessment_version)return false; }
                catch{return false;}
                pending=pending.filter(v=>v.attempt_id!==item.attempt_id);persist();
            }
            return !pending.length;
        })();
        try{return await draining;}finally{draining=null;}
    }
    return {flush,pending:()=>pending.length,enqueue(value){
        if(!valid(value))return Promise.resolve(false);
        const old=pending.find(v=>v.attempt_id===value.attempt_id);
        if(old && (old.assessment_id!==value.assessment_id || old.assessment_version!==value.assessment_version))return Promise.resolve(false);
        if(!old){if(pending.length>=100)return Promise.resolve(false);pending.push({...value});persist();}
        return flush();
    }};
}
