import {Routes, Route, Navigate, Outlet} from "react-router-dom";

import AppLayout from "./components/layout/AppLayout";
import LoginPage from "./pages/LoginPage";

import HomePage from "./pages/HomePage";
import TaskInputPage from "./pages/TaskInputPage";
import AssessmentDraftPage from "./pages/AssessmentDraftPage";
import AssessmentListPage from "./pages/AssessmentListPage";
import TBMPage from "./pages/TBMPage";
import AssessmentConfirmPage from "./pages/AssessmentConfirmPage";
import {isConnected} from './api/connection';
import './styles/api-integration.css';

// 로그인 여부 확인
function RequireAuth() {
    const userRole = sessionStorage.getItem("userRole");

    if (!userRole || !isConnected()) {
        return <Navigate to="/" replace/>;
    }

    return <Outlet/>;
}

function App() {
    return (
        <Routes>
            {/* 첫 접속 화면: 로그인 */}
            <Route path="/" element={<LoginPage/>}/>

            {/* 로그인한 사용자만 접근 가능 */}
            <Route element={<RequireAuth/>}>
                <Route element={<AppLayout/>}>
                    <Route path="/homepage" element={<HomePage/>}/>
                    <Route path="/assessment/new" element={<TaskInputPage/>}/>
                    <Route path="/assessment/draft" element={<AssessmentDraftPage/>}/>
                    <Route path="/assessment/confirm" element={<AssessmentConfirmPage/>}/>
                    <Route path="/assessments" element={<AssessmentListPage/>}/>
                    <Route path="/tbm" element={<TBMPage/>}/>
                </Route>
            </Route>

            {/* 잘못된 주소는 로그인 화면으로 */}
            <Route path="*" element={<Navigate to="/" replace/>}/>
        </Routes>
    );
}

export default App;
