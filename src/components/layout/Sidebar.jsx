import { NavLink } from "react-router-dom";
import { useState } from "react";
import {capabilities} from '../../api/connection';
import {
  Home,
  ClipboardPenLine,
  FolderOpen,
  ShieldCheck,
  Timer,
  Menu,
    Presentation,
    Library
} from "lucide-react";

const menuItems = [
  { name: "홈", path: "/homepage", icon: Home },
  { name: "위험성 평가 작성", path: "/assessment/new", icon: ClipboardPenLine },
  { name: "평가표 목록", path: "/assessments", icon: FolderOpen },
  { name: "TBM 자료 생성", path: "/tbm", icon: Presentation },
    { name: "TBM 자료 관리", path: "/tbm-management", icon: Library },
  { name: "KPI 측정·검증", path: "/kpi", icon: Timer },
];

function Sidebar() {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <aside className={`sidebar ${isOpen ? "open" : "closed"}`}>
      <button
        className="menu-toggle"
        onClick={() => setIsOpen(!isOpen)}
        aria-label="메뉴 접기 및 펼치기"
      >
        <Menu size={22} />
      </button>

      <div className="sidebar-brand">
        <div className="brand-icon">
          <ShieldCheck size={23} />
        </div>
        {isOpen && <span>SafeMate</span>}
      </div>

      <nav className="sidebar-nav">
        {(capabilities()?.field_observations?.enabled ? [...menuItems,{name:'작업 관찰 시작',path:'/observations/new',icon:Timer}] : menuItems).map((item) => {
          if (['/kpi','/observations/new'].includes(item.path) && sessionStorage.getItem('userRole') !== 'developer') return null;
          const Icon = item.icon;

          return (
            <NavLink
              key={item.path}
              to={item.path}
              data-telemetry-target={'navigate_'+item.path.slice(1).replaceAll('/','_')}
              end={item.path === "/"}
              title={!isOpen ? item.name : ""}
              className={({ isActive }) =>
                `nav-item ${isActive ? "active" : ""}`
              }
            >
              <Icon size={19} />
              {isOpen && <span>{item.name}</span>}
            </NavLink>
          );
        })}
      </nav>

      {isOpen && (
        <div className="sidebar-footer">
          <span>산업 현장의 안전을</span>
          <span>더 스마트하게</span>
        </div>
      )}
    </aside>
  );
}

export default Sidebar;
