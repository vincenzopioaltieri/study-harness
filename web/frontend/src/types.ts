export type ViewId = "today" | "study" | "path";

export type PathTabId = "map" | "exam";

export type SimpleGrade = 1 | 2 | 3 | 4;

export type MasteryTier = "mastered" | "proficient" | "developing" | "emerging" | "unseen";

export type DueStatus = "overdue" | "due" | "upcoming" | "new" | "unseen";

export type Modality =
  | "recall"
  | "explanation"
  | "derivation"
  | "problem_solving"
  | "application"
  | "transfer";

export type HintRung = "R0" | "R1" | "R2" | "R3" | "R4" | "R5";

export type ConfidenceLevel = "idk" | "low" | "medium" | "high" | null;

export type MissClass =
  | "none"
  | "cue"
  | "discrimination"
  | "execution"
  | "careless"
  | "structural";

export interface CourseSummaryStats {
  total_concepts?: number;
  mastered?: number;
  proficient?: number;
  developing?: number;
  emerging?: number;
  unseen?: number;
  course_exam_readiness?: number;
  next_exam?: { date: string; days_remaining: number } | null;
  top_bottlenecks?: string[];
}

export interface CourseInfo {
  slug: string;
  title: string;
  exam_language: string;
  modalities_required: Modality[];
  rigor_level: string;
  exam_dates: string[];
  as_of: string;
  rebuilt_at: string | null;
  event_count: number;
  due_now: number;
  next_exam: string | null;
  days_to_exam: number | null;
  summary: CourseSummaryStats;
}

export interface FsrsConfig {
  w20: number;
  desired_retention: number;
  exam_retrievability_floor: number;
  final_buffer_days: number;
}

export interface ActivitySummary {
  days_14: { date: string; count: number }[];
  streak_days: number;
  studied_today: boolean;
}

export interface PropositionItem {
  prop_id: string;
  kind: string;
  statement: string;
  source_authority: string;
}

export interface ChainItem {
  chain_id: string;
  kind: string;
  premises: string[];
  conclusion: string;
  justification: string;
}

export interface ProblemItem {
  problem_id: string;
  modality: Modality;
  exam_date_ref: string | null;
  prompt_summary: string;
  solution_outline: string;
  source_authority: string;
}

export interface MisconceptionEntry {
  tag: string;
  occurrences: number;
  clean_streak: number;
  last_seen?: string;
}

export interface ConceptFsrsState {
  state: string;
  stability: number;
  difficulty: number;
  reps: number;
  lapses?: number;
  last_review?: string | null;
  last_logical_day?: string | null;
  due_date?: string | null;
  uncapped_due_date?: string | null;
  interval_capped_reason?: string | null;
}

export interface ConceptChronology {
  order: number;
  created_at: string;
  studied_date: string;
  module_key: string;
  module_title: string;
  module_order: number;
  locator_label: string;
  section: string;
}

export interface ConceptItem {
  concept_id: string;
  title: string;
  summary: string;
  aliases: string[];
  prerequisites: string[];
  supported_modalities: Modality[];
  exam_relevance: number;
  difficulty_prior: number;
  source_authority: string;
  review_status: string;
  priority: number;
  due_status: DueStatus;
  due_date: string | null;
  uncapped_due_date: string | null;
  interval_capped_reason: string | null;
  recommended_modality: Modality;
  next_intervals_days?: Record<"1" | "2" | "3" | "4", number>;
  chronology?: ConceptChronology;
  projected_exam_retrievability: number | null;
  factors: Record<string, { u: number; w: number; contribution: number }>;
  mastery: {
    tier: MasteryTier;
    mastery_score: number;
    by_modality: Record<string, { count: number; score: number; last_assessed_at: string }>;
  };
  calibration: { label: string };
  consistency: { status: string; score?: number | null; oscillating?: boolean };
  misconceptions: {
    active: MisconceptionEntry[];
    resolved: MisconceptionEntry[];
  };
  exam_readiness: {
    score: number;
    required_modality_coverage?: number;
    prereq_readiness?: number;
    projected_exam_retrievability?: number;
  };
  answer_quality_stats: { total_graded: number };
  fsrs: ConceptFsrsState;
  propositions: PropositionItem[];
  chains: ChainItem[];
  problems: ProblemItem[];
}

export interface RecentAssessment {
  event_id: string;
  timestamp: string;
  concept_id: string;
  concept_title: string;
  mode: string;
  modality: Modality;
  quality: number;
  hint_rung: HintRung;
  confidence: ConfidenceLevel;
  miss_class: MissClass;
  misconception_tags: string[];
  fsrs_eligible: boolean;
  evidence_summary: string;
}

export interface DashboardPayload {
  schema_version: number;
  course: CourseInfo;
  fsrs_config: FsrsConfig;
  activity: ActivitySummary;
  calibration_summary: Record<string, number>;
  active_misconceptions: Array<MisconceptionEntry & { concept_id: string; title: string }>;
  concepts: ConceptItem[];
  recent_assessments: RecentAssessment[];
}

export interface ExamRules {
  schema_version: number;
  course_slug: string;
  course_title: string;
  exam_language: string;
  material_languages: string[];
  exam_dates: string[];
  modalities_required: Modality[];
  rigor_level: string;
  allowed_aids: string[];
  forbidden_shortcuts: string[];
  exam_relevance_overrides: Record<string, number>;
  desired_retention: number;
  priority_weights: Record<string, number>;
  body: string;
}

export interface SelfAssessPayload {
  concept_id: string;
  modality?: Modality;
  problem_id?: string | null;
  mode?: "review" | "practice";
  quality: number;
  hint_rung: HintRung;
  confidence: ConfidenceLevel;
  miss_class?: MissClass;
  misconception_tags?: string[];
  evidence_summary?: string;
}

export interface OverridePayload {
  target_event_id: string;
  reason: string;
  patched_fields: {
    quality?: number;
    hint_rung?: HintRung;
    miss_class?: MissClass;
    confidence?: ConfidenceLevel;
  };
}
