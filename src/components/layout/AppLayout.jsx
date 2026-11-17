
import { Outlet, useLocation } from "react-router-dom";
import {useEffect} from 'react';
import {telemetry} from '../../telemetry';
import Sidebar from "./Sidebar";
import Header from "./Header";

function AppLayout() {
  const {pathname}=useLocation();
  useEffect(()=>{
    if(!['/assessment/new','/assessment/draft','/assessment/confirm','/tbm'].includes(pathname))telemetry.leave();
  },[pathname]);
  return (
    <div className={`app-frame${pathname === '/kpi' ? ' kpi-frame' : ''}`}>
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
