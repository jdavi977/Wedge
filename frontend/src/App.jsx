import { useEffect } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import "./App.css";
import SiteHeader from "./components/SiteHeader";
import SiteFooter from "./components/SiteFooter";
import HomeV2 from "./HomeV2";
import NewRun from "./NewRun";
import RunResult from "./RunResult";
import AllRuns from "./AllRuns";

function App() {
  const { pathname } = useLocation();

  // Start each page at the top.
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [pathname]);

  return (
    <div className="tie-app-shell">
      <SiteHeader />

      <main className="tie-main">
        <Routes>
          <Route path="/" element={<HomeV2 />} />
          <Route path="/runs/new" element={<NewRun />} />
          <Route path="/runs/all" element={<AllRuns />} />
          <Route path="/runs/:id" element={<RunResult />} />
        </Routes>
      </main>

      <SiteFooter />
    </div>
  );
}

export default App;
