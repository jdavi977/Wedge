import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { PrimaryButton, LogoMark } from "./atoms";

export default function SiteHeader() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  // Viewing a run keeps "New Run" highlighted.
  const runFlowActive = pathname.startsWith("/runs") && pathname !== "/runs/all";

  return (
    <header className="tie-header">
      <NavLink to="/" className="tie-brand">
        <span>Wedge</span>
      </NavLink>

      <nav className="tie-nav" aria-label="Primary">
        <NavLink to="/" end className={({ isActive }) => `tie-nav-link${isActive ? " active" : ""}`}>
          Home
        </NavLink>
        <NavLink to="/runs/new" className={`tie-nav-link${runFlowActive ? " active" : ""}`}>
          New Run
        </NavLink>
        <NavLink to="/runs/all" className={({ isActive }) => `tie-nav-link${isActive ? " active" : ""}`}>
          All Runs
        </NavLink>
        <PrimaryButton className="tie-header-cta" size="sm" onClick={() => navigate("/runs/new")}>
          Start a run
        </PrimaryButton>
      </nav>
    </header>
  );
}
