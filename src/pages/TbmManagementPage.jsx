
import { useEffect, useRef } from 'react';
import { mountTbmManagement } from '../tbm/management-controller.mjs';
import '../styles/tbm-management.css';

export default function TbmManagementPage() {
    const root = useRef(null);

    useEffect(() => {
        const element = root.current;
        if (!element) return;

        const unmount = mountTbmManagement(element);

        return () => {
            unmount?.();
        };
    }, []);

    return (
        <div className="tbm-management-page" ref={root}>
            <main className="tbm-management-content">

                {/* 페이지 제목 */}
                <div className="tbm-management-intro">
                    <span className="tbm-eyebrow">
                        TOOLBOX · TBM
                    </span>

                    <h1>TBM 자료 관리</h1>

                    <p>
                        저장된 TBM 자료를 확인하고,
                        교육자료를 다시 다운로드할 수 있습니다.
                    </p>
                </div>

                {/* 상태 메시지 */}
                <div
                    id="management-feedback"
                    className="tbm-management-feedback"
                    role="status"
                    aria-live="polite"
                />

                {/* 저장 자료 목록 */}
                <section className="tbm-management-card">
                    <div className="tbm-management-card-heading">
                        <div>
                            <span className="tbm-section-label">
                                SAVED DOCUMENTS
                            </span>

                            <h2>저장한 TBM 자료</h2>

                            <p>
                                저장된 자료의 상세 내용과 PPTX 파일을 확인할 수 있습니다.
                            </p>
                        </div>

                        <button
                            id="refresh"
                            type="button"
                            className="tbm-button tbm-button-secondary"
                        >
                            목록 새로고침
                        </button>
                    </div>

                    <div
                        id="documents"
                        className="tbm-management-documents"
                    >
                        <p className="empty">
                            저장된 자료를 불러오는 중입니다.
                        </p>
                    </div>
                </section>

                {/* 자료 상세 */}
                <section className="tbm-management-card">
                    <div className="tbm-management-card-heading">
                        <div>
                            <span className="tbm-section-label">
                                DOCUMENT DETAIL
                            </span>

                            <h2>자료 상세 확인</h2>

                            <p>
                                목록에서 상세 보기를 선택하면 저장된 작업조건과
                                검토 내용을 확인할 수 있습니다.
                            </p>
                        </div>
                    </div>

                    <div
                        id="document-detail"
                        className="tbm-management-detail"
                    >
                        <p className="empty">
                            확인할 자료를 선택해 주세요.
                        </p>
                    </div>
                </section>

                {/* 공식 자료 */}
                <section className="tbm-management-card">
                    <div className="tbm-management-card-heading">
                        <div>
                            <span className="tbm-section-label">
                                REFERENCE LIBRARY
                            </span>

                            <h2>공식 참고자료</h2>

                            <p>
                                TBM 자료 생성에 활용되는 공식 원문 자료입니다.
                            </p>
                        </div>
                    </div>

                    <div
                        id="resource-library"
                        className="tbm-management-resource-library"
                    >
                        자료 목록 확인 중…
                    </div>
                </section>

                <div className="hidden" aria-hidden="true">
                    <p id="status" />
                </div>
            </main>

            <footer className="tbm-footer">
                공식 자료: 고용노동부 · 대한민국 정책브리핑 · 국가법령정보센터
                <br />
                준비자료 저장과 실제 교육 실시를 구분합니다.
            </footer>
        </div>
    );
}
