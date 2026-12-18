import { useEffect, useMemo, useState } from "react";
import {
  buildAntigravityPrompt,
  copyTextToClipboard,
  DUE_META,
  formatRelativeDue,
  humanizeTag,
  MODALITY_LABELS,
  TIER_META,
} from "../api";
import type { ConceptItem, DashboardPayload } from "../types";

type QueueFilter = "all" | "due" | "traps" | "new";

interface TodayViewProps {
  dashboard: DashboardPayload;
  onStartDailySession: () => void;
  onStartConcept: (conceptId: string) => void;
  onOpenInPath: (conceptId: string) => void;
  onOpenExamSettings: () => void;
}

const FILTER_LABELS: Record<QueueFilter, string> = {
  all: "Tutti",
  due: "Da ripassare",
  traps: "Punti critici",
  new: "Nuovi",
};

export function TodayView({
  dashboard,
  onStartDailySession,
  onStartConcept,
  onOpenInPath,
  onOpenExamSettings,
}: TodayViewProps) {
  const [expanded, setExpanded] = useState(false);
  const [filter, setFilter] = useState<QueueFilter>("all");
  const [query, setQuery] = useState("");
  const [copiedIngest, setCopiedIngest] = useState(false);

  const { course, activity, concepts } = dashboard;
  const summary = course.summary || {};
  const readinessPct = Math.round((summary.course_exam_readiness || 0) * 100);
  const masteredCount = Number(summary.mastered || 0) + Number(summary.proficient || 0);
  const topConcept: ConceptItem | null = concepts[0] ?? null;

  const sessionCount =
    course.due_now > 0 ? course.due_now : Math.min(5, Math.max(0, concepts.length));
  const estMinutes = Math.max(2, sessionCount * 2);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Enter" || e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || tag === "BUTTON") return;
      if (concepts.length > 0) {
        e.preventDefault();
        onStartDailySession();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [concepts.length, onStartDailySession]);

  const filteredConcepts = useMemo(() => {
    const q = query.trim().toLowerCase();
    return concepts.filter((c) => {
      if (filter === "due" && c.due_status !== "overdue" && c.due_status !== "due") return false;
      if (filter === "traps" && c.misconceptions.active.length === 0) return false;
      if (filter === "new" && c.mastery.tier !== "unseen") return false;
      if (
        q &&
        !c.title.toLowerCase().includes(q) &&
        !c.aliases.some((a) => a.toLowerCase().includes(q))
      ) {
        return false;
      }
      return true;
    });
  }, [concepts, filter, query]);

  const visibleConcepts = expanded ? filteredConcepts : concepts.slice(0, 5);

  const handleCopyIngest = async () => {
    const text = buildAntigravityPrompt(course.slug, null, "ingest");
    if (await copyTextToClipboard(text)) {
      setCopiedIngest(true);
      setTimeout(() => setCopiedIngest(false), 2200);
    }
  };

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      {/* Compact Course Header + Calm Status Strip */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            {course.title}
          </h1>
          <span className="text-xs text-slate-500 dark:text-slate-400">
            {masteredCount} su {concepts.length} argomenti consolidati
          </span>
        </div>

        <div className="rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 py-3 shadow-xs flex flex-wrap items-center justify-between gap-4 text-xs">
          {/* Readiness */}
          <div className="flex items-center gap-3 min-w-[160px]">
            <div className="space-y-1 flex-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500 dark:text-slate-400">Prontezza esame</span>
                <span className="font-bold text-slate-900 dark:text-white">{readinessPct}%</span>
              </div>
              <div className="h-1.5 w-28 sm:w-36 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                <div
                  className="h-full rounded-full bg-indigo-600 dark:bg-indigo-400 transition-all"
                  style={{ width: `${Math.max(readinessPct > 0 ? 4 : 0, readinessPct)}%` }}
                />
              </div>
            </div>
          </div>

          <div className="hidden sm:block h-6 w-px bg-slate-200 dark:bg-slate-800" />

          {/* Exam Date */}
          <div className="flex items-center gap-2">
            <span className="text-slate-500 dark:text-slate-400">Appello:</span>
            {course.days_to_exam !== null && course.next_exam ? (
              <button
                type="button"
                onClick={onOpenExamSettings}
                className="font-semibold text-slate-900 dark:text-white hover:text-indigo-600 dark:hover:text-indigo-400 cursor-pointer"
              >
                tra {course.days_to_exam} {course.days_to_exam === 1 ? "giorno" : "giorni"} (
                {course.next_exam})
              </button>
            ) : (
              <button
                type="button"
                onClick={onOpenExamSettings}
                className="font-semibold text-indigo-600 dark:text-indigo-400 hover:underline cursor-pointer"
              >
                + Imposta data esame
              </button>
            )}
          </div>

          <div className="hidden sm:block h-6 w-px bg-slate-200 dark:bg-slate-800" />

          {/* Streak */}
          <div className="flex items-center gap-2">
            <span
              className={`w-2 h-2 rounded-full ${
                activity.studied_today ? "bg-emerald-500" : "bg-slate-300 dark:bg-slate-700"
              }`}
            />
            <span className="text-slate-600 dark:text-slate-300 font-medium">
              {activity.streak_days > 0
                ? `${activity.streak_days} ${activity.streak_days === 1 ? "giorno" : "giorni"} di fila`
                : activity.studied_today
                  ? "Attivo oggi"
                  : "Nessuna sessione oggi"}
            </span>
          </div>
        </div>
      </div>

      {/* Single Primary Hero Card */}
      {topConcept ? (
        <div className="rounded-2xl border border-indigo-500/25 bg-gradient-to-br from-indigo-500/[0.08] via-white to-sky-500/[0.04] dark:from-indigo-500/[0.15] dark:via-slate-900 dark:to-slate-900 p-6 sm:p-7 shadow-xs space-y-5">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-indigo-600 text-white">
                {course.due_now > 0
                  ? `${course.due_now} da ripassare oggi`
                  : "Ripassi del giorno in pari"}
              </span>
              <span className="text-xs text-slate-500 dark:text-slate-400">
                ~{estMinutes} min · {sessionCount}{" "}
                {sessionCount === 1 ? "argomento" : "argomenti"}
              </span>
            </div>

            <h2 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white leading-snug">
              {course.due_now > 0
                ? `Inizia da: ${topConcept.title}`
                : `Prossimo consigliato: ${topConcept.title}`}
            </h2>

            {topConcept.summary && (
              <p className="text-sm text-slate-600 dark:text-slate-300 line-clamp-2 leading-relaxed">
                {topConcept.summary}
              </p>
            )}

            {topConcept.misconceptions.active.length > 0 && (
              <p className="text-xs text-rose-600 dark:text-rose-400 font-medium pt-0.5">
                Punto critico da consolidare:{" "}
                {topConcept.misconceptions.active.map((m) => humanizeTag(m.tag)).join(" · ")}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <button
              type="button"
              onClick={onStartDailySession}
              className="px-5 py-3 rounded-xl text-sm font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition cursor-pointer flex items-center gap-2"
            >
              <span>
                {course.due_now > 0 ? "Inizia sessione di oggi" : "Studia prossimi argomenti"}
              </span>
              <span className="text-indigo-200 text-xs font-normal hidden sm:inline">↵ Invio</span>
            </button>

            <span className="text-xs text-slate-500 dark:text-slate-400">
              Modalità suggerita:{" "}
              <strong className="text-slate-700 dark:text-slate-200">
                {MODALITY_LABELS[topConcept.recommended_modality]}
              </strong>
            </span>
          </div>
        </div>
      ) : (
        <div className="rounded-2xl border border-dashed border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 p-8 text-center space-y-3">
          <h2 className="text-base font-bold text-slate-900 dark:text-white">
            Il corso è pronto: aggiungi i tuoi materiali
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto leading-relaxed">
            Inserisci slide PDF, appunti o temi d&apos;esame nella cartella{" "}
            <code className="font-mono">courses/{course.slug}/sources/</code>, poi avvia
            l&apos;estrazione nella chat di Antigravity.
          </p>
          <div className="pt-1">
            <button
              type="button"
              onClick={handleCopyIngest}
              className="px-4 py-2.5 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white transition cursor-pointer"
            >
              {copiedIngest
                ? "Copiato! Incollalo nella chat di Antigravity"
                : "Copia comando per indicizzare i materiali"}
            </button>
          </div>
        </div>
      )}

      {/* Up Next List (Top 5 by default, progressive disclosure for full list) */}
      {concepts.length > 0 && (
        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                {expanded ? `Tutti gli argomenti (${filteredConcepts.length})` : "Prossimi in coda"}
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Ordinati in base a scadenze della memoria e vicinanza all&apos;esame
              </p>
            </div>

            {concepts.length > 5 && (
              <button
                type="button"
                onClick={() => {
                  setExpanded((v) => !v);
                  setFilter("all");
                  setQuery("");
                }}
                className="text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:underline cursor-pointer"
              >
                {expanded ? "Mostra solo i primi 5" : `Vedi tutti (${concepts.length})`}
              </button>
            )}
          </div>

          {expanded && (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 pt-1">
              <div className="flex flex-wrap gap-1.5">
                {(Object.keys(FILTER_LABELS) as QueueFilter[]).map((key) => {
                  const active = filter === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setFilter(key)}
                      className={`px-3 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                        active
                          ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900"
                          : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
                      }`}
                    >
                      {FILTER_LABELS[key]}
                    </button>
                  );
                })}
              </div>

              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Cerca argomento..."
                className="px-3 py-1.5 rounded-xl text-xs border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 sm:w-56"
              />
            </div>
          )}

          {visibleConcepts.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-500 dark:text-slate-400 border border-dashed border-slate-200 dark:border-slate-800 rounded-xl">
              Nessun argomento corrisponde alla ricerca.
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800/80">
              {visibleConcepts.map((c) => {
                const tier = TIER_META[c.mastery.tier];
                const isDue = c.due_status === "overdue" || c.due_status === "due";
                const dueMeta = DUE_META[c.due_status] || DUE_META.new;
                const hasTrap = c.misconceptions.active.length > 0;

                return (
                  <div
                    key={c.concept_id}
                    className="py-3 flex items-center justify-between gap-3 hover:bg-slate-50/80 dark:hover:bg-slate-800/30 px-2.5 -mx-2.5 rounded-xl transition"
                  >
                    <button
                      type="button"
                      onClick={() => onOpenInPath(c.concept_id)}
                      className="flex items-start gap-3 min-w-0 text-left flex-1 cursor-pointer"
                    >
                      <span
                        className={`mt-1.5 w-2.5 h-2.5 rounded-full shrink-0 ${tier.dot}`}
                        title={tier.label}
                      />
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
                            {c.title}
                          </span>
                          {isDue && (
                            <span
                              className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${dueMeta.badge}`}
                            >
                              {dueMeta.label}
                            </span>
                          )}
                          {hasTrap && (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-rose-500/10 text-rose-700 dark:text-rose-300">
                              Punto critico
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-slate-500 dark:text-slate-400 truncate">
                          {MODALITY_LABELS[c.recommended_modality]} ·{" "}
                          {formatRelativeDue(c, course.as_of)}
                        </p>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => onStartConcept(c.concept_id)}
                      className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 hover:bg-indigo-600 hover:text-white dark:hover:bg-indigo-600 transition cursor-pointer shrink-0"
                    >
                      Studia →
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
