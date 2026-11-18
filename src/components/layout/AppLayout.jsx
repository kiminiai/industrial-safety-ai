
import { Outlet, useLocation } from "react-router-dom";
import {useLayoutEffect} from 'react';
import {telemetry} from '../../telemetry';
import {servicePage,ownsCoreFlow} from '../../telemetry/service-pages.mjs';
import Sidebar from "./Sidebar";
import Header from "./Header";

function AppLayout() {
  const {pathname}=useLocation();
  useLayoutEffect(()=>{
    const page=servicePage(pathname);
    if(page){
      telemetry.enter('service',page.step,{fresh:true});telemetry.pageEnter(page.page);
      return ()=>telemetry.leave();
    }
    if(!ownsCoreFlow(pathname))telemetry.leave();
  },[pathname]);
  return (
    <div className={`app-frame${pathname === '/kpi' ? ' kpi-frame' : ''}`} onClickCapture={e=>{
      const control=e.target.closest?.('[data-telemetry-target]');
      if(control && !control.matches(':disabled'))telemetry.buttonClick(control.dataset.telemetryTarget);
    }}>
      <Sidebar />

      <div className="main-area">
        <Header />

        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export default AppLayout;
