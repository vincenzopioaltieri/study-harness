import { useCallback, useEffect, useState } from "react";
import { fetchCourses, fetchDashboard } from "./api";
import type { CourseInfo, DashboardPayload, PathTabId, ViewId } from "./types";
import { SkillTreeView } from "./views/SkillTreeView";
import { StudySessionView } from "./views/StudySessionView";
import { TodayView } from "./views/TodayView";

const NAV_ITEMS: Array<{ id: ViewId; label: string }> = [
  { id: "today", label: "Oggi" },
  { id: "study", label: "Studia" },
  { id: "path", label: "Percorso" },
];

function parseLocationHash(): { view: ViewId; tab: PathTabId } {
  const raw = window.location.hash.replace(/^#/, "");
  if (raw === "study") return { view: "study", tab: "map" };
  if (raw === "path" || raw === "skill-tree") return { view: "path", tab: "map" };
  if (raw === "course" || raw === "exam") return { view: "path", tab: "exam" };
  return { view: "today", tab: "map" };
}

function buildDefaultSessionQueue(dash: DashboardPayload, preferredFirstId?: string): string[] {
  const all = dash.concepts;
  if (!all.length) return [];
  const due = all
    .filter((c) => c.due_status === "overdue" || c.due_status === "due")
    .map((c) => c.concept_id);
  const base = due.length > 0 ? due : all.slice(0, 5).map((c) => c.concept_id);

  if (!preferredFirstId) return base;
  const rest = base.filter((id) => id !== preferredFirstId);
  return [preferredFirstId, ...rest].slice(0, Math.max(5, base.length));
}

export function App() {
  const initialLoc = parseLocationHash();
  const [view, setView] = useState<ViewId>(initialLoc.view);
  const [pathTab, setPathTab] = useState<PathTabId>(initialLoc.tab);
  const [dark, setDark] = useState<boolean>(() => {
    const saved = localStorage.getItem("ts-theme");
    if (saved) return saved === "dark";
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
  });

  const [courses, setCourses] = useState<CourseInfo[]>([]);
  const [activeSlug, setActiveSlug] = useState<string>("");
  const [dashboard, setDashboard] = useState<DashboardPayload | null>(null);
  const [selectedConceptId, setSelectedConceptId] = useState<string | null>(null);
  const [openDrawerOnPath, setOpenDrawerOnPath] = useState<boolean>(false);
  const [sessionQueue, setSessionQueue] = useState<string[]>([]);
  const [baselineReadiness, setBaselineReadiness] = useState<number | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("ts-theme", dark ? "dark" : "light");
  }, [dark]);

  useEffect(() => {
    const onHash = () => {
      const next = parseLocationHash();
      setView(next.view);
      setPathTab(next.tab);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const navigate = useCallback((nextView: ViewId, nextTab?: PathTabId) => {
    setView(nextView);
    if (nextTab) setPathTab(nextTab);
    const hash = nextView === "path" && nextTab === "exam" ? "exam" : nextView;
    if (window.location.hash !== `#${hash}`) {
      window.location.hash = hash;
    }
  }, []);

  const reloadCourses = useCallback(
    async (preferredSlug?: string) => {
      const list = await fetchCourses();
      setCourses(list);
      const chosen =
        (preferredSlug && list.some((c) => c.slug === preferredSlug) && preferredSlug) ||
        (activeSlug && list.some((c) => c.slug === activeSlug) && activeSlug) ||
        list[0]?.slug ||
        "";
      if (chosen !== activeSlug) {
        setActiveSlug(chosen);
      }
      return { list, chosen };
    },
    [activeSlug],
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchCourses()
      .then((list) => {
        if (cancelled) return;
        setCourses(list);
        const saved = localStorage.getItem("ts-active-course") || "";
        const chosen =
          (saved && list.some((c) => c.slug === saved) && saved) || list[0]?.slug || "";
        setActiveSlug(chosen);
        if (!chosen) {
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Errore di connessione al server locale");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!activeSlug) {
      setDashboard(null);
      return;
    }
    localStorage.setItem("ts-active-course", activeSlug);
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchDashboard(activeSlug)
      .then((dash) => {
        if (cancelled) return;
        setDashboard(dash);
        const defaultQueue = buildDefaultSessionQueue(dash);
        setSessionQueue(defaultQueue);
        setBaselineReadiness(dash.course.summary?.course_exam_readiness ?? 0);
        setSelectedConceptId((prev) =>
          prev && dash.concepts.some((c) => c.concept_id === prev)
            ? prev
            : defaultQueue[0] ?? dash.concepts[0]?.concept_id ?? null,
        );
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Impossibile caricare il corso");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeSlug]);

  const handleDashboardUpdate = useCallback((next: DashboardPayload) => {
    setDashboard(next);
    setCourses((prev) => prev.map((c) => (c.slug === next.course.slug ? next.course : c)));
  }, []);

  const handleStartDailySession = useCallback(() => {
    if (!dashboard || !dashboard.concepts.length) return;
    const queue = buildDefaultSessionQueue(dashboard);
    setSessionQueue(queue);
    setBaselineReadiness(dashboard.course.summary?.course_exam_readiness ?? 0);
    setSelectedConceptId(queue[0] ?? null);
    navigate("study");
  }, [dashboard, navigate]);

  const handleStartConcept = useCallback(
    (conceptId: string) => {
      if (dashboard) {
        const queue = buildDefaultSessionQueue(dashboard, conceptId);
        setSessionQueue(queue);
        setBaselineReadiness(dashboard.course.summary?.course_exam_readiness ?? 0);
      } else {
        setSessionQueue([conceptId]);
      }
      setSelectedConceptId(conceptId);
      navigate("study");
    },
    [dashboard, navigate],
  );

  const handleStartMore = useCallback(() => {
    if (!dashboard || !dashboard.concepts.length) return;
    const nextBatch = dashboard.concepts.slice(0, 5).map((c) => c.concept_id);
    setSessionQueue(nextBatch);
    setSelectedConceptId(nextBatch[0] ?? null);
  }, [dashboard]);

  const handleOpenInPath = useCallback(
    (conceptId: string) => {
      setSelectedConceptId(conceptId);
      setOpenDrawerOnPath(true);
      navigate("path", "map");
    },
    [navigate],
  );

  const handleOpenExamSettings = useCallback(() => {
    navigate("path", "exam");
  }, [navigate]);

  const handleCourseCreated = useCallback(
    async (slug: string) => {
      await reloadCourses(slug);
      setActiveSlug(slug);
    },
    [reloadCourses],
  );

  const dueCount = dashboard?.course.due_now || 0;

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 flex flex-col">
      {/* Clean Sticky Top Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200/80 dark:border-slate-800/80 bg-white/90 dark:bg-slate-900/90 backdrop-blur-md">
        <div className="max-w-5xl mx-auto px-4 h-14 flex items-center justify-between gap-3">
          {/* Left: Brand + Course Switcher */}
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => navigate("today")}
              className="flex items-center gap-2 shrink-0 cursor-pointer group"
            >
              <div className="w-7 h-7 rounded-lg bg-indigo-600 text-white font-bold text-xs flex items-center justify-center shadow-xs group-hover:bg-indigo-500 transition">
                TS
              </div>
              <span className="text-sm font-bold tracking-tight hidden sm:inline">
                Tutor Studio
              </span>
            </button>

            {courses.length > 0 ? (
              <select
                aria-label="Seleziona corso attivo"
                value={activeSlug}
                onChange={(e) => setActiveSlug(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-100 max-w-[170px] sm:max-w-[230px] truncate focus:outline-none focus:ring-2 focus:ring-indigo-500/40 cursor-pointer"
              >
                {courses.map((c) => (
                  <option key={c.slug} value={c.slug}>
                    {c.title}
                  </option>
                ))}
              </select>
            ) : (
              <button
                type="button"
                onClick={handleOpenExamSettings}
                className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 text-white cursor-pointer"
              >
                + Nuovo corso
              </button>
            )}
          </div>

          {/* Center: 3-Destination Segmented Navigation */}
          <nav
            aria-label="Navigazione principale"
            className="flex items-center gap-1 p-1 rounded-xl bg-slate-100 dark:bg-slate-800/90"
          >
            {NAV_ITEMS.map((item) => {
              const active = view === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    if (item.id === "study" && sessionQueue.length === 0 && dashboard) {
                      const q = buildDefaultSessionQueue(dashboard);
                      setSessionQueue(q);
                      if (!selectedConceptId && q[0]) setSelectedConceptId(q[0]);
                    }
                    navigate(item.id, item.id === "path" ? pathTab : undefined);
                  }}
                  className={`px-3 sm:px-4 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer flex items-center gap-1.5 ${
                    active
                      ? "bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs"
                      : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200"
                  }`}
                >
                  <span>{item.label}</span>
                  {item.id === "today" && dueCount > 0 && (
                    <span
                      className={`px-1.5 py-0.2 rounded-full text-[11px] font-bold leading-tight ${
                        active
                          ? "bg-indigo-600 text-white"
                          : "bg-amber-500/20 text-amber-700 dark:text-amber-300"
                      }`}
                    >
                      {dueCount}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          {/* Right: Theme Toggle */}
          <button
            type="button"
            onClick={() => setDark((d) => !d)}
            className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition cursor-pointer shrink-0"
            title="Cambia tema chiaro/scuro"
          >
            {dark ? "Chiaro" : "Scuro"}
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 w-full max-w-5xl mx-auto px-4 py-6 sm:py-8">
        {error && (
          <div className="mb-5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-700 dark:text-rose-300">
            {error}
          </div>
        )}

        {view === "path" && (!activeSlug || courses.length === 0) ? (
          <SkillTreeView
            dashboard={dashboard}
            courses={courses}
            activeSlug={activeSlug}
            activeTab="exam"
            onTabChange={(t) => navigate("path", t)}
            selectedConceptId={selectedConceptId}
            onSelectConcept={setSelectedConceptId}
            onStartStudy={handleStartConcept}
            onSelectCourse={setActiveSlug}
            onCourseCreated={handleCourseCreated}
            onDashboardUpdate={handleDashboardUpdate}
          />
        ) : loading ? (
          <div className="h-64 flex items-center justify-center text-sm text-slate-400">
            Caricamento del corso...
          </div>
        ) : !dashboard ? (
          <div className="max-w-md mx-auto mt-12 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-8 text-center space-y-4 shadow-xs">
            <h2 className="text-base font-bold">Benvenuto in Tutor Studio</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Crea il tuo primo corso per organizzare gli argomenti e pianificare lo studio verso
              l&apos;esame.
            </p>
            <button
              type="button"
              onClick={handleOpenExamSettings}
              className="px-4 py-2.5 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer"
            >
              Crea il primo corso →
            </button>
          </div>
        ) : view === "today" ? (
          <TodayView
            dashboard={dashboard}
            onStartDailySession={handleStartDailySession}
            onStartConcept={handleStartConcept}
            onOpenInPath={handleOpenInPath}
            onOpenExamSettings={handleOpenExamSettings}
          />
        ) : view === "path" ? (
          <SkillTreeView
            dashboard={dashboard}
            courses={courses}
            activeSlug={activeSlug}
            activeTab={pathTab}
            onTabChange={(t) => navigate("path", t)}
            selectedConceptId={selectedConceptId}
            initialDrawerOpen={openDrawerOnPath}
            onConsumeInitialDrawer={() => setOpenDrawerOnPath(false)}
            onSelectConcept={setSelectedConceptId}
            onStartStudy={handleStartConcept}
            onSelectCourse={setActiveSlug}
            onCourseCreated={handleCourseCreated}
            onDashboardUpdate={handleDashboardUpdate}
          />
        ) : (
          <StudySessionView
            dashboard={dashboard}
            sessionQueue={sessionQueue}
            activeConceptId={selectedConceptId}
            baselineReadiness={baselineReadiness}
            onSelectConcept={setSelectedConceptId}
            onStartMore={handleStartMore}
            onExitSession={() => navigate("today")}
            onDashboardUpdate={handleDashboardUpdate}
          />
        )}
      </main>
    </div>
  );
}
