import { useEffect, useState, type FormEvent } from "react";
import {
  ALL_MODALITIES,
  buildAntigravityPrompt,
  copyTextToClipboard,
  createCourse,
  fetchExamRules,
  MODALITY_LABELS,
  slugifyCourseTitle,
  updateExamRules,
} from "../api";
import type { CourseInfo, DashboardPayload, ExamRules, Modality } from "../types";

interface CourseExamViewProps {
  courses: CourseInfo[];
  activeSlug: string;
  onSelectCourse: (slug: string) => void;
  onCourseCreated: (slug: string) => Promise<void>;
  onDashboardUpdate: (next: DashboardPayload) => void;
}

const SLUG_RE = /^[a-z0-9]+(?:[-_][a-z0-9]+)*$/;

const EXAM_STYLE_PRESETS: Array<{
  value: string;
  title: string;
  desc: string;
}> = [
  {
    value: "proof_and_computation",
    title: "Teoria ed Esercizi",
    desc: "Domande teoriche, dimostrazioni ed esercizi svolti",
  },
  {
    value: "proof_heavy",
    title: "Teoria e Orale",
    desc: "Focus su definizioni, ipotesi e passaggi dimostrativi",
  },
  {
    value: "applied_engineering",
    title: "Pratico e Progettuale",
    desc: "Focus su esercizi, scelte progettuali e casi pratici",
  },
];

export function CourseExamView({
  courses,
  activeSlug,
  onSelectCourse,
  onCourseCreated,
  onDashboardUpdate,
}: CourseExamViewProps) {
  const [rules, setRules] = useState<ExamRules | null>(null);
  const [loadingRules, setLoadingRules] = useState(false);
  const [savingRules, setSavingRules] = useState(false);
  const [newDate, setNewDate] = useState("");
  const [aidsText, setAidsText] = useState("");
  const [shortcutsText, setShortcutsText] = useState("");
  const [statusMsg, setStatusMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [copiedIngest, setCopiedIngest] = useState(false);

  // Create new course state (auto-slugified from title)
  const [showNewCourseForm, setShowNewCourseForm] = useState(courses.length === 0);
  const [newTitle, setNewTitle] = useState("");
  const [customSlug, setCustomSlug] = useState("");
  const [editingSlug, setEditingSlug] = useState(false);
  const [newLang, setNewLang] = useState("it");
  const [newExamDate, setNewExamDate] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (courses.length === 0) setShowNewCourseForm(true);
  }, [courses.length]);

  useEffect(() => {
    if (!activeSlug) {
      setRules(null);
      return;
    }
    let cancelled = false;
    setLoadingRules(true);
    setStatusMsg(null);
    fetchExamRules(activeSlug)
      .then((r) => {
        if (cancelled) return;
        setRules(r);
        setAidsText(r.allowed_aids.join("\n"));
        setShortcutsText(r.forbidden_shortcuts.join("\n"));
      })
      .catch((err) => {
        if (!cancelled) {
          setStatusMsg({
            type: "err",
            text: err instanceof Error ? err.message : "Impossibile caricare le impostazioni",
          });
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingRules(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeSlug]);

  const effectiveNewSlug = (editingSlug ? customSlug : slugifyCourseTitle(newTitle)).trim();
  const slugValid = effectiveNewSlug.length >= 2 && SLUG_RE.test(effectiveNewSlug);

  const handleCreateCourse = async (e: FormEvent) => {
    e.preventDefault();
    if (!slugValid) return;
    setCreating(true);
    setStatusMsg(null);
    try {
      await createCourse({
        slug: effectiveNewSlug,
        course_title: newTitle.trim() || undefined,
        exam_language: newLang,
        exam_dates: newExamDate ? [newExamDate] : [],
      });
      setNewTitle("");
      setCustomSlug("");
      setEditingSlug(false);
      setNewExamDate("");
      setShowNewCourseForm(false);
      await onCourseCreated(effectiveNewSlug);
      setStatusMsg({
        type: "ok",
        text: `Corso creato! Ora puoi aggiungere i PDF in courses/${effectiveNewSlug}/sources/.`,
      });
    } catch (err) {
      setStatusMsg({
        type: "err",
        text: err instanceof Error ? err.message : "Errore durante la creazione del corso",
      });
    } finally {
      setCreating(false);
    }
  };

  const handleAddDate = () => {
    if (!rules || !newDate) return;
    if (!rules.exam_dates.includes(newDate)) {
      setRules({
        ...rules,
        exam_dates: [...rules.exam_dates, newDate].sort(),
      });
    }
    setNewDate("");
  };

  const handleRemoveDate = (d: string) => {
    if (!rules) return;
    setRules({ ...rules, exam_dates: rules.exam_dates.filter((x) => x !== d) });
  };

  const handleToggleModality = (mod: Modality) => {
    if (!rules) return;
    const exists = rules.modalities_required.includes(mod);
    if (exists && rules.modalities_required.length <= 1) return;
    const next = exists
      ? rules.modalities_required.filter((m) => m !== mod)
      : [...rules.modalities_required, mod];
    setRules({ ...rules, modalities_required: next });
  };

  const handleSaveRules = async (e: FormEvent) => {
    e.preventDefault();
    if (!rules) return;
    setSavingRules(true);
    setStatusMsg(null);
    try {
      const mergedDates =
        newDate && !rules.exam_dates.includes(newDate)
          ? [...rules.exam_dates, newDate].sort()
          : rules.exam_dates;
      if (newDate) setNewDate("");

      const allowed_aids = aidsText
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
      const forbidden_shortcuts = shortcutsText
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);

      const { schema_version: _sv, course_slug: _cs, ...editableRules } = rules;
      const res = await updateExamRules(activeSlug, {
        ...editableRules,
        exam_dates: mergedDates,
        material_languages: rules.material_languages.length
          ? rules.material_languages
          : [rules.exam_language],
        allowed_aids,
        forbidden_shortcuts,
      });
      setRules(res.exam_rules);
      onDashboardUpdate(res.dashboard);
      setStatusMsg({
        type: "ok",
        text: "Impostazioni salvate e piano di studio aggiornato.",
      });
    } catch (err) {
      setStatusMsg({
        type: "err",
        text: err instanceof Error ? err.message : "Errore durante il salvataggio",
      });
    } finally {
      setSavingRules(false);
    }
  };

  const handleCopyIngest = async () => {
    const txt = buildAntigravityPrompt(activeSlug, null, "ingest");
    if (await copyTextToClipboard(txt)) {
      setCopiedIngest(true);
      setTimeout(() => setCopiedIngest(false), 2400);
    }
  };

  const isPresetKnown =
    rules !== null && EXAM_STYLE_PRESETS.some((p) => p.value === rules.rigor_level);

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      {statusMsg && (
        <div
          className={`rounded-xl px-4 py-3 text-xs font-medium border ${
            statusMsg.type === "ok"
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-800 dark:text-emerald-200"
              : "bg-rose-500/10 border-rose-500/30 text-rose-700 dark:text-rose-300"
          }`}
        >
          {statusMsg.text}
        </div>
      )}

      {/* Courses List + New Course Toggle */}
      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900 dark:text-white">I tuoi corsi</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Seleziona il corso attivo o creane uno nuovo
            </p>
          </div>
          {courses.length > 0 && (
            <button
              type="button"
              onClick={() => setShowNewCourseForm((v) => !v)}
              className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700 transition cursor-pointer"
            >
              {showNewCourseForm ? "Chiudi" : "+ Nuovo corso"}
            </button>
          )}
        </div>

        {courses.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {courses.map((c) => {
              const active = c.slug === activeSlug;
              const pct = Math.round((c.summary?.course_exam_readiness || 0) * 100);
              return (
                <button
                  key={c.slug}
                  type="button"
                  onClick={() => onSelectCourse(c.slug)}
                  className={`p-3.5 rounded-xl border text-left transition cursor-pointer space-y-1 ${
                    active
                      ? "border-indigo-600 bg-indigo-500/[0.08] ring-1 ring-indigo-600"
                      : "border-slate-200 dark:border-slate-800 hover:border-indigo-400"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-bold text-slate-900 dark:text-white truncate">
                      {c.title}
                    </span>
                    <span className="text-xs font-semibold text-indigo-600 dark:text-indigo-400 shrink-0">
                      {pct}%
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {c.summary?.total_concepts || 0} argomenti
                    {c.next_exam ? ` · Esame ${c.next_exam}` : " · Nessuna data esame"}
                  </p>
                </button>
              );
            })}
          </div>
        )}

        {showNewCourseForm && (
          <form
            onSubmit={handleCreateCourse}
            className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-800/40 p-4 space-y-3"
          >
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Nuovo Corso
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 text-xs">
              <div className="sm:col-span-6">
                <label className="font-medium text-slate-700 dark:text-slate-200 block mb-1">
                  Nome del corso
                </label>
                <input
                  type="text"
                  required
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="Es. Analisi Matematica 2"
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                />
              </div>
              <div className="sm:col-span-3">
                <label className="font-medium text-slate-700 dark:text-slate-200 block mb-1">
                  Lingua
                </label>
                <select
                  value={newLang}
                  onChange={(e) => setNewLang(e.target.value)}
                  className="w-full px-2.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                >
                  <option value="it">Italiano</option>
                  <option value="en">Inglese</option>
                </select>
              </div>
              <div className="sm:col-span-3">
                <label className="font-medium text-slate-700 dark:text-slate-200 block mb-1">
                  Data esame (opz.)
                </label>
                <input
                  type="date"
                  value={newExamDate}
                  onChange={(e) => setNewExamDate(e.target.value)}
                  className="w-full px-2.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                />
              </div>
            </div>

            {newTitle.trim() && (
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                {editingSlug ? (
                  <div className="flex items-center gap-2">
                    <span>Cartella:</span>
                    <input
                      type="text"
                      value={customSlug}
                      onChange={(e) => setCustomSlug(e.target.value.toLowerCase())}
                      placeholder="nome_cartella"
                      className="px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono text-xs"
                    />
                  </div>
                ) : (
                  <span>
                    Cartella locale: <code className="font-mono">courses/{effectiveNewSlug}</code>{" "}
                    <button
                      type="button"
                      onClick={() => {
                        setCustomSlug(effectiveNewSlug);
                        setEditingSlug(true);
                      }}
                      className="text-indigo-600 dark:text-indigo-400 hover:underline ml-1 cursor-pointer"
                    >
                      Modifica
                    </button>
                  </span>
                )}
              </div>
            )}

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={!slugValid || creating}
                className="px-4 py-2 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-40 cursor-pointer"
              >
                {creating ? "Creazione..." : "Crea corso"}
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Essential Exam Settings */}
      {loadingRules ? (
        <div className="p-8 text-center text-xs text-slate-400">
          Caricamento impostazioni esame...
        </div>
      ) : (
        rules && (
          <form
            onSubmit={handleSaveRules}
            className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-xs space-y-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-4">
              <div>
                <h2 className="text-base font-bold text-slate-900 dark:text-white">
                  Impostazioni Esame · {rules.course_title}
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Adatta le scadenze dei ripassi alla data del tuo prossimo appello
                </p>
              </div>
              <button
                type="button"
                onClick={handleCopyIngest}
                className="px-3 py-1.5 rounded-xl text-xs font-medium border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-slate-700 dark:text-slate-200 transition cursor-pointer"
              >
                {copiedIngest
                  ? "Copiato! Incollalo su Antigravity"
                  : "Aggiungi nuovi PDF / Appunti ↗"}
              </button>
            </div>

            {/* 1. Exam Dates */}
            <div className="space-y-2.5">
              <label className="text-xs font-semibold text-slate-700 dark:text-slate-200 block">
                Date degli appelli
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="date"
                  value={newDate}
                  onChange={(e) => setNewDate(e.target.value)}
                  className="px-3 py-1.5 rounded-xl text-xs border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800"
                />
                <button
                  type="button"
                  onClick={handleAddDate}
                  disabled={!newDate}
                  className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-40 cursor-pointer"
                >
                  + Aggiungi data
                </button>
              </div>

              {rules.exam_dates.length === 0 ? (
                <p className="text-xs text-amber-600 dark:text-amber-400">
                  Nessun appello inserito: aggiungine uno per calibrare i ripassi prima dell&apos;esame.
                </p>
              ) : (
                <div className="flex flex-wrap gap-2 pt-1">
                  {rules.exam_dates.map((d) => (
                    <span
                      key={d}
                      className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border border-indigo-500/25"
                    >
                      {d}
                      <button
                        type="button"
                        onClick={() => handleRemoveDate(d)}
                        className="hover:text-rose-500 cursor-pointer"
                        aria-label={`Rimuovi ${d}`}
                      >
                        ✕
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>

            {/* 2. Course Title & Language */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
              <div className="sm:col-span-2">
                <label className="font-semibold text-slate-700 dark:text-slate-200 block mb-1">
                  Titolo del corso
                </label>
                <input
                  type="text"
                  required
                  value={rules.course_title}
                  onChange={(e) => setRules({ ...rules, course_title: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800"
                />
              </div>

              <div>
                <label className="font-semibold text-slate-700 dark:text-slate-200 block mb-1">
                  Lingua dell&apos;esame
                </label>
                <select
                  value={
                    rules.exam_language === "it" || rules.exam_language === "en"
                      ? rules.exam_language
                      : "custom"
                  }
                  onChange={(e) => {
                    if (e.target.value !== "custom") {
                      setRules({ ...rules, exam_language: e.target.value });
                    }
                  }}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800"
                >
                  <option value="it">Italiano</option>
                  <option value="en">Inglese</option>
                  {rules.exam_language !== "it" && rules.exam_language !== "en" && (
                    <option value="custom">{rules.exam_language}</option>
                  )}
                </select>
              </div>
            </div>

            {/* 3. Friendly Exam Style Cards */}
            <div className="space-y-2 text-xs">
              <label className="font-semibold text-slate-700 dark:text-slate-200 block">
                Stile dell&apos;esame
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {EXAM_STYLE_PRESETS.map((preset) => {
                  const active = rules.rigor_level === preset.value;
                  return (
                    <button
                      key={preset.value}
                      type="button"
                      onClick={() => setRules({ ...rules, rigor_level: preset.value })}
                      className={`p-3 rounded-xl border text-left transition cursor-pointer space-y-1 ${
                        active
                          ? "border-indigo-600 bg-indigo-500/[0.08] ring-1 ring-indigo-600"
                          : "border-slate-200 dark:border-slate-800 hover:border-indigo-400"
                      }`}
                    >
                      <div className="font-bold text-slate-900 dark:text-white">{preset.title}</div>
                      <div className="text-slate-500 dark:text-slate-400 leading-snug">
                        {preset.desc}
                      </div>
                    </button>
                  );
                })}
              </div>
              {!isPresetKnown && (
                <p className="text-slate-500 pt-0.5">
                  Stile personalizzato attivo: <code className="font-mono">{rules.rigor_level}</code>
                </p>
              )}
            </div>

            {/* Progressive Disclosure: Advanced Tutor AI Rules */}
            <details className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/30 p-4 text-xs">
              <summary className="font-semibold text-slate-700 dark:text-slate-200 cursor-pointer select-none">
                Opzioni avanzate e regole per il Tutor AI
              </summary>

              <div className="mt-4 space-y-4">
                <div>
                  <label className="font-semibold text-slate-700 dark:text-slate-200 block mb-1">
                    Obiettivo di ricordo all&apos;esame:{" "}
                    <span className="text-indigo-600 dark:text-indigo-400">
                      {Math.round(rules.desired_retention * 100)}%
                    </span>
                  </label>
                  <input
                    type="range"
                    min={0.75}
                    max={0.97}
                    step={0.01}
                    value={rules.desired_retention}
                    onChange={(e) =>
                      setRules({ ...rules, desired_retention: Number(e.target.value) })
                    }
                    className="w-full max-w-xs accent-indigo-600"
                  />
                </div>

                <div className="space-y-1.5">
                  <span className="font-semibold text-slate-700 dark:text-slate-200 block">
                    Modalità richieste all&apos;esame
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {ALL_MODALITIES.map((mod) => {
                      const active = rules.modalities_required.includes(mod);
                      return (
                        <button
                          key={mod}
                          type="button"
                          onClick={() => handleToggleModality(mod)}
                          className={`px-2.5 py-1 rounded-lg border font-medium cursor-pointer ${
                            active
                              ? "bg-indigo-600 text-white border-indigo-600"
                              : "bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                          }`}
                        >
                          {MODALITY_LABELS[mod]}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="font-semibold text-slate-700 dark:text-slate-200 block mb-1">
                      Strumenti ammessi (uno per riga)
                    </label>
                    <textarea
                      rows={3}
                      value={aidsText}
                      onChange={(e) => setAidsText(e.target.value)}
                      placeholder="Es. Calcolatrice non programmabile"
                      className="w-full p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                    />
                  </div>
                  <div>
                    <label className="font-semibold text-slate-700 dark:text-slate-200 block mb-1">
                      Errori o scorciatoie da evitare
                    </label>
                    <textarea
                      rows={3}
                      value={shortcutsText}
                      onChange={(e) => setShortcutsText(e.target.value)}
                      placeholder="Es. Usare teoremi senza verificarne le ipotesi"
                      className="w-full p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                    />
                  </div>
                </div>

                <div>
                  <label className="font-semibold text-slate-700 dark:text-slate-200 block mb-1">
                    Note sul formato d&apos;esame e indicazioni del docente
                  </label>
                  <textarea
                    rows={6}
                    value={rules.body}
                    onChange={(e) => setRules({ ...rules, body: e.target.value })}
                    className="w-full p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 leading-relaxed"
                  />
                </div>
              </div>
            </details>

            <div className="flex justify-end pt-2">
              <button
                type="submit"
                disabled={savingRules}
                className="px-5 py-2.5 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50 shadow-xs transition cursor-pointer"
              >
                {savingRules ? "Salvataggio..." : "Salva impostazioni"}
              </button>
            </div>
          </form>
        )
      )}
    </div>
  );
}
