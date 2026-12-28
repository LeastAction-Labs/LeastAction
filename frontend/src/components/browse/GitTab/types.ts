/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
export type StageName = 'beta' | 'prod';
export const STAGES: StageName[] = ['beta', 'prod'];
export type ViewName = 'commits' | 'jobs' | 'validations';

export interface Commit {
  sha: string;
  parents: string[];
  author: string;
  date: string;
  subject: string;
  branches: StageName[];
}

/** Result of LeastActionGitStatus. */
export interface GitData {
  branches: Partial<Record<StageName, string>>;
  beta: Commit[];
  prod_only: Commit[];
  /** A larger limit returns more commits. */
  more: boolean;
  error: string | null;
}

export type RunState = 'pending' | 'running' | 'succeeded' | 'failed' | 'skipped' | 'cancelled';

export interface PipelineRun {
  id: string;
  /** null when it is not known which commit it ran. */
  commit: string | null;
  state: RunState;
  scheduled: boolean;
  start: string | null;
  end: string | null;
  url: string | null;
}

export interface Counts<State extends string> {
  total: number;
  counts: Partial<Record<State, number>>;
}

export type ValidationState = 'failed' | 'blocked' | 'running' | 'waiting' | 'passed';

export interface JobsFilter {
  stage: StageName;
  /** Empty for the latest run. */
  runId: string;
  states: RunState[];
  text: string;
}

export interface ValidationsFilter {
  stage: StageName;
  /** Empty for the latest commit that ran. */
  commit: string;
  states: ValidationState[];
  text: string;
}

export type CommitStatus =
  | 'not_compiled'
  | 'waiting'
  | 'running'
  | 'counting'
  | 'in_progress'
  | 'failed'
  | 'validated'
  | 'no_validations'
  | 'unknown';

/** What one stage says about one commit. */
export interface StageResult {
  status: CommitStatus;
  run: PipelineRun | null;
  /** The newer commit whose run included this one. */
  included_in: string | null;
  /** null while it is not known. */
  jobs: Counts<RunState> | null;
  validations: Counts<ValidationState> | null;
  complete: boolean;
}

/** A sync API request, as the server prepared it from the stage's settings. */
export interface SyncRequest {
  item_laui: string;
  connection_laui: string | null;
  action_variables: Record<string, unknown>;
}

export interface StageDetails {
  started: boolean;
  settings: {
    config_laui: string;
    branch: string;
    repo_url: string;
    folder_path: string;
  } | null;
  monitor: {
    task_laui: string;
    state: string | null;
    head: string | null;
    last_checked_at: string | null;
    last_error: string | null;
    file_errors: { path: string; error: string }[];
    file_error_count: number;
  } | null;
  /** The stage names an action that reports its runs. */
  has_runs: boolean;
  /** Newest first. */
  runs: PipelineRun[];
  run_error: string | null;
  schedule: { cron: string; time_zone: string; next_run: string | null } | null;
  details_request: SyncRequest | null;
  /** How many validations wait for each job. */
  validations_by_job: Record<string, number>;
  validation_count: number;
}

/** Result of LeastActionGitValidationStatus. */
export interface StatusData {
  scheduler_running: boolean;
  stages: Record<StageName, StageDetails>;
  commits: Record<string, Record<StageName, StageResult | null>>;
  /** false while the jobs of a run are read for the first time. */
  complete: boolean;
}

export interface Job {
  name: string;
  state: RunState;
  start: string | null;
  end: string | null;
  error: string | null;
  url: string | null;
}

/** One page of the jobs of a run, from LeastAction's copy. */
export interface JobsPage {
  complete: boolean;
  read_at: string | null;
  error: string | null;
  counts: Partial<Record<RunState, number>>;
  total: number;
  items: Job[];
  next_page_token: string | null;
}

export interface Check {
  name: string;
  status: 'passed' | 'warning' | 'failed' | 'skipped';
  value: string | null;
  expected: string | null;
}

export interface ValidationRun {
  session_id: string;
  state: string;
  start: string | null;
  duration: number | null;
  logical_date: string | null;
  message: string | null;
  error: string | null;
  report_laui: string | null;
}

/** A past run in the side panel. */
export interface FullRun extends ValidationRun {
  checks: Check[];
  links: { label: string; url: string }[];
  raw: string | null;
}

export interface ValidationRow {
  task_laui: string;
  name: string;
  /** The job it waits for. */
  step: string | null;
  path: string | null;
  sync_error: string | null;
  pending: boolean;
  /** Set when it only exists in some stages. */
  stages: StageName[] | null;
  state: string;
  frequency: string;
  rerun_date: string | null;
  result: ValidationState;
  reason: string | null;
  /** The run that counts for the commit. */
  run: ValidationRun | null;
}

export type Rerun = Pick<ValidationRow, 'task_laui' | 'rerun_date'>;

/** Result of LeastActionGitValidationDetails. */
export interface ValidationsPage {
  complete: boolean;
  run: PipelineRun | null;
  included_in: string | null;
  counts: Partial<Record<ValidationState, number>>;
  total: number;
  /** At most 100. */
  failed: Rerun[];
  items: ValidationRow[];
  next_page_token: string | null;
}
