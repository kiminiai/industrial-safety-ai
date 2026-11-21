import {defineConfig} from 'vite';
import original from '../vite.config.js';

export default defineConfig(ctx=>{
    const base=original(ctx), calls=[];
    let searches=0,previews=0;
    const evidence={chunk_id:'review-chunk-1',management_id:'SYN-ONLY',source_name:'합성 검토 자료',text:'합성 작업조건·위험·예방조치',metadata:{work_step:'합성 운반',accident_type:'합성 접촉'}};
    const item={document_id:'DOC-REVIEW-1',candidate_id:'a'.repeat(64),risk_factor:'합성 운반 중 접촉 위험',citation_chunk_id:evidence.chunk_id,evidence,
        supporting_documents:[{document_id:'DOC-REVIEW-2',evidence:{...evidence,chunk_id:'review-chunk-2',text:'합성 보조 근거'}}]};
    const middleware={name:'synthetic-review-http-only',configureServer(server){
        server.middlewares.use(async(req,res,next)=>{
            const path=new URL(req.url,'http://127.0.0.1').pathname;
            if(!path.startsWith('/api/')&&path!=='/ready'&&path!=='/_review/stats')return next();
            if(!/^127\.0\.0\.1:5192$/.test(req.headers.host||'')){res.writeHead(403).end();return;}
            let raw='';for await(const chunk of req){raw+=chunk;if(raw.length>20000){res.writeHead(413).end();return;}}
            const body=raw?JSON.parse(raw):null;
            calls.push({path,method:req.method,body});
            const reply=(data,status=200)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(data));};
            if(path==='/_review/stats')return reply({calls,searches,previews});
            if(path==='/ready')return reply({status:'ready'});
            if(path==='/api/v1/capabilities')return reply({risk_candidates:{enabled:true},model_connected:true});
            if(path==='/api/v1/sites')return reply({items:[{site_id:'review-site',name:'합성 검토 현장'}]});
            if(path==='/api/v1/search/risk-candidates'){
                if(++searches===1)return reply({error:{message:'합성 검색 실패 — 입력 보존 확인'}},503);
                return reply({contract_version:'risk-candidates-v1',items:[item],query:body.query,search_fingerprint:'b'.repeat(64)});
            }
            if(path==='/api/v1/drafts')return reply({run_id:'review-run',status:'draft',data:{candidates:[{hazard:'합성 운반 중 접촉 위험',proposed_reduction_measures:['합성 제안 조치'],citation_chunk_ids:['review-chunk-1']}]}});
            if(path==='/api/v1/drafts/review-run/assessment-preview'){
                if(++previews===1)return reply({error:{message:'합성 미리보기 실패 — 대화·선택 보존 확인'}},503);
                return reply({payload:{site_id:'review-site',title:'합성 검토',tasks:[{name:'합성 운반',risk_items:[{hazard:'합성 운반 중 접촉 위험',origin_run_id:'review-run',current_measures:null,current_measure_items:[],measures:[]}]}]},review:{}});
            }
            return reply({error:{message:'검토 환경에 없는 요청'}},404);
        });
    }};
    return {...base,plugins:[...base.plugins,middleware],server:{host:'127.0.0.1',port:5192,strictPort:true,cors:false,proxy:{}}};
});
