
import { NavLink } from "react-router-dom";
import {
  Home,
  ClipboardPenLine,
  FolderOpen,
  Settings,
  ShieldCheck,
} from "lucide-react";

const menuItems = [
  { name: "홈", path: "/", icon: Home },
  {
    name: "위험성 평가 작성",
    path: "/assessment/new",
    icon: ClipboardPenLine,
  },
  {
    name: "평가표 목록",
    path: "/assessments",
    icon: FolderOpen,
  },
  { name: "설정", path: "/settings", icon: Settings },
];

function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <div className="brand-icon">
          <ShieldCheck size={23} />
        </div>
        <span>SafeMate</span>
      </div>

      <nav className="sidebar-nav">
        {menuItems.map((item) => {
          const Icon = item.icon;

          return (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.path === "/"}
              className={({ isActive }) =>
                `nav-item ${isActive ? "active" : ""}`
              }
            >
              <Icon size={19} />
              <span>{item.name}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="sidebar-footer">
        <span>산업 현장의 안전을</span>
        <span>더 스마트하게</span>
      </div>
    </aside>
  );
}

export default Sidebar;
