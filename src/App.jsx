import {accessToken} from './api/session.mjs';
import {publicDemo} from './api/public-demo.mjs';

import {useEffect, useState} from 'react';
import {Navigate, Route, Routes} from 'react-router-dom';
import TbmManagementPage from './pages/TbmManagementPage';
import AppLayout from './components/layout/AppLayout';
import HomePage from './pages/HomePage';
import TaskInputPage from './pages/TaskInputPage';
import AssessmentDraftPage from './pages/AssessmentDraftPage';
import AssessmentConfirmPage from './pages/AssessmentConfirmPage';
import AssessmentListPage from './pages/AssessmentListPage';
import AssessmentHistoryPage from './pages/AssessmentHistoryPage';
import FieldReviewPage from './pages/FieldReviewPage';
import ObservationSessionPage from './pages/ObservationSessionPage';
import TBMPage from './pages/TBMPage';
import TbmReferencePage from './pages/TbmReferencePage';
import LoginPage from './pages/LoginPage';
import KpiMeasurementPage from './pages/KpiMeasurementPage';

import {connectBackend, errorMessage, restoreSession} from './api/connection';
import './styles/api-integration.css';

export default function App() {
    const [, refreshAuth] = useState(0);
    useEffect(() => {
        const changed = () => refreshAuth(n => n + 1);
        window.addEventListener('safemate-auth-changed', changed);
        return () => window.removeEventListener('safemate-auth-changed', changed);
    }, []);
    const [connected, setConnected] = useState(false);
    const [error, setError] = useState('');
    const [attempt, setAttempt] = useState(0);

    useEffect(() => {
        let active = true;

        connectBackend()
            .then(() => restoreSession())
            .then(() => {
                if (active) setConnected(true);
            })
            .catch(reason => {
                if (active) setError(errorMessage(reason));
            });

        return () => {
            active = false;
        };
    }, [attempt]);

    if (!connected) {
        return (
            <main className="api-notice">
                {error ? (
                    <>
                        <p role="alert">{error}</p>
                        <button onClick={() => {
                            setError('');
                            setAttempt(n => n + 1);
                        }}>
                            다시 연결
                        </button>
                    </>
                ) : (
                    <p role="status">저장 서버 연결 중…</p>
                )}
            </main>
        );
    }

    return (
        <Routes>
            <Route path="/" element={publicDemo ? <Navigate to="/homepage" replace/> : <LoginPage/>}/>
            <Route element={accessToken() ? <AppLayout/> : <Navigate to="/" replace/>}>
                <Route path="/homepage" element={<HomePage/>}/>
                <Route path="/assessment/new" element={<TaskInputPage/>}/>
                <Route path="/assessment/draft" element={<AssessmentDraftPage/>}/>
                <Route path="/assessment/confirm" element={<AssessmentConfirmPage/>}/>
                <Route path="/assessments" element={<AssessmentListPage/>}/>
                <Route path="/assessments/:id/history" element={<AssessmentHistoryPage/>}/>
                <Route path="/assessments/:id/reviews/:version" element={<FieldReviewPage/>}/>
                <Route path="/observations/new"
                       element={sessionStorage.getItem('userRole') === 'developer' ? <ObservationSessionPage/> :
                           <Navigate to="/homepage" replace/>}/>
                <Route path="/tbm" element={<TbmReferencePage/>}/>
                <Route path="/tbm-classic" element={<TBMPage/>}/>
                <Route path="/kpi" element={<KpiMeasurementPage/>}/>
                <Route path="/tbm" element={<TbmReferencePage/>}/>
                <Route path="/tbm-management" element={<TbmManagementPage/>}/>
            </Route>

            {/* 잘못된 경로 */}
            <Route path="*" element={<Navigate to="/" replace/>}/>
        </Routes>
    );
}
