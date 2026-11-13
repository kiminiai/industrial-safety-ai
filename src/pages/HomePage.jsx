import {useNavigate} from 'react-router-dom';
import {capabilities} from '../api/connection';

export default function HomePage() {
    const navigate = useNavigate(), c = capabilities();
    return <div><h1 className="page-title">안녕하세요!</h1><p className="page-description">SafeMate 산업 안전 관리 서비스입니다.</p>
        <div className="home-banner"><h2>위험성평가 작성을 시작하세요.</h2><p>참고자료 검색부터 담당자 검토와 서버 저장까지 연결합니다.</p></div>
        <p className="api-notice">{c?.storage === 'mysql' ? 'MySQL 연결' : '시험용 저장소 연결'} · {c?.search_connected ? '검색 연결' : '검색 미연결'} · {c?.model_connected ? '로컬 모델 설정됨' : '모델 미연결'}</p>
        <div className="home-actions">
            <div className="content-card"><h3>위험성평가 작성</h3>
                <button onClick={() => navigate('/assessment/new')}>작성 시작</button>
            </div>
            <div className="content-card"><h3>평가표 목록</h3>
                <button onClick={() => navigate('/assessments')}>목록 조회</button>
            </div>
        </div>
    </div>;
}
