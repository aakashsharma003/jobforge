// Shapes of the JobForge backend's answers (jobforge/server.py).

export type JobStatus =
  | "new" | "ranked" | "skipped" | "duplicate" | "queued" | "ready" | "needs_input" | "blocked" | "submitted"
  | "unconfirmed" | "failed" | "closed";

export type Mode = "dry_run" | "review" | "auto";

export interface Job {
  id: string;
  title: string;
  company: string;
  location: string;
  url: string;
  source: string;
  score: number | null;
  score_reason: string | null;
  status: JobStatus;
  found_at: string;
  posted_at: string | null;
  last_outcome: string | null;
  platform: string;
  /** The job board it was found on (Indeed, LinkedIn, Naukri), when a search found it. */
  found_on: string | null;
  /** The switched-off platform that rules it out, if any. */
  off: string | null;
}

export interface Application {
  id: number;
  job_id: string;
  at: string;
  mode: Mode;
  outcome: string;
  reason: string | null;
  summary: string | null;
  proof: string | null;
  steps: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  model: string | null;
  title?: string;
  company?: string;
  screenshot: string;
}

export interface JobDetail extends Job {
  description: string | null;
  applications: Application[];
}

export interface FilledAnswer {
  question: string;
  answer: string;
  source?: string;
  inferred?: boolean;
  result?: string;
}

export interface Review {
  job: Partial<Job>;
  summary: string;
  answers: FilledAnswer[];
  screenshot: string;
  asked_at: number;
}

export interface RunResult {
  job: Partial<Job>;
  status: string;
  reason: string;
  summary: string;
  steps: number;
  seconds: number;
  proof: string;
  missing: string[];
  answers: FilledAnswer[];
  screenshot?: string;
}

export interface RunState {
  mode: Mode | "";
  total: number;
  index: number;
  job: Partial<Job> | null;
  running: boolean;
  stopping: boolean;
  paused: boolean;
  your_turn: boolean;
  results: RunResult[];
  started?: number;
  job_started?: number;
}

export interface TaskState {
  kind: "search" | "rank" | "resume";
  label: string;
  running: boolean;
  started: number;
  finished: number | null;
  result: Record<string, unknown> | null;
  error: string | null;
}

export interface Overview {
  ready_now: number;
  skip_platforms: string[];
  profile: { name: string; title: string; years: number | null; email: string; targets: string[] } | null;
  counts: Partial<Record<JobStatus, number>>;
  outcomes: Record<string, number>;
  sent_today: number;
  sent_week: number;
  by_day: { day: string; sent: number; tried: number }[];
  daily_cap: number;
  min_score: number;
  pending_questions: number;
  ai: { provider: string; model: string; ok: boolean; error: string };
  mailbox: boolean;
  info_error: string;
  run: RunState;
  tasks: Record<string, TaskState>;
  review: Review | null;
}

export interface Question {
  key: string;
  question: string;
  job_id: string | null;
  asked_at: string;
  title: string | null;
  company: string | null;
}

export interface Answer {
  key: string;
  question: string;
  answer: string;
  source: string;
  updated_at: string;
}

export interface Account {
  host: string;
  email: string;
  status: string;
  updated_at: string;
}

export interface ProviderInfo {
  name: string;
  model: string;
  fast_model: string;
  needs_key: boolean;
  key_set: boolean;
  key_hint: string;
}

export interface Settings {
  settings: {
    provider: string;
    model: string;
    fast_model: string;
    base_url: string;
    daily_cap: number;
    min_score: number;
    skip_companies: string[];
    skip_platforms: string[];
    search_titles: string[];
    search_location: string;
    failure_log: boolean;
    headless: boolean;
    live_view: boolean;
    live_dwell_ms: number;
  };
  providers: ProviderInfo[];
  resume: string;
  home: string;
  mailbox: string;
  chrome: boolean;
  popular_platforms: string[];
  all_platforms: string[];
}

export interface ProfileData {
  profile: Record<string, unknown> | null;
  resume: string;
  my_info: string;
  info_error: string;
}

export interface LiveEvent {
  seq: number;
  kind: "log" | "activity" | "snapshot" | "job_start" | "job_done" | "run_done" | "run_state" | "review" | "task"
    | "data_changed";
  data: any; // eslint-disable-line @typescript-eslint/no-explicit-any
  at: number;
}

export interface PlatformInfo {
  name: string;
  level: "full" | "engine" | "login" | "parked";
  how: string;
  jobs: number;
  /** Jobs found on this board (searches), wherever their application lives. */
  found: number;
  applied: number;
  ready: number;
  needs_input: number;
  blocked: number;
  accounts: number;
  enabled: boolean;
}

export interface Connections {
  gmail: { connected: boolean; address: string };
  ai: { ok: boolean; provider: string; model: string; error: string };
  chrome: { found: boolean; open: boolean; profile: string; live_view: boolean };
  naukri: { logged_in: boolean | null; browser_open: boolean };
  platforms: PlatformInfo[];
}

export interface Job_ { title: string; company: string; location: string; start: string; end: string }
export interface School { school: string; degree: string; field: string; start: string; end: string; grade: string; also_known_as: string[] }

/** my_info: your details and answers, edited in the app. */
export interface MeData {
  personal: Record<string, string>;
  address: Record<string, string>;
  work_experience: Job_[];
  education: School[];
  skills: string[];
  answers: Record<string, string>;
  total_experience_years?: string;
}

export interface MeResponse { data: MeData; source: "file" | "resume"; path: string; upfront: string[] }

export interface Onboarding {
  done: boolean;
  home: string;
  steps: { ai: boolean; resume: boolean; details: boolean; answers: boolean; preferences: boolean; gmail: boolean; browser: boolean };
  missing_details: string[];
  pending: number;
  jobs_waiting: number;
}

/** One failed application, explained (beta failure log). */
export interface FailureEntry {
  at: string; job_id: string; title: string; company: string; url: string; platform: string; found_on: string;
  mode: string; status: string; reason: string; summary: string;
  kind: "missing_data" | "capability" | "site" | "setup" | "bug";
  gap: string; why: string; fix: string; missing: string[]; steps: number; seconds: number; model: string;
  proof: string; last_steps: string[];
}

export interface Failures {
  enabled: boolean;
  entries: FailureEntry[];
  summary: {
    total: number;
    kinds: Partial<Record<FailureEntry["kind"], number>>;
    gaps: { gap: string; kind: FailureEntry["kind"]; count: number; why: string; fix: string; platforms: [string, number][] }[];
    missing: [string, number][];
    platforms: [string, number][];
  };
  log_path: string;
  folder: string;
  history_failures: number;
}
