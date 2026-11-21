import React, {useState} from 'react';
import {createRoot} from 'react-dom/client';
import AssessmentChatLog from '../src/components/AssessmentChatLog';
import WorkDescriptionInput from '../src/components/WorkDescriptionInput';
import '../src/styles/pages.css';
import '../src/styles/mentor-chat.css';

function Preview() {
    const [text,setText]=useState('작업명:\n작업 내용:\n작업 조건:');
    const [messages,setMessages]=useState([{id:1,role:'assistant',content:'작업명, 작업 순서와 현장조건을 입력해 주세요.\n'+ '검토용 가상 안내입니다. 실제 검색·DB·모델에 연결되지 않습니다.\n'.repeat(12)}]);
    return <main style={{fontFamily:'sans-serif',maxWidth:560,margin:'0 auto',padding:12,boxSizing:'border-box',color:'#193875'}}>
        <h1 style={{fontSize:20}}>멘토링 UI 검토 전용</h1>
        <p>합성 화면 · 운영 미반영 · 실제 검색/저장 없음</p>
        <AssessmentChatLog messages={messages}/>
        <p>추천 위험요인·선택 데이터 영역은 대화 박스 밖에 유지됩니다.</p>
        <WorkDescriptionInput value={text} onChange={setText} busy={false}
            onSend={()=>setMessages(previous=>[...previous,{id:Date.now(),role:'user',content:text}])}/>
        <button type="button" onClick={()=>setMessages([])}>다음 단계 이동 성공 시 대화 정리 시험</button>
    </main>;
}
createRoot(document.getElementById('root')).render(<Preview/>);
