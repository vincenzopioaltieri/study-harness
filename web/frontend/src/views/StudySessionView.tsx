import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ALL_MODALITIES,
  buildAntigravityPrompt,
  copyTextToClipboard,
  formatHumanInterval,
  humanizeTag,
  mapSimpleGradeToAssessment,
  MODALITY_LABELS,
  submitOverride,
  submitSelfAssess,
  TIER_META,
} from "../api";
import type {
  ConceptItem,
  DashboardPayload,
  Modality,
  SimpleGrade,
} from "../types";

interface StudySessionViewProps {
  dashboard: DashboardPayload;
  sessionQueue: string[];
  activeConceptId: string | null;
  baselineReadiness: number | null;
  onSelectConcept: (conceptId: string) => void;
  onStartMore: () => void;
  onExitSession: () => void;
  onDashboardUpdate: (next: DashboardPayload) => void;
}

type SessionPhase = "think" | "verify" | "complete";

interface LastRatedState {
  eventId: string;
  conceptTitle: string;
  grade: SimpleGrade;
  intervalLabel: string;
}

const MODALITY_PROMPTS: Record<Modality, string> = {
  recall: "Prova a enunciare a voce o su carta definizioni, formule e ipotesi chiave.",
  explanation: "Spiega con parole tue l'intuizione e perché questo concetto è utile nel corso.",
  derivation: "Imposta e sviluppa i passaggi principali della dimostrazione o derivazione.",
  problem_solving: "Risolvi il problema passo dopo passo controllando ipotesi e calcoli.",
  application: "Applica il concetto a un caso concreto valutandone scelte e limiti.",
  transfer: "Ragiona su cosa accade in un caso limite o cambiando una delle ipotesi.",
};

const PROP_KIND_LABELS: Record<string, string> = {
  definition: "Definizione",
  theorem: "Teorema",
  formula: "Formula",
  procedure: "Procedura",
  fact: "Proprietà",
  counterexample: "Controesempio",
};

const GRADE_BUTTONS: Array<{
  grade: SimpleGrade;
  label: string;
  keyHint: string;
  cls: string;
}> = [
  {
    grade: 1,
    label: "Ripeti",
    keyHint: "1",
    cls: "border-rose-500/30 bg-rose-500/[0.06] hover:bg-rose-500/15 text-rose-700 dark:text-rose-300",
  },
  {
    grade: 2,
    label: "Difficile",
    keyHint: "2",
    cls: "border-amber-500/30 bg-amber-500/[0.06] hover:bg-amber-500/15 text-amber-700 dark:text-amber-300",
  },
  {
    grade: 3,
    label: "Bene",
    keyHint: "3",
    cls: "border-emerald-500/30 bg-emerald-500/[0.06] hover:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  },
  {
    grade: 4,
    label: "Facile",
    keyHint: "4",
    cls: "border-sky-500/30 bg-sky-500/[0.06] hover:bg-sky-500/15 text-sky-700 dark:text-sky-300",
  },
];

export function StudySessionView({
  dashboard,
  sessionQueue,
  activeConceptId,
  baselineReadiness,
  onSelectConcept,
  onStartMore,
  onExitSession,
  onDashboardUpdate,
}: StudySessionViewProps) {
  const { concepts, course } = dashboard;

  const conceptsById = useMemo(
    () => Object.fromEntries(concepts.map((c) => [c.concept_id, c])),
    [concepts],
  );

  const propsById = useMemo(() => {
    const map: Record<string, string> = {};
    concepts.forEach((c) => {
      c.propositions.forEach((p) => {
        if (p.prop_id && p.statement) map[p.prop_id] = p.statement;
      });
    });
    return map;
  }, [concepts]);

  const effectiveQueue = useMemo(() => {
    const valid = sessionQueue.filter((id) => Boolean(conceptsById[id]));
    if (valid.length > 0) return valid;
    return concepts.slice(0, 5).map((c) => c.concept_id);
  }, [sessionQueue, conceptsById, concepts]);

  const queueKey = effectiveQueue.join("|");

  const [stepIndex, setStepIndex] = useState<number>(() => {
    if (!activeConceptId) return 0;
    const idx = effectiveQueue.indexOf(activeConceptId);
    return idx >= 0 ? idx : 0;
  });
  const [phase, setPhase] = useState<SessionPhase>("think");
  const [hintsUsed, setHintsUsed] = useState<0 | 1 | 2>(0);
  const [modality, setModality] = useState<Modality>("recall");
  const [showModalityPicker, setShowModalityPicker] = useState(false);
  const [activeProblemId, setActiveProblemId] = useState<string | null>(null);
  const [showChains, setShowChains] = useState(false);
  const [showProblems, setShowProblems] = useState(false);
  const [revealedSolutions, setRevealedSolutions] = useState<Record<string, boolean>>({});
  const [completedCount, setCompletedCount] = useState(0);

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [aiMenuOpen, setAiMenuOpen] = useState(false);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const [lastRated, setLastRated] = useState<LastRatedState | null>(null);
  const [undoPickerOpen, setUndoPickerOpen] = useState(false);

  // Reset session progress whenever a new sessionQueue is started
  useEffect(() => {
    const idx = activeConceptId ? effectiveQueue.indexOf(activeConceptId) : 0;
    setStepIndex(idx >= 0 ? idx : 0);
    setPhase("think");
    setCompletedCount(0);
  }, [queueKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const currentConceptId = effectiveQueue[stepIndex] ?? activeConceptId ?? concepts[0]?.concept_id;
  const concept: ConceptItem | null = currentConceptId
    ? conceptsById[currentConceptId] ?? null
    : null;

  useEffect(() => {
    if (!concept) return;
    setHintsUsed(0);
    setModality(concept.recommended_modality);
    setShowModalityPicker(false);
    setActiveProblemId(
      concept.recommended_modality === "problem_solving" && concept.problems[0]
        ? concept.problems[0].problem_id
        : null,
    );
    setShowChains(false);
    setShowProblems(false);
    setRevealedSolutions({});
    setAiMenuOpen(false);
    setErrorMsg(null);
  }, [concept?.concept_id]);

  // Auto-dismiss lastRated toast after 7s unless user opened the grade picker
  useEffect(() => {
    if (!lastRated || undoPickerOpen) return;
    const timer = window.setTimeout(() => setLastRated(null), 7000);
    return () => window.clearTimeout(timer);
  }, [lastRated, undoPickerOpen]);

  const hintItems = useMemo(() => {
    if (!concept) return [];
    const items: Array<{ title: string; body: string }> = [];
    if (concept.summary) {
      items.push({ title: "Spunto · Idea chiave", body: concept.summary });
    }
    if (concept.propositions[0]) {
      items.push({
        title: "Traccia · Risultato di riferimento",
        body: concept.propositions[0].statement,
      });
    } else if (concept.chains[0]?.justification) {
      items.push({
        title: "Traccia · Passaggio chiave",
        body: concept.chains[0].justification,
      });
    }
    return items;
  }, [concept]);

  const maxAvailableHints = Math.min(2, hintItems.length) as 0 | 1 | 2;

  const handleRevealHint = useCallback(() => {
    setHintsUsed((prev) => {
      if (prev >= maxAvailableHints) return prev;
      return (prev + 1) as 0 | 1 | 2;
    });
  }, [maxAvailableHints]);

  const getIntervalLabel = useCallback(
    (c: ConceptItem, grade: SimpleGrade, usedHints: 0 | 1 | 2): string => {
      // If 2 hints were used, FSRS maps Grade 3 to Rating 2 (Hard)
      const effectiveRating = grade === 3 && usedHints >= 2 ? 2 : grade;
      const key = String(effectiveRating) as "1" | "2" | "3" | "4";
      const days = c.next_intervals_days?.[key];
      return formatHumanInterval(days);
    },
    [],
  );

  const handleRate = useCallback(
    async (grade: SimpleGrade) => {
      if (!concept || submitting) return;
      if (grade === 4 && hintsUsed > 0) return;

      setSubmitting(true);
      setErrorMsg(null);
      const mapped = mapSimpleGradeToAssessment(grade, hintsUsed);
      const intervalLabel = getIntervalLabel(concept, grade, hintsUsed);

      try {
        const res = await submitSelfAssess(course.slug, {
          concept_id: concept.concept_id,
          modality,
          problem_id: activeProblemId,
          mode: "review",
          ...mapped,
        });
        onDashboardUpdate(res.dashboard);
        setCompletedCount((n) => n + 1);
        setLastRated({
          eventId: res.event_id,
          conceptTitle: concept.title,
          grade,
          intervalLabel,
        });
        setUndoPickerOpen(false);

        const nextIdx = stepIndex + 1;
        if (nextIdx < effectiveQueue.length) {
          const nextId = effectiveQueue[nextIdx];
          setStepIndex(nextIdx);
          onSelectConcept(nextId);
          setPhase("think");
        } else {
          setPhase("complete");
        }
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Impossibile salvare la valutazione");
      } finally {
        setSubmitting(false);
      }
    },
    [
      concept,
      submitting,
      hintsUsed,
      getIntervalLabel,
      course.slug,
      modality,
      activeProblemId,
      onDashboardUpdate,
      stepIndex,
      effectiveQueue,
      onSelectConcept,
    ],
  );

  const handleQuickOverride = async (newGrade: SimpleGrade) => {
    if (!lastRated || submitting) return;
    setSubmitting(true);
    setErrorMsg(null);
    const mapped = mapSimpleGradeToAssessment(newGrade, 0);
    try {
      const res = await submitOverride(course.slug, {
        target_event_id: lastRated.eventId,
        reason: "Correzione rapida voto dalla sessione di studio",
        patched_fields: mapped,
      });
      onDashboardUpdate(res.dashboard);
      setLastRated(null);
      setUndoPickerOpen(false);
      setToastMsg("Voto aggiornato!");
      window.setTimeout(() => setToastMsg(null), 2400);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Errore durante l'aggiornamento del voto");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCopyAiPrompt = async (variant: "study" | "photo") => {
    if (!concept) return;
    const txt = buildAntigravityPrompt(course.slug, concept, variant, modality);
    setAiMenuOpen(false);
    if (await copyTextToClipboard(txt)) {
      setToastMsg("Prompt copiato — incollalo nella chat di Antigravity");
      window.setTimeout(() => setToastMsg(null), 3000);
    }
  };

  // Keyboard-first study flow: Space -> Reveal, H -> Hint, 1..4 -> Rate, Z -> Undo picker, Esc -> Exit
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;

      if (e.key === "Escape") {
        if (aiMenuOpen) {
          setAiMenuOpen(false);
        } else if (undoPickerOpen) {
          setUndoPickerOpen(false);
        } else {
          onExitSession();
        }
        return;
      }

      if ((e.key === "z" || e.key === "Z") && lastRated) {
        e.preventDefault();
        setUndoPickerOpen((v) => !v);
        return;
      }

      if (phase === "think") {
        if (e.code === "Space") {
          e.preventDefault();
          setPhase("verify");
        } else if ((e.key === "h" || e.key === "H") && !e.metaKey && !e.ctrlKey) {
          e.preventDefault();
          handleRevealHint();
        }
      } else if (phase === "verify" && !submitting) {
        if (e.key === "1") {
          e.preventDefault();
          void handleRate(1);
        } else if (e.key === "2") {
          e.preventDefault();
          void handleRate(2);
        } else if (e.key === "3") {
          e.preventDefault();
          void handleRate(3);
        } else if (e.key === "4" && hintsUsed === 0) {
          e.preventDefault();
          void handleRate(4);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    phase,
    submitting,
    hintsUsed,
    aiMenuOpen,
    undoPickerOpen,
    lastRated,
    onExitSession,
    handleRevealHint,
    handleRate,
  ]);

  if (!concept) {
    return (
      <div className="max-w-xl mx-auto rounded-2xl border border-dashed border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 p-10 text-center space-y-3">
        <p className="text-sm font-medium text-slate-700 dark:text-slate-200">
          Nessun argomento disponibile per iniziare a studiare.
        </p>
        <button
          type="button"
          onClick={onExitSession}
          className="px-4 py-2 rounded-xl text-xs font-semibold bg-indigo-600 text-white cursor-pointer"
        >
          Torna a Oggi
        </button>
      </div>
    );
  }

  const totalSteps = Math.max(1, effectiveQueue.length);
  const progressPct =
    phase === "complete"
      ? 100
      : Math.min(100, Math.round(((stepIndex + (phase === "verify" ? 0.5 : 0)) / totalSteps) * 100));

  const activeProblem = activeProblemId
    ? concept.problems.find((p) => p.problem_id === activeProblemId) ?? null
    : null;

  const currentReadinessPct = Math.round((course.summary?.course_exam_readiness || 0) * 100);
  const baselinePct =
    baselineReadiness !== null ? Math.round(baselineReadiness * 100) : currentReadinessPct;
  const readinessDelta = currentReadinessPct - baselinePct;

  return (
    <div className="max-w-2xl mx-auto space-y-5 pb-16">
      {/* Minimal Session Progress Bar */}
      <div className="flex items-center justify-between gap-4">
        <button
          type="button"
          onClick={onExitSession}
          className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition cursor-pointer shrink-0"
        >
          ← Fine
        </button>

        <div className="flex-1 flex items-center gap-3 max-w-md">
          <div className="h-2 flex-1 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
            <div
              className="h-full rounded-full bg-indigo-600 dark:bg-indigo-400 transition-all duration-300"
              style={{ width: `${Math.max(6, progressPct)}%` }}
            />
          </div>
          <span className="text-xs font-semibold text-slate-500 dark:text-slate-400 tabular-nums shrink-0">
            {phase === "complete" ? `${totalSteps}/${totalSteps}` : `${stepIndex + 1} di ${totalSteps}`}
          </span>
        </div>

        {/* Discrete Secondary AI Helper */}
        <div className="relative shrink-0">
          <button
            type="button"
            onClick={() => setAiMenuOpen((v) => !v)}
            className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition cursor-pointer"
          >
            Tutor AI ↗
          </button>

          {aiMenuOpen && (
            <div className="absolute right-0 mt-1.5 w-64 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-lg p-1.5 z-30 space-y-1">
              <button
                type="button"
                onClick={() => handleCopyAiPrompt("study")}
                className="w-full text-left px-3 py-2 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer space-y-0.5"
              >
                <div className="font-semibold text-slate-900 dark:text-white">
                  Studia passo-passo in chat
                </div>
                <div className="text-slate-500 dark:text-slate-400">
                  Copia la richiesta per Antigravity
                </div>
              </button>
              <button
                type="button"
                onClick={() => handleCopyAiPrompt("photo")}
                className="w-full text-left px-3 py-2 rounded-lg text-xs hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer space-y-0.5"
              >
                <div className="font-semibold text-slate-900 dark:text-white">
                  Fai correggere foto svolgimento
                </div>
                <div className="text-slate-500 dark:text-slate-400">
                  Incolla poi foto + testo in chat
                </div>
              </button>
            </div>
          )}
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-700 dark:text-rose-300">
          {errorMsg}
        </div>
      )}

      {/* ==================== PHASE 3: SESSION COMPLETE ==================== */}
      {phase === "complete" ? (
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-8 sm:p-10 text-center space-y-6 shadow-xs">
          <div className="w-12 h-12 rounded-2xl bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 mx-auto flex items-center justify-center text-xl font-bold">
            ✓
          </div>

          <div className="space-y-2">
            <h2 className="text-2xl font-bold text-slate-900 dark:text-white">
              Ottimo lavoro, sessione completata!
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-300">
              Hai valutato{" "}
              <strong>
                {completedCount} {completedCount === 1 ? "argomento" : "argomenti"}
              </strong>
              . Prontezza esame:{" "}
              <strong className="text-slate-900 dark:text-white">{currentReadinessPct}%</strong>
              {readinessDelta > 0 && (
                <span className="ml-1.5 px-2 py-0.5 rounded-full text-xs font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                  +{readinessDelta}%
                </span>
              )}
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <button
              type="button"
              onClick={onExitSession}
              className="px-5 py-2.5 rounded-xl text-sm font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition cursor-pointer"
            >
              Torna a Oggi
            </button>
            <button
              type="button"
              onClick={() => {
                onStartMore();
                setStepIndex(0);
                setCompletedCount(0);
                setPhase("think");
              }}
              className="px-4 py-2.5 rounded-xl text-sm font-medium border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-slate-700 dark:text-slate-200 transition cursor-pointer"
            >
              Continua con altri 5 →
            </button>
          </div>
        </div>
      ) : (
        /* ==================== PHASES 1 & 2: FOCUSED FLASHCARD ==================== */
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 sm:p-8 shadow-xs space-y-6">
          {/* Card Header: Modality Pill + Mastery Badge */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setShowModalityPicker((v) => !v)}
                  className="px-2.5 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 hover:bg-indigo-500/20 transition cursor-pointer"
                  title="Cambia modalità di studio"
                >
                  {MODALITY_LABELS[modality]} ▾
                </button>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                    TIER_META[concept.mastery.tier].badge
                  }`}
                >
                  {TIER_META[concept.mastery.tier].label}
                </span>
              </div>

              {concept.problems.length > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    setActiveProblemId((cur) =>
                      cur ? null : concept.problems[0]?.problem_id ?? null,
                    )
                  }
                  className={`text-xs font-medium cursor-pointer ${
                    activeProblem
                      ? "text-indigo-600 dark:text-indigo-400 font-semibold"
                      : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                  }`}
                >
                  {activeProblem ? "✓ Traccia d'esame attiva" : "Usa traccia d'esame"}
                </button>
              )}
            </div>

            {showModalityPicker && (
              <div className="flex flex-wrap gap-1.5 p-2 rounded-xl bg-slate-50 dark:bg-slate-800/70 border border-slate-200/70 dark:border-slate-800">
                {ALL_MODALITIES.map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => {
                      setModality(m);
                      setShowModalityPicker(false);
                    }}
                    className={`px-2.5 py-1 rounded-lg text-xs font-medium cursor-pointer ${
                      modality === m
                        ? "bg-indigo-600 text-white"
                        : "text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-700"
                    }`}
                  >
                    {MODALITY_LABELS[m]}
                  </button>
                ))}
              </div>
            )}

            <h1 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white leading-snug">
              {concept.title}
            </h1>
          </div>

          {/* Prompt / Task Box */}
          <div className="rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-800 p-4 space-y-2">
            {activeProblem ? (
              <>
                <div className="text-xs font-semibold text-indigo-600 dark:text-indigo-400">
                  Traccia d&apos;esame
                  {activeProblem.exam_date_ref ? ` (${activeProblem.exam_date_ref})` : ""}
                </div>
                <p className="text-sm text-slate-800 dark:text-slate-100 leading-relaxed font-medium">
                  {activeProblem.prompt_summary}
                </p>
              </>
            ) : (
              <p className="text-sm text-slate-700 dark:text-slate-200 leading-relaxed">
                {MODALITY_PROMPTS[modality]}
              </p>
            )}
          </div>

          {/* Calm Active Misconception Warning */}
          {concept.misconceptions.active.length > 0 && (
            <div className="rounded-xl bg-rose-500/[0.08] border border-rose-500/25 px-4 py-3 text-xs text-rose-800 dark:text-rose-200">
              <strong className="font-semibold">Fai attenzione a: </strong>
              {concept.misconceptions.active.map((m) => humanizeTag(m.tag)).join(" · ")}
            </div>
          )}

          {/* ==================== PHASE 1: THINK ==================== */}
          {phase === "think" ? (
            <div className="space-y-5 pt-1">
              {hintsUsed > 0 && (
                <div className="space-y-2.5">
                  {hintItems.slice(0, hintsUsed).map((h) => (
                    <div
                      key={h.title}
                      className="rounded-xl border border-amber-500/30 bg-amber-500/[0.07] p-3.5 space-y-1"
                    >
                      <div className="text-xs font-semibold text-amber-700 dark:text-amber-300">
                        {h.title}
                      </div>
                      <p className="text-xs text-slate-700 dark:text-slate-200 leading-relaxed">
                        {h.body}
                      </p>
                    </div>
                  ))}
                </div>
              )}

              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 pt-2">
                {hintsUsed < maxAvailableHints && (
                  <button
                    type="button"
                    onClick={handleRevealHint}
                    className="px-4 py-3 rounded-xl text-xs font-semibold border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:border-indigo-400 transition cursor-pointer"
                  >
                    {hintsUsed === 0 ? "Dammi un indizio (H)" : "Altro indizio (H)"}
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => setPhase("verify")}
                  className="flex-1 py-3 px-5 rounded-xl text-sm font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition cursor-pointer"
                >
                  Mostra risposta · Spazio
                </button>
              </div>
            </div>
          ) : (
            /* ==================== PHASE 2: VERIFY & 4-BUTTON RATE ==================== */
            <div className="space-y-6 pt-2 border-t border-slate-100 dark:border-slate-800">
              {/* Immediate Answer / Key Points */}
              <div className="space-y-3">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Soluzione & Punti Chiave
                </h3>

                {activeProblem?.solution_outline && (
                  <div className="p-3.5 rounded-xl border border-indigo-500/30 bg-indigo-500/[0.06] space-y-1">
                    <div className="text-xs font-semibold text-indigo-700 dark:text-indigo-300">
                      Traccia della soluzione d&apos;esame
                    </div>
                    <p className="text-xs text-slate-800 dark:text-slate-200 leading-relaxed">
                      {activeProblem.solution_outline}
                    </p>
                  </div>
                )}

                {concept.summary && (
                  <p className="text-sm text-slate-700 dark:text-slate-200 leading-relaxed">
                    {concept.summary}
                  </p>
                )}

                {concept.propositions.length > 0 && (
                  <div className="space-y-2">
                    {concept.propositions.map((p) => (
                      <div
                        key={p.prop_id}
                        className="p-3.5 rounded-xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/30 space-y-1"
                      >
                        <span className="inline-block px-2 py-0.5 rounded-md text-[11px] font-semibold bg-indigo-500/10 text-indigo-700 dark:text-indigo-300">
                          {PROP_KIND_LABELS[p.kind] || p.kind}
                        </span>
                        <p className="text-xs sm:text-sm text-slate-800 dark:text-slate-200 leading-relaxed">
                          {p.statement}
                        </p>
                      </div>
                    ))}
                  </div>
                )}

                {/* Secondary Pills for Chains & Extra Problems */}
                {(concept.chains.length > 0 || concept.problems.length > 0) && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {concept.chains.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setShowChains((v) => !v)}
                        className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700 cursor-pointer"
                      >
                        {showChains ? "▾" : "▸"} Passaggi dimostrativi ({concept.chains.length})
                      </button>
                    )}
                    {concept.problems.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setShowProblems((v) => !v)}
                        className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700 cursor-pointer"
                      >
                        {showProblems ? "▾" : "▸"} Esercizi d&apos;esame ({concept.problems.length})
                      </button>
                    )}
                  </div>
                )}

                {showChains && (
                  <div className="space-y-2 pt-1">
                    {concept.chains.map((ch) => (
                      <div
                        key={ch.chain_id}
                        className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 text-xs space-y-1"
                      >
                        {ch.premises.length > 0 && (
                          <p className="text-slate-500 dark:text-slate-400">
                            <strong>Da:</strong>{" "}
                            {ch.premises.map((pid) => propsById[pid] || "premessa").join(" + ")}
                          </p>
                        )}
                        <p className="font-medium text-slate-900 dark:text-slate-100">
                          → {(ch.conclusion && propsById[ch.conclusion]) || "conclusione"}
                        </p>
                        {ch.justification && (
                          <p className="text-slate-600 dark:text-slate-300">{ch.justification}</p>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {showProblems && (
                  <div className="space-y-2 pt-1">
                    {concept.problems.map((pr) => {
                      const open = Boolean(revealedSolutions[pr.problem_id]);
                      return (
                        <div
                          key={pr.problem_id}
                          className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 text-xs space-y-1.5"
                        >
                          <p className="font-medium text-slate-900 dark:text-slate-100">
                            {pr.prompt_summary}
                          </p>
                          {pr.solution_outline && (
                            <>
                              <button
                                type="button"
                                onClick={() =>
                                  setRevealedSolutions((prev) => ({
                                    ...prev,
                                    [pr.problem_id]: !open,
                                  }))
                                }
                                className="text-indigo-600 dark:text-indigo-400 font-semibold hover:underline cursor-pointer"
                              >
                                {open ? "Nascondi soluzione" : "Mostra soluzione"}
                              </button>
                              {open && (
                                <p className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                                  {pr.solution_outline}
                                </p>
                              )}
                            </>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* 4-Button Natural Rating Bar */}
              <div className="space-y-2.5 pt-2 border-t border-slate-100 dark:border-slate-800">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-700 dark:text-slate-200">
                    Com&apos;è andata?
                  </span>
                  <span className="text-slate-400 hidden sm:inline">Tasti rapidi 1 – 4</span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  {GRADE_BUTTONS.map((btn) => {
                    const disabled = submitting || (btn.grade === 4 && hintsUsed > 0);
                    const subLabel =
                      btn.grade === 4 && hintsUsed > 0
                        ? "Usato indizio"
                        : getIntervalLabel(concept, btn.grade, hintsUsed);

                    return (
                      <button
                        key={btn.grade}
                        type="button"
                        disabled={disabled}
                        onClick={() => void handleRate(btn.grade)}
                        className={`p-3 rounded-xl border text-center transition flex flex-col items-center justify-center gap-0.5 ${
                          disabled
                            ? "opacity-35 cursor-not-allowed border-slate-200 dark:border-slate-800 text-slate-400"
                            : `${btn.cls} cursor-pointer`
                        }`}
                      >
                        <div className="text-sm font-bold flex items-center gap-1.5">
                          <span>{btn.label}</span>
                          <span className="text-[11px] opacity-60 font-mono">{btn.keyHint}</span>
                        </div>
                        <span className="text-xs opacity-80">{subLabel}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Floating Toast (AI Prompt Copied or Quick 1-Click Grade Override) */}
      {(toastMsg || lastRated) && (
        <div className="fixed bottom-5 left-1/2 -translate-x-1/2 z-40 max-w-md w-[calc(100%-2rem)]">
          <div className="rounded-2xl bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 px-4 py-3 shadow-lg text-xs space-y-2">
            {toastMsg ? (
              <div className="text-center font-medium">{toastMsg}</div>
            ) : (
              lastRated && (
                <>
                  <div className="flex items-center justify-between gap-3">
                    <span className="truncate">
                      Salvato · prossimo ripasso:{" "}
                      <strong>{lastRated.intervalLabel.toLowerCase()}</strong>
                    </span>
                    <button
                      type="button"
                      onClick={() => setUndoPickerOpen((v) => !v)}
                      className="font-semibold text-indigo-300 dark:text-indigo-600 hover:underline shrink-0 cursor-pointer"
                    >
                      {undoPickerOpen ? "Chiudi" : "Cambia voto (Z)"}
                    </button>
                  </div>

                  {undoPickerOpen && (
                    <div className="grid grid-cols-4 gap-1.5 pt-1">
                      {GRADE_BUTTONS.map((b) => (
                        <button
                          key={b.grade}
                          type="button"
                          disabled={submitting}
                          onClick={() => void handleQuickOverride(b.grade)}
                          className={`py-1.5 rounded-lg font-semibold border cursor-pointer ${
                            lastRated.grade === b.grade
                              ? "bg-indigo-600 text-white border-indigo-500"
                              : "border-slate-700 dark:border-slate-300 hover:bg-slate-800 dark:hover:bg-slate-200"
                          }`}
                        >
                          {b.label}
                        </button>
                      ))}
                    </div>
                  )}
                </>
              )
            )}
          </div>
        </div>
      )}
    </div>
  );
}
