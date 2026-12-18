import type {
  ConceptItem,
  ConfidenceLevel,
  CourseInfo,
  DashboardPayload,
  ExamRules,
  HintRung,
  MasteryTier,
  MissClass,
  Modality,
  OverridePayload,
  SelfAssessPayload,
  SimpleGrade,
} from "./types";

export const ALL_MODALITIES: Modality[] = [
  "recall",
  "explanation",
  "derivation",
  "problem_solving",
  "application",
  "transfer",
];

export const MODALITY_LABELS: Record<Modality, string> = {
  recall: "Richiamo",
  explanation: "Spiegazione",
  derivation: "Derivazione",
  problem_solving: "Esercizio",
  application: "Applicazione",
  transfer: "Transfer",
};

export const TIER_META: Record<
  MasteryTier,
  { label: string; badge: string; stroke: string; dot: string }
> = {
  mastered: {
    label: "Padroneggiato",
    badge: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
    stroke: "#10b981",
    dot: "bg-emerald-500",
  },
  proficient: {
    label: "Competente",
    badge: "bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30",
    stroke: "#0ea5e9",
    dot: "bg-sky-500",
  },
  developing: {
    label: "In sviluppo",
    badge: "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border-indigo-500/30",
    stroke: "#6366f1",
    dot: "bg-indigo-500",
  },
  emerging: {
    label: "Emergente",
    badge: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
    stroke: "#f59e0b",
    dot: "bg-amber-500",
  },
  unseen: {
    label: "Da scoprire",
    badge: "bg-slate-500/10 text-slate-600 dark:text-slate-400 border-slate-400/30",
    stroke: "#94a3b8",
    dot: "bg-slate-400",
  },
};

export const DUE_META: Record<string, { label: string; badge: string }> = {
  overdue: {
    label: "Da ripassare",
    badge: "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30",
  },
  due: {
    label: "Oggi",
    badge: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
  },
  upcoming: {
    label: "In programma",
    badge: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  },
  new: {
    label: "Nuovo",
    badge: "bg-slate-500/10 text-slate-600 dark:text-slate-400 border-slate-400/25",
  },
  unseen: {
    label: "Nuovo",
    badge: "bg-slate-500/10 text-slate-600 dark:text-slate-400 border-slate-400/25",
  },
};

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const headers: HeadersInit = {
    ...(init?.body !== undefined ? { "Content-Type": "application/json" } : {}),
    ...(init?.headers ?? {}),
  };
  const res = await fetch(url, {
    ...init,
    headers,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : Array.isArray(body?.detail)
          ? body.detail.map((d: { msg?: string }) => d.msg || JSON.stringify(d)).join("; ")
          : `Errore HTTP ${res.status}`;
    throw new Error(detail);
  }
  return body as T;
}

export async function fetchCourses(): Promise<CourseInfo[]> {
  const res = await requestJson<{ ok: boolean; courses: CourseInfo[] }>("/api/courses");
  return res.courses;
}

export async function createCourse(payload: {
  slug: string;
  course_title?: string;
  exam_language?: string;
  exam_dates?: string[];
  desired_retention?: number;
}): Promise<{ ok: boolean; course_slug: string; exam_rules: ExamRules }> {
  return requestJson("/api/courses", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchDashboard(slug: string): Promise<DashboardPayload> {
  return requestJson(`/api/courses/${encodeURIComponent(slug)}/dashboard`);
}

export async function fetchExamRules(slug: string): Promise<ExamRules> {
  const res = await requestJson<{ ok: boolean; exam_rules: ExamRules }>(
    `/api/courses/${encodeURIComponent(slug)}/exam-rules`,
  );
  return res.exam_rules;
}

export async function updateExamRules(
  slug: string,
  rules: Omit<ExamRules, "schema_version" | "course_slug">,
): Promise<{ ok: boolean; exam_rules: ExamRules; dashboard: DashboardPayload }> {
  return requestJson(`/api/courses/${encodeURIComponent(slug)}/exam-rules`, {
    method: "PUT",
    body: JSON.stringify(rules),
  });
}

export async function submitSelfAssess(
  slug: string,
  payload: SelfAssessPayload,
): Promise<{
  ok: boolean;
  event_id: string;
  receipt: string;
  dashboard: DashboardPayload;
}> {
  return requestJson(`/api/courses/${encodeURIComponent(slug)}/self-assess`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function submitOverride(
  slug: string,
  payload: OverridePayload,
): Promise<{
  ok: boolean;
  event_id: string;
  receipt: string;
  dashboard: DashboardPayload;
}> {
  return requestJson(`/api/courses/${encodeURIComponent(slug)}/override`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/** Exact mirror of student.py cross-field validation invariants. */
export function isQualityAllowed(
  quality: number,
  hintRung: HintRung,
  missClass?: MissClass,
): boolean {
  if (!Number.isInteger(quality) || quality < 0 || quality > 4) return false;
  if (hintRung === "R5" && quality >= 2) return false;
  if ((hintRung === "R2" || hintRung === "R3" || hintRung === "R4") && quality === 4) {
    return false;
  }
  if (missClass === "structural" && quality >= 3) return false;
  if (quality === 4 && missClass && missClass !== "none") return false;
  return true;
}

/** Exact mirror of schedule.py map_assessment_to_rating. */
export function previewFsrsRating(
  quality: number,
  hintRung: HintRung,
  confidence: ConfidenceLevel,
  missClass?: MissClass,
): 1 | 2 | 3 | 4 {
  const effectiveMiss: MissClass = missClass ?? (quality >= 3 ? "none" : "cue");
  if (quality <= 1 || hintRung === "R4" || hintRung === "R5" || effectiveMiss === "structural") {
    return 1;
  }
  if (quality === 2 || hintRung === "R2" || hintRung === "R3") {
    return 2;
  }
  if (quality === 3 && (confidence === "idk" || confidence === "low")) {
    return 2;
  }
  if (
    quality === 4 &&
    hintRung === "R0" &&
    (confidence === "medium" || confidence === "high" || confidence === null)
  ) {
    return 4;
  }
  return 3;
}

/** Deterministic, invariant-safe mapping from 4 human rating buttons to student.py schema. */
export function mapSimpleGradeToAssessment(
  grade: SimpleGrade,
  hintsUsed: 0 | 1 | 2 = 0,
): {
  quality: number;
  hint_rung: HintRung;
  confidence: Exclude<ConfidenceLevel, null>;
  miss_class: MissClass;
} {
  const hint_rung: HintRung = hintsUsed === 0 ? "R0" : hintsUsed === 1 ? "R1" : "R2";
  if (grade === 1) {
    return { quality: 1, hint_rung, confidence: "low", miss_class: "structural" };
  }
  if (grade === 2) {
    return { quality: 2, hint_rung, confidence: "low", miss_class: "cue" };
  }
  if (grade === 4 && hintsUsed === 0) {
    return { quality: 4, hint_rung: "R0", confidence: "high", miss_class: "none" };
  }
  return {
    quality: 3,
    hint_rung: grade === 4 ? "R1" : hint_rung,
    confidence: "medium",
    miss_class: "none",
  };
}

export function formatHumanInterval(days: number | undefined): string {
  const d = Math.max(1, Math.round(Number(days || 1)));
  if (d <= 1) return "Domani";
  if (d < 14) return `Tra ${d} giorni`;
  if (d < 60) {
    const w = Math.round(d / 7);
    return w === 1 ? "Tra 1 sett." : `Tra ${w} sett.`;
  }
  const m = Math.round(d / 30);
  return m === 1 ? "Tra 1 mese" : `Tra ${m} mesi`;
}

export function formatRelativeDue(concept: ConceptItem, asOfIso?: string): string {
  if (concept.due_status === "overdue") return "Da ripassare subito";
  if (concept.due_status === "due") return "Da ripassare oggi";
  if (!concept.due_date || concept.due_status === "new" || concept.due_status === "unseen") {
    return "Mai studiato";
  }
  const base = new Date(`${(asOfIso || new Date().toISOString()).slice(0, 10)}T00:00:00Z`).getTime();
  const target = new Date(`${concept.due_date.slice(0, 10)}T00:00:00Z`).getTime();
  const diff = Math.round((target - base) / 86_400_000);
  if (diff <= 0) return "Da ripassare oggi";
  return `Prossimo ripasso: ${formatHumanInterval(diff).toLowerCase()}`;
}

export function humanizeTag(tag: string): string {
  const cleaned = tag.replace(/[_-]+/g, " ").trim();
  if (!cleaned) return tag;
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

export function slugifyCourseTitle(title: string): string {
  return title
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 48);
}

/** Exact mirror of schedule.py power forgetting curve R(t, S). */
export function computeRetrievability(
  elapsedDays: number,
  stability: number,
  w20 = 0.1542,
): number {
  if (stability <= 0) return 0;
  const t = Math.max(0, elapsedDays);
  const factor = Math.pow(0.9, -1 / w20) - 1;
  return Math.pow(1 + factor * (t / stability), -w20);
}

export function buildAntigravityPrompt(
  courseSlug: string,
  concept: ConceptItem | null,
  variant: "study" | "photo" | "queue" | "ingest" = "study",
  modalityOverride?: Modality,
): string {
  if (variant === "ingest") {
    return `Usa la skill ingest-course sul corso "${courseSlug}" per scansionare e indicizzare i nuovi materiali in courses/${courseSlug}/sources/.`;
  }
  if (variant === "queue" || !concept) {
    return `Avvia review-queue sul corso "${courseSlug}": mostrami i concetti prioritari in scadenza e guidami un passo alla volta.`;
  }
  const mod = modalityOverride ?? concept.recommended_modality;
  const misc = concept.misconceptions.active.map((m) => m.tag);
  const miscNote =
    misc.length > 0 ? ` Verifica in particolare le trappole attive: ${misc.join(", ")}.` : "";
  if (variant === "photo") {
    return `Corso "${courseSlug}" — correggi la foto del mio svolgimento su "${concept.title}" (${concept.concept_id}) in modalità ${mod}, pre-committando la rubrica secondo EXAMRULES.md.${miscNote}`;
  }
  return `Corso "${courseSlug}" — studiamo "${concept.title}" (${concept.concept_id}) in modalità ${mod} con la skill study-session.${miscNote}`;
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below
    }
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
    return true;
  } catch {
    return false;
  }
}
