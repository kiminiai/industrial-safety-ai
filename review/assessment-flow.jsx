import React from 'react';
import {createRoot} from 'react-dom/client';
import {BrowserRouter, Routes, Route} from 'react-router-dom';
import TaskInputPage from '../src/pages/TaskInputPage';
import AssessmentDraftPage from '../src/pages/AssessmentDraftPage';
import {connectBackend} from '../src/api/connection';
import '../src/styles/common.css';
import '../src/styles/layout.css';

// Uses the actual application components and API client. The special Vite
// configuration provides synthetic HTTP responses and has NO upstream proxy.
connectBackend().then(()=>createRoot(document.getElementById('root')).render(
    <BrowserRouter><div style={{height:'100dvh',display:'flex',flexDirection:'column',maxWidth:600,margin:'auto'}}>
        <strong style={{padding:8}}>회귀검토 전용 · 합성 HTTP · 운영/모델/DB 미연결</strong>
        <main className="main-content"><Routes>
            <Route path="/review/assessment-flow.html" element={<TaskInputPage/>}/>
            <Route path="/assessment/draft" element={<AssessmentDraftPage/>}/>
        </Routes></main>
    </div></BrowserRouter>));
