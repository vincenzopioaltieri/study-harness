import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ALL_MODALITIES,
  buildAntigravityPrompt,
  copyTextToClipboard,
  formatRelativeDue,
  humanizeTag,
  MODALITY_LABELS,
  TIER_META,
} from "../api";
import { FsrsCurve } from "../components/FsrsCurve";
import type { ConceptItem, CourseInfo, DashboardPayload, PathTabId } from "../types";
import { CourseExamView } from "./CourseExamView";

interface SkillTreeViewProps {
  dashboard: DashboardPayload | null;
  courses: CourseInfo[];
  activeSlug: string;
  activeTab: PathTabId;
  onTabChange: (tab: PathTabId) => void;
  selectedConceptId: string | null;
  initialDrawerOpen?: boolean;
  onConsumeInitialDrawer?: () => void;
  onSelectConcept: (conceptId: string | null) => void;
  onStartStudy: (conceptId: string) => void;
  onSelectCourse: (slug: string) => void;
  onCourseCreated: (slug: string) => Promise<void>;
  onDashboardUpdate: (next: DashboardPayload) => void;
}

type PathFilter = "all" | "due" | "new" | "mastered";
type MapSurface = "overview" | "network";
type OverviewLens = "chronological" | "logical";

interface NodeBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface RoadmapBlock {
  key: string;
  stepNumber: number;
  title: string;
  subtitle: string;
  badge?: string;
  items: ConceptItem[];
}

const FILTER_LABELS: Record<PathFilter, string> = {
  all: "Tutti",
  due: "Da ripassare",
  new: "Nuovi",
  mastered: "Consolidati",
};

const LOGICAL_STAGE_META: Array<{ title: string; subtitle: string }> = [
  { title: "Basi di Partenza", subtitle: "Concetti radice senza prerequisiti: inizia da qui" },
  { title: "Prerequisiti Chiave", subtitle: "Costruiscono le fondamenta per il resto del corso" },
  { title: "Sviluppo Centrale", subtitle: "Richiedono i concetti base già affrontati" },
  { title: "Applicazioni & Metodi", subtitle: "Collegano più blocchi teorici e operativi" },
  { title: "Sintesi Avanzata", subtitle: "Argomenti finali che integrano il percorso" },
];

const MONTHS_IT = [
  "Gen",
  "Feb",
  "Mar",
  "Apr",
  "Mag",
  "Giu",
  "Lug",
  "Ago",
  "Set",
  "Ott",
  "Nov",
  "Dic",
];

function formatShortDate(isoDate?: string): string {
  if (!isoDate || isoDate.length < 10) return "";
  const parts = isoDate.slice(0, 10).split("-");
  if (parts.length !== 3) return isoDate;
  const day = Number(parts[2]);
  const monthIdx = Number(parts[1]) - 1;
  const month = MONTHS_IT[monthIdx] || parts[1];
  return `${day} ${month}`;
}

function truncateLabel(str: string, maxLen: number): string {
  return str.length > maxLen ? `${str.slice(0, maxLen - 1)}…` : str;
}

export function SkillTreeView({
  dashboard,
  courses,
  activeSlug,
  activeTab,
  onTabChange,
  selectedConceptId,
  initialDrawerOpen = false,
  onConsumeInitialDrawer,
  onSelectConcept,
  onStartStudy,
  onSelectCourse,
  onCourseCreated,
  onDashboardUpdate,
}: SkillTreeViewProps) {
  const concepts = dashboard?.concepts ?? [];
  const course = dashboard?.course ?? null;
  const fsrsConfig = dashboard?.fsrs_config ?? null;

  const [surface, setSurface] = useState<MapSurface>("overview");
  const [lens, setLens] = useState<OverviewLens>("chronological");
  const [filter, setFilter] = useState<PathFilter>("all");
  const [search, setSearch] = useState("");
  const [peekOpen, setPeekOpen] = useState(initialDrawerOpen);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [copiedPrompt, setCopiedPrompt] = useState(false);

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const nodeRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [transform, setTransform] = useState({ tx: 32, ty: 32, scale: 0.85 });
  const dragRef = useRef<{ active: boolean; lastX: number; lastY: number }>({
    active: false,
    lastX: 0,
    lastY: 0,
  });

  useEffect(() => {
    if (initialDrawerOpen) {
      setPeekOpen(true);
      onConsumeInitialDrawer?.();
    }
  }, [initialDrawerOpen, onConsumeInitialDrawer]);

  const conceptsById = useMemo(
    () => Object.fromEntries(concepts.map((c) => [c.concept_id, c])),
    [concepts],
  );

  // Compute topological depths, children, chronological roadmap blocks, logical blocks, and deep DAG layout
  const graphData = useMemo(() => {
    const depth: Record<string, number> = {};
    const children: Record<string, string[]> = Object.fromEntries(
      concepts.map((c) => [c.concept_id, [] as string[]]),
    );
    concepts.forEach((c) => {
      c.prerequisites.forEach((pre) => {
        if (children[pre]) children[pre].push(c.concept_id);
      });
    });

    const visiting = new Set<string>();
    const getDepth = (cid: string): number => {
      if (depth[cid] !== undefined) return depth[cid];
      if (visiting.has(cid)) return 0;
      visiting.add(cid);
      let d = 0;
      (conceptsById[cid]?.prerequisites || []).forEach((p) => {
        if (conceptsById[p]) d = Math.max(d, getDepth(p) + 1);
      });
      visiting.delete(cid);
      depth[cid] = d;
      return d;
    };
    concepts.forEach((c) => getDepth(c.concept_id));

    // 1. Chronological Roadmap Blocks (ordered by when topics/modules were tackled)
    const chronoGroups = new Map<
      string,
      { order: number; title: string; date: string; authority: string; items: ConceptItem[] }
    >();
    const sortedChrono = [...concepts].sort(
      (a, b) => (a.chronology?.order ?? 9999) - (b.chronology?.order ?? 9999),
    );
    sortedChrono.forEach((c, idx) => {
      const ch = c.chronology;
      const key = ch?.module_key || "default_module";
      const modOrder = ch?.module_order ?? idx + 1;
      const existing = chronoGroups.get(key);
      if (!existing) {
        chronoGroups.set(key, {
          order: modOrder,
          title: ch?.module_title || course?.title || "Argomenti del corso",
          date: ch?.studied_date || "",
          authority: c.source_authority,
          items: [c],
        });
      } else {
        existing.items.push(c);
        if (c.source_authority === "professor" || c.source_authority === "professor_exam") {
          existing.authority = c.source_authority;
        }
      }
    });

    const chronologicalBlocks: RoadmapBlock[] = [...chronoGroups.entries()]
      .sort((a, b) => a[1].order - b[1].order)
      .map(([key, grp], idx) => ({
        key: `chrono_${key}`,
        stepNumber: idx + 1,
        title: grp.title,
        subtitle:
          grp.authority === "professor" || grp.authority === "professor_exam"
            ? "Materiale del docente · ordine di lezione"
            : "Materiale di studio · ordine di avanzamento",
        badge: formatShortDate(grp.date) || undefined,
        items: grp.items,
      }));

    // 2. Logical Study Order Blocks (strictly ordered by prerequisite depth: "study this before that")
    const maxDepth = Math.max(0, ...Object.values(depth));
    const bucketCount = Math.min(LOGICAL_STAGE_META.length, maxDepth + 1);
    const stageMap: Record<number, ConceptItem[]> = {};
    concepts.forEach((c) => {
      const d = depth[c.concept_id] || 0;
      const stageIdx =
        maxDepth === 0
          ? 0
          : Math.min(bucketCount - 1, Math.floor((d / (maxDepth + 1)) * bucketCount));
      if (!stageMap[stageIdx]) stageMap[stageIdx] = [];
      stageMap[stageIdx].push(c);
    });

    const logicalBlocks: RoadmapBlock[] = Object.keys(stageMap)
      .map(Number)
      .sort((a, b) => a - b)
      .map((idx, orderIdx) => {
        const meta = LOGICAL_STAGE_META[idx] || {
          title: `Passo ${orderIdx + 1}`,
          subtitle: "Argomenti successivi nel percorso",
        };
        return {
          key: `logical_${idx}`,
          stepNumber: orderIdx + 1,
          title: meta.title,
          subtitle: meta.subtitle,
          badge: `Passo ${orderIdx + 1}`,
          items: stageMap[idx].sort(
            (a, b) =>
              (depth[a.concept_id] || 0) - (depth[b.concept_id] || 0) ||
              (a.chronology?.order ?? 9999) - (b.chronology?.order ?? 9999) ||
              a.title.localeCompare(b.title),
          ),
        };
      });

    // 3. Deep Network SVG coordinates
    const layers: Record<number, ConceptItem[]> = {};
    concepts.forEach((c) => {
      const d = depth[c.concept_id] || 0;
      if (!layers[d]) layers[d] = [];
      layers[d].push(c);
    });
    Object.values(layers).forEach((arr) =>
      arr.sort((a, b) => b.priority - a.priority || a.title.localeCompare(b.title)),
    );

    const nodeW = 204;
    const nodeH = 66;
    const gapX = 64;
    const gapY = 20;
    const pad = 36;
    const layerKeys = Object.keys(layers)
      .map(Number)
      .sort((a, b) => a - b);
    const maxRows = Math.max(1, ...layerKeys.map((k) => layers[k].length));
    const totalH = pad * 2 + maxRows * nodeH + Math.max(0, maxRows - 1) * gapY;
    const totalW =
      pad * 2 + Math.max(1, layerKeys.length) * nodeW + Math.max(0, layerKeys.length - 1) * gapX;

    const pos: Record<string, NodeBox> = {};
    layerKeys.forEach((lk, colIdx) => {
      const col = layers[lk];
      const colH = col.length * nodeH + Math.max(0, col.length - 1) * gapY;
      const startY = (totalH - colH) / 2;
      col.forEach((c, rowIdx) => {
        pos[c.concept_id] = {
          x: pad + colIdx * (nodeW + gapX),
          y: startY + rowIdx * (nodeH + gapY),
          w: nodeW,
          h: nodeH,
        };
      });
    });

    const edges: Array<{ from: string; to: string }> = [];
    concepts.forEach((c) => {
      c.prerequisites.forEach((pre) => {
        if (pos[pre] && pos[c.concept_id]) edges.push({ from: pre, to: c.concept_id });
      });
    });

    return {
      depth,
      children,
      chronologicalBlocks,
      logicalBlocks,
      pos,
      edges,
      width: totalW,
      height: totalH,
    };
  }, [concepts, conceptsById, course?.title]);

  const centerReadableGraph = useCallback(
    (focusConceptId?: string | null) => {
      const wrap = containerRef.current;
      if (!wrap || !concepts.length) return;
      const cw = Math.max(320, wrap.clientWidth);
      const ch = Math.max(320, wrap.clientHeight);
      const naturalFit = Math.min((cw - 48) / graphData.width, (ch - 48) / graphData.height);
      const scale = Math.max(0.75, Math.min(1.05, naturalFit));

      const targetId =
        focusConceptId && graphData.pos[focusConceptId]
          ? focusConceptId
          : concepts[0]?.concept_id;
      const targetBox = targetId ? graphData.pos[targetId] : null;
      if (targetBox && naturalFit < 0.75) {
        setTransform({
          scale,
          tx: Math.min(24, cw / 3 - (targetBox.x + targetBox.w / 2) * scale),
          ty: ch / 2 - (targetBox.y + targetBox.h / 2) * scale,
        });
      } else {
        setTransform({
          scale,
          tx: (cw - graphData.width * scale) / 2,
          ty: (ch - graphData.height * scale) / 2,
        });
      }
    },
    [concepts, graphData.height, graphData.pos, graphData.width],
  );

  useEffect(() => {
    if (surface === "network") {
      centerReadableGraph(selectedConceptId);
    }
  }, [surface, course?.slug, centerReadableGraph, selectedConceptId]);

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || surface !== "network") return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.12 : 0.89;
      setTransform((prev) => ({
        ...prev,
        scale: Math.max(0.45, Math.min(2.2, prev.scale * factor)),
      }));
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [surface]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA" && activeTab === "map") {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.key === "Escape" && peekOpen) {
        setPeekOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [activeTab, peekOpen]);

  const query = search.trim().toLowerCase();

  const matchesFilterAndQuery = useCallback(
    (c: ConceptItem): boolean => {
      if (filter === "due" && c.due_status !== "overdue" && c.due_status !== "due") return false;
      if (filter === "new" && c.mastery.tier !== "unseen") return false;
      if (
        filter === "mastered" &&
        c.mastery.tier !== "mastered" &&
        c.mastery.tier !== "proficient"
      ) {
        return false;
      }
      if (
        query &&
        !c.title.toLowerCase().includes(query) &&
        !c.aliases.some((a) => a.toLowerCase().includes(query)) &&
        !(c.chronology?.module_title || "").toLowerCase().includes(query)
      ) {
        return false;
      }
      return true;
    },
    [filter, query],
  );

  const inspectedConcept =
    peekOpen && selectedConceptId ? conceptsById[selectedConceptId] ?? null : null;

  // Immediate + transitive neighborhood for hover/click highlighting across both views
  const activeFocusId = hoveredId ?? (peekOpen ? selectedConceptId : null);
  const relations = useMemo(() => {
    if (!activeFocusId || !conceptsById[activeFocusId]) return null;
    const directParents = new Set(conceptsById[activeFocusId].prerequisites || []);
    const directChildren = new Set(graphData.children[activeFocusId] || []);

    const ancestors = new Set<string>();
    const descendants = new Set<string>();
    const up = [...directParents];
    while (up.length) {
      const cur = up.pop()!;
      if (!ancestors.has(cur) && conceptsById[cur]) {
        ancestors.add(cur);
        conceptsById[cur].prerequisites.forEach((p) => up.push(p));
      }
    }
    const down = [...directChildren];
    while (down.length) {
      const cur = down.pop()!;
      if (!descendants.has(cur)) {
        descendants.add(cur);
        (graphData.children[cur] || []).forEach((ch) => down.push(ch));
      }
    }
    return { focusId: activeFocusId, directParents, directChildren, ancestors, descendants };
  }, [activeFocusId, conceptsById, graphData.children]);

  const handleToggleNode = (cid: string, scrollIntoMap = false) => {
    if (peekOpen && selectedConceptId === cid && !scrollIntoMap) {
      setPeekOpen(false);
      return;
    }
    onSelectConcept(cid);
    setPeekOpen(true);
    if (scrollIntoMap) {
      nodeRefs.current[cid]?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  };

  const handleCopyAi = async (concept: ConceptItem) => {
    if (!course) return;
    const txt = buildAntigravityPrompt(course.slug, concept, "study");
    if (await copyTextToClipboard(txt)) {
      setCopiedPrompt(true);
      setTimeout(() => setCopiedPrompt(false), 2200);
    }
  };

  const activeBlocks =
    lens === "chronological" ? graphData.chronologicalBlocks : graphData.logicalBlocks;

  return (
    <div className="space-y-6">
      {/* Top Sub-Navigation: Mappa Argomenti | Esame & Corso */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Percorso del Corso
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Naviga la mappa concettuale del programma o aggiorna le impostazioni d&apos;esame
          </p>
        </div>

        <div className="inline-flex p-1 rounded-xl bg-slate-100 dark:bg-slate-800">
          <button
            type="button"
            onClick={() => onTabChange("map")}
            disabled={!dashboard}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer disabled:opacity-40 ${
              activeTab === "map"
                ? "bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200"
            }`}
          >
            Mappa Concettuale
          </button>
          <button
            type="button"
            onClick={() => onTabChange("exam")}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer ${
              activeTab === "exam"
                ? "bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200"
            }`}
          >
            Esame & Corso
          </button>
        </div>
      </div>

      {activeTab === "exam" || !dashboard || !course ? (
        <CourseExamView
          courses={courses}
          activeSlug={activeSlug}
          onSelectCourse={onSelectCourse}
          onCourseCreated={onCourseCreated}
          onDashboardUpdate={onDashboardUpdate}
        />
      ) : (
        <div className="space-y-5">
          {/* Map Controls Card: Map Level (Mappa Generale vs Rete Completa) + Ordering Lens + Search/Filter */}
          <div className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 p-3.5 shadow-xs space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              {/* Surface Switch: General Roadmap vs Deep Network */}
              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex p-1 rounded-xl bg-slate-100 dark:bg-slate-800 text-xs">
                  <button
                    type="button"
                    onClick={() => setSurface("overview")}
                    className={`px-3 py-1.5 rounded-lg font-semibold transition cursor-pointer ${
                      surface === "overview"
                        ? "bg-indigo-600 text-white shadow-xs"
                        : "text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    Mappa Generale
                  </button>
                  <button
                    type="button"
                    onClick={() => setSurface("network")}
                    className={`px-3 py-1.5 rounded-lg font-semibold transition cursor-pointer ${
                      surface === "network"
                        ? "bg-indigo-600 text-white shadow-xs"
                        : "text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    Rete Completa
                  </button>
                </div>

                {/* Ordering Lens inside General Map: Chronological vs Logical Sequence */}
                {surface === "overview" && (
                  <div className="inline-flex p-1 rounded-xl border border-slate-200 dark:border-slate-700/80 bg-slate-50 dark:bg-slate-800/50 text-xs">
                    <button
                      type="button"
                      onClick={() => setLens("chronological")}
                      className={`px-3 py-1 rounded-lg font-medium transition cursor-pointer ${
                        lens === "chronological"
                          ? "bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs"
                          : "text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200"
                      }`}
                    >
                      Ordine Cronologico
                    </button>
                    <button
                      type="button"
                      onClick={() => setLens("logical")}
                      className={`px-3 py-1 rounded-lg font-medium transition cursor-pointer ${
                        lens === "logical"
                          ? "bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs"
                          : "text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200"
                      }`}
                    >
                      Ordine di Studio (Prima → Dopo)
                    </button>
                  </div>
                )}
              </div>

              {/* Search */}
              <input
                ref={searchInputRef}
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Cerca argomento ( / )..."
                className="px-3 py-1.5 rounded-xl text-xs border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 w-full sm:w-56"
              />
            </div>

            {/* Subtle Filter & Legend Row */}
            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 dark:border-slate-800/80 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                {(Object.keys(FILTER_LABELS) as PathFilter[]).map((key) => {
                  const active = filter === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setFilter(key)}
                      className={`px-2.5 py-1 rounded-lg font-medium transition cursor-pointer ${
                        active
                          ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900"
                          : "text-slate-500 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                      }`}
                    >
                      {FILTER_LABELS[key]}
                    </button>
                  );
                })}
              </div>

              <div className="hidden md:flex items-center gap-3 text-[11px] text-slate-400">
                <span className="flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-emerald-500" /> Consolidato
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-indigo-500" /> In studio
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-amber-500" /> Da ripassare
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full border border-slate-400" /> Nuovo
                </span>
              </div>
            </div>
          </div>

          {concepts.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 p-10 text-center text-xs text-slate-500">
              Nessun argomento ancora indicizzato in questo corso.
            </div>
          ) : (
            /* ==================== MASTER + INLINE QUICK-PEEK SPLIT ==================== */
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
              <div className={inspectedConcept ? "lg:col-span-7" : "lg:col-span-12"}>
                {surface === "overview" ? (
                  /* ==================== MODERN GENERAL ROADMAP (TITLE-ONLY NODES) ==================== */
                  <div className="relative pl-6 sm:pl-9 space-y-5">
                    {/* Continuous Glowing Vertical Roadmap Spine */}
                    <div
                      aria-hidden="true"
                      className="absolute left-[11px] sm:left-[17px] top-5 bottom-5 w-0.5 bg-gradient-to-b from-indigo-500 via-sky-500/70 to-emerald-500/60 rounded-full"
                    />

                    {activeBlocks.map((block, bIdx) => {
                      const visibleItems = block.items.filter(matchesFilterAndQuery);
                      if (visibleItems.length === 0) return null;

                      const consolidatedInBlock = block.items.filter(
                        (c) =>
                          c.mastery.tier === "mastered" || c.mastery.tier === "proficient",
                      ).length;
                      const allDone =
                        block.items.length > 0 && consolidatedInBlock === block.items.length;

                      return (
                        <div key={block.key} className="relative">
                          {/* Spine Milestone Node */}
                          <div
                            aria-hidden="true"
                            className={`absolute -left-6 sm:-left-9 top-4 w-6 h-6 sm:w-7 sm:h-7 rounded-full flex items-center justify-center text-[11px] font-bold ring-4 ring-slate-50 dark:ring-slate-950 shadow-xs ${
                              allDone
                                ? "bg-emerald-500 text-white"
                                : "bg-indigo-600 text-white"
                            }`}
                          >
                            {allDone ? "✓" : block.stepNumber}
                          </div>

                          {/* Milestone Container Card */}
                          <div className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900/95 p-4 sm:p-5 shadow-xs hover:shadow-md transition-shadow space-y-3.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="min-w-0">
                                <div className="flex flex-wrap items-center gap-2">
                                  <h2 className="text-sm sm:text-base font-bold text-slate-900 dark:text-white">
                                    {block.title}
                                  </h2>
                                  {block.badge && (
                                    <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                                      {block.badge}
                                    </span>
                                  )}
                                </div>
                                <p className="text-xs text-slate-500 dark:text-slate-400">
                                  {block.subtitle}
                                </p>
                              </div>

                              <span className="text-xs font-semibold text-slate-400 tabular-nums shrink-0">
                                {consolidatedInBlock}/{block.items.length}
                              </span>
                            </div>

                            {/* Minimalist Title-Only Connected Concept Boxes */}
                            <div className="flex flex-wrap items-center gap-2 pt-0.5">
                              {visibleItems.map((c, idx) => {
                                const isSelected =
                                  peekOpen && c.concept_id === selectedConceptId;
                                const isDue =
                                  c.due_status === "overdue" || c.due_status === "due";
                                const isConsolidated =
                                  c.mastery.tier === "mastered" ||
                                  c.mastery.tier === "proficient";
                                const isInProgress =
                                  c.mastery.tier === "developing" ||
                                  c.mastery.tier === "emerging";

                                const isDirectParent =
                                  relations?.directParents.has(c.concept_id) ?? false;
                                const isDirectChild =
                                  relations?.directChildren.has(c.concept_id) ?? false;
                                const isFocus = relations?.focusId === c.concept_id;
                                const isDimmed =
                                  Boolean(hoveredId) &&
                                  !isFocus &&
                                  !isDirectParent &&
                                  !isDirectChild;

                                let boxStyle =
                                  "border-slate-200/90 dark:border-slate-700/90 bg-slate-50/80 dark:bg-slate-800/70 text-slate-800 dark:text-slate-100 hover:border-indigo-400 dark:hover:border-indigo-400 hover:bg-white dark:hover:bg-slate-800";
                                if (isSelected) {
                                  boxStyle =
                                    "border-indigo-600 bg-indigo-600 text-white shadow-sm shadow-indigo-500/25";
                                } else if (isDirectParent) {
                                  boxStyle =
                                    "border-amber-500 bg-amber-500/10 text-slate-900 dark:text-white ring-2 ring-amber-500/30";
                                } else if (isDirectChild) {
                                  boxStyle =
                                    "border-sky-500 bg-sky-500/10 text-slate-900 dark:text-white ring-2 ring-sky-500/30";
                                }

                                return (
                                  <div
                                    key={c.concept_id}
                                    className="inline-flex items-center gap-2 max-w-full"
                                  >
                                    <button
                                      ref={(node) => {
                                        nodeRefs.current[c.concept_id] = node;
                                      }}
                                      type="button"
                                      onMouseEnter={() => setHoveredId(c.concept_id)}
                                      onMouseLeave={() => setHoveredId(null)}
                                      onClick={() => handleToggleNode(c.concept_id)}
                                      className={`group px-3.5 py-2 rounded-xl border text-left transition-all duration-150 hover:-translate-y-0.5 cursor-pointer inline-flex items-center gap-2.5 max-w-full ${boxStyle} ${
                                        isDimmed ? "opacity-35" : "opacity-100"
                                      }`}
                                    >
                                      {/* Single Silent Visual State Dot (Zero text clutter) */}
                                      {isDue ? (
                                        <span
                                          className={`w-2 h-2 rounded-full shrink-0 animate-pulse ${
                                            isSelected ? "bg-amber-300" : "bg-amber-500"
                                          }`}
                                        />
                                      ) : isConsolidated ? (
                                        <span
                                          className={`w-2 h-2 rounded-full shrink-0 ${
                                            isSelected ? "bg-emerald-300" : "bg-emerald-500"
                                          }`}
                                        />
                                      ) : isInProgress ? (
                                        <span
                                          className={`w-2 h-2 rounded-full shrink-0 ${
                                            isSelected ? "bg-indigo-200" : "bg-indigo-500"
                                          }`}
                                        />
                                      ) : (
                                        <span
                                          className={`w-2 h-2 rounded-full border shrink-0 ${
                                            isSelected
                                              ? "border-indigo-200"
                                              : "border-slate-400 dark:border-slate-500"
                                          }`}
                                        />
                                      )}

                                      <span className="text-xs sm:text-[13px] font-semibold leading-snug truncate">
                                        {c.title}
                                      </span>
                                    </button>

                                    {idx < visibleItems.length - 1 && (
                                      <span
                                        aria-hidden="true"
                                        className="text-slate-300 dark:text-slate-700 text-xs select-none"
                                      >
                                        →
                                      </span>
                                    )}
                                  </div>
                                );
                              })}
                            </div>
                          </div>

                          {/* Sequential Connector Arrow to Next Milestone */}
                          {bIdx < activeBlocks.length - 1 && (
                            <div
                              aria-hidden="true"
                              className="pl-4 pt-2 -mb-2 text-slate-300 dark:text-slate-700 text-xs select-none"
                            >
                              ↓
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  /* ==================== DEEP CONCEPT NETWORK (FULL SVG DAG) ==================== */
                  <div className="relative h-[560px] rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden">
                    <div className="absolute top-3 right-3 z-10 flex items-center gap-1 bg-white/90 dark:bg-slate-900/90 backdrop-blur-md border border-slate-200 dark:border-slate-800 rounded-xl p-1.5 shadow-xs text-xs">
                      <button
                        type="button"
                        onClick={() =>
                          setTransform((p) => ({ ...p, scale: Math.max(0.45, p.scale * 0.85) }))
                        }
                        className="px-2 py-1 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                      >
                        −
                      </button>
                      <button
                        type="button"
                        onClick={() => centerReadableGraph(selectedConceptId)}
                        className="px-2.5 py-1 rounded-lg font-medium hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                      >
                        Centra
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setTransform((p) => ({ ...p, scale: Math.min(2.2, p.scale * 1.18) }))
                        }
                        className="px-2 py-1 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                      >
                        +
                      </button>
                    </div>

                    <div ref={containerRef} className="w-full h-full">
                      <svg
                        ref={svgRef}
                        className="w-full h-full cursor-grab active:cursor-grabbing select-none"
                        onMouseDown={(e) => {
                          if ((e.target as Element).closest("[data-node]")) return;
                          dragRef.current = {
                            active: true,
                            lastX: e.clientX,
                            lastY: e.clientY,
                          };
                        }}
                        onMouseMove={(e) => {
                          if (!dragRef.current.active) return;
                          const dx = e.clientX - dragRef.current.lastX;
                          const dy = e.clientY - dragRef.current.lastY;
                          dragRef.current.lastX = e.clientX;
                          dragRef.current.lastY = e.clientY;
                          setTransform((p) => ({ ...p, tx: p.tx + dx, ty: p.ty + dy }));
                        }}
                        onMouseUp={() => {
                          dragRef.current.active = false;
                        }}
                        onMouseLeave={() => {
                          dragRef.current.active = false;
                        }}
                      >
                        <defs>
                          <marker
                            id="dag-arrow"
                            viewBox="0 0 10 10"
                            refX={8}
                            refY={5}
                            markerWidth={6}
                            markerHeight={6}
                            orient="auto-start-reverse"
                          >
                            <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8" />
                          </marker>
                        </defs>

                        <g
                          transform={`translate(${transform.tx.toFixed(1)}, ${transform.ty.toFixed(1)}) scale(${transform.scale.toFixed(3)})`}
                        >
                          {graphData.edges.map((e) => {
                            const a = graphData.pos[e.from];
                            const b = graphData.pos[e.to];
                            const x1 = a.x + a.w;
                            const y1 = a.y + a.h / 2;
                            const x2 = b.x - 2;
                            const y2 = b.y + b.h / 2;
                            const cx = (x1 + x2) / 2;
                            const inLineage =
                              relations &&
                              (e.from === relations.focusId ||
                                relations.ancestors.has(e.from) ||
                                relations.descendants.has(e.from)) &&
                              (e.to === relations.focusId ||
                                relations.ancestors.has(e.to) ||
                                relations.descendants.has(e.to));

                            return (
                              <path
                                key={`${e.from}->${e.to}`}
                                d={`M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`}
                                fill="none"
                                stroke={inLineage ? "#6366f1" : "#94a3b8"}
                                strokeWidth={inLineage ? 2.4 : 1.5}
                                strokeOpacity={relations ? (inLineage ? 0.95 : 0.16) : 0.45}
                                markerEnd="url(#dag-arrow)"
                              />
                            );
                          })}

                          {concepts.map((c) => {
                            const box = graphData.pos[c.concept_id];
                            const tier = TIER_META[c.mastery.tier];
                            const isSelected =
                              peekOpen && c.concept_id === selectedConceptId;
                            const isDue =
                              c.due_status === "overdue" || c.due_status === "due";
                            const matches = matchesFilterAndQuery(c);
                            const inLineage =
                              !relations ||
                              c.concept_id === relations.focusId ||
                              relations.ancestors.has(c.concept_id) ||
                              relations.descendants.has(c.concept_id);

                            return (
                              <g
                                key={c.concept_id}
                                data-node={c.concept_id}
                                opacity={!matches || !inLineage ? 0.2 : 1}
                                className="cursor-pointer transition-opacity"
                                onMouseEnter={() => setHoveredId(c.concept_id)}
                                onMouseLeave={() => setHoveredId(null)}
                                onClick={(ev) => {
                                  ev.stopPropagation();
                                  handleToggleNode(c.concept_id);
                                }}
                              >
                                <rect
                                  x={box.x}
                                  y={box.y}
                                  width={box.w}
                                  height={box.h}
                                  rx={13}
                                  className="fill-slate-50 dark:fill-slate-800"
                                  stroke={isSelected ? "#4f46e5" : tier.stroke}
                                  strokeWidth={isSelected ? 3 : 1.8}
                                />
                                <text
                                  x={box.x + 12}
                                  y={box.y + 25}
                                  className="fill-slate-900 dark:fill-slate-100 text-[12px] font-semibold"
                                >
                                  {truncateLabel(c.title, 25)}
                                </text>
                                <text
                                  x={box.x + 12}
                                  y={box.y + 46}
                                  className="fill-slate-500 dark:fill-slate-400 text-[11px]"
                                >
                                  {tier.label}
                                </text>
                                {isDue && (
                                  <circle
                                    cx={box.x + box.w - 14}
                                    cy={box.y + 14}
                                    r={5}
                                    fill={c.due_status === "overdue" ? "#ef4444" : "#f59e0b"}
                                  />
                                )}
                              </g>
                            );
                          })}
                        </g>
                      </svg>
                    </div>
                  </div>
                )}
              </div>

              {/* ==================== COMPACT NON-BLOCKING QUICK-PEEK CARD ==================== */}
              {inspectedConcept && fsrsConfig && (
                <aside className="lg:col-span-5 lg:sticky lg:top-20 rounded-2xl border border-indigo-500/35 bg-white dark:bg-slate-900 p-5 shadow-lg space-y-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="space-y-1.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                            TIER_META[inspectedConcept.mastery.tier].badge
                          }`}
                        >
                          {TIER_META[inspectedConcept.mastery.tier].label}
                        </span>
                        <span className="text-xs text-slate-500 dark:text-slate-400">
                          {formatRelativeDue(inspectedConcept, course.as_of)}
                        </span>
                      </div>

                      {inspectedConcept.chronology && (
                        <div className="text-[11px] font-medium text-indigo-600 dark:text-indigo-400 truncate">
                          {inspectedConcept.chronology.module_title}
                          {inspectedConcept.chronology.locator_label
                            ? ` · ${inspectedConcept.chronology.locator_label}`
                            : ""}
                        </div>
                      )}

                      <h3 className="text-lg font-bold text-slate-900 dark:text-white leading-snug">
                        {inspectedConcept.title}
                      </h3>
                    </div>

                    <button
                      type="button"
                      onClick={() => setPeekOpen(false)}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer shrink-0"
                      aria-label="Chiudi approfondimento"
                    >
                      ✕
                    </button>
                  </div>

                  {/* Quick Summary */}
                  {inspectedConcept.summary && (
                    <p className="text-xs sm:text-sm leading-relaxed text-slate-600 dark:text-slate-300">
                      {inspectedConcept.summary}
                    </p>
                  )}

                  {/* Highlighted Core Takeaway (first key formula/definition if available) */}
                  {inspectedConcept.propositions[0] && (
                    <div className="rounded-xl bg-slate-50 dark:bg-slate-800/70 border border-slate-200/80 dark:border-slate-800 p-3 space-y-1 text-xs">
                      <span className="font-semibold text-indigo-600 dark:text-indigo-400 block">
                        Concetto chiave
                      </span>
                      <p className="text-slate-700 dark:text-slate-200 leading-relaxed">
                        {inspectedConcept.propositions[0].statement}
                      </p>
                    </div>
                  )}

                  {inspectedConcept.misconceptions.active.length > 0 && (
                    <div className="rounded-xl bg-rose-500/[0.08] border border-rose-500/25 px-3 py-2 text-xs text-rose-800 dark:text-rose-200">
                      <strong>Attenzione a: </strong>
                      {inspectedConcept.misconceptions.active
                        .map((m) => humanizeTag(m.tag))
                        .join(" · ")}
                    </div>
                  )}

                  {/* Interactive Prerequisite & Unlock Pills (1-click jump on the map!) */}
                  <div className="rounded-xl border border-slate-200/80 dark:border-slate-800 p-3 space-y-2.5 text-xs">
                    <div>
                      <span className="font-semibold text-slate-500 dark:text-slate-400 block mb-1">
                        Prima studia
                      </span>
                      {inspectedConcept.prerequisites.length === 0 ? (
                        <span className="text-slate-400">
                          Nessun prerequisito — argomento di base
                        </span>
                      ) : (
                        <div className="flex flex-wrap gap-1.5">
                          {inspectedConcept.prerequisites.map((pid) => {
                            const pre = conceptsById[pid];
                            const done =
                              pre &&
                              (pre.mastery.tier === "mastered" ||
                                pre.mastery.tier === "proficient");
                            return (
                              <button
                                key={pid}
                                type="button"
                                onClick={() => handleToggleNode(pid, true)}
                                className="px-2.5 py-1 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:border-amber-500 text-slate-700 dark:text-slate-200 transition cursor-pointer text-left"
                              >
                                {done ? "✓ " : ""}
                                {pre?.title || pid}
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    {(graphData.children[inspectedConcept.concept_id] || []).length > 0 && (
                      <div className="pt-2 border-t border-slate-100 dark:border-slate-800">
                        <span className="font-semibold text-slate-500 dark:text-slate-400 block mb-1">
                          Poi sblocca
                        </span>
                        <div className="flex flex-wrap gap-1.5">
                          {(graphData.children[inspectedConcept.concept_id] || []).map((cid) => (
                            <button
                              key={cid}
                              type="button"
                              onClick={() => handleToggleNode(cid, true)}
                              className="px-2.5 py-1 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:border-sky-500 text-slate-700 dark:text-slate-200 transition cursor-pointer text-left"
                            >
                              {conceptsById[cid]?.title || cid} →
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Primary Action + Secondary AI Helper */}
                  <div className="flex items-center gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => onStartStudy(inspectedConcept.concept_id)}
                      className="flex-1 py-2.5 px-4 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition cursor-pointer"
                    >
                      Studia ora →
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleCopyAi(inspectedConcept)}
                      className="py-2.5 px-3 rounded-xl text-xs font-medium border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-slate-700 dark:text-slate-200 transition cursor-pointer"
                    >
                      {copiedPrompt ? "Copiato!" : "Tutor AI ↗"}
                    </button>
                  </div>

                  {/* Deeper Details on Demand */}
                  <details className="rounded-xl border border-slate-200/80 dark:border-slate-800 p-3 text-xs">
                    <summary className="font-semibold text-slate-600 dark:text-slate-300 cursor-pointer select-none">
                      Altri appunti e curva della memoria
                    </summary>

                    <div className="mt-3 space-y-3">
                      <div className="grid grid-cols-2 gap-1.5">
                        {ALL_MODALITIES.map((mod) => {
                          const stat = inspectedConcept.mastery.by_modality[mod];
                          return (
                            <div
                              key={mod}
                              className="p-1.5 rounded-lg border border-slate-200/80 dark:border-slate-800 flex items-center justify-between"
                            >
                              <span className="text-slate-600 dark:text-slate-300">
                                {MODALITY_LABELS[mod]}
                              </span>
                              <span className="font-semibold text-slate-500">
                                {stat ? `${Math.round(stat.score * 100)}%` : "—"}
                              </span>
                            </div>
                          );
                        })}
                      </div>

                      {inspectedConcept.propositions.length > 1 && (
                        <div className="space-y-1.5">
                          {inspectedConcept.propositions.slice(1).map((p) => (
                            <div
                              key={p.prop_id}
                              className="p-2 rounded-lg bg-slate-50 dark:bg-slate-800/60 text-slate-700 dark:text-slate-200 leading-relaxed"
                            >
                              {p.statement}
                            </div>
                          ))}
                        </div>
                      )}

                      <FsrsCurve
                        concept={inspectedConcept}
                        course={course}
                        config={fsrsConfig}
                        compact
                      />
                    </div>
                  </details>
                </aside>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
