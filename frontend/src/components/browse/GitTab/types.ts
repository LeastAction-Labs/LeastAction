/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
export type StageName = 'beta' | 'prod';
export const STAGES: StageName[] = ['beta', 'prod'];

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
  /** Parents of every loaded commit. */
  graph: Record<string, string[]>;
  error: string | null;
}

export type RunState = 'pending' | 'running' | 'succeeded' | 'failed' | 'skipped' | 'cancelled';

/** A part of a run that a validation can wait for: a table, a dbt model, an Airflow task. */
export interface RunStep {
  name: string;
  state: RunState;
  start: string | null;
  end: string | null;
  error: string | null;
}

export interface PipelineRun {
  id: string;
  /** null when the service does not know which commit it ran. */
  commit: string | null;
  state: RunState;
  scheduled: boolean;
  start: string | null;
  end: string | null;
  url: string | null;
  steps: RunStep[];
}

/** The run_status format. The API checks it, whichever action a stage names. */
export interface RunStatusData {
  /** Newest first. */
  runs: PipelineRun[];
  schedule: { cron: string; time_zone: string; next_run: string | null } | null;
  released_commit: string | null;
  step_label: string;
}

export interface SyncRequest {
  item_laui: string;
  connection_laui: string | null;
  action_variables: Record<string, unknown>;
}

/** What the page knows about a stage's runs. */
export interface StageRuns {
  /** The stage names an action that reports its runs. */
  configured: boolean;
  data: RunStatusData | null;
  error: string | null;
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
  checks: Check[];
  report_laui: string | null;
  links: { label: string; url: string }[];
  raw: string | null;
}

export interface Validation {
  task_laui: string;
  name: string;
  /** The step it waits for. */
  step: string | null;
  path: string | null;
  /** The commit that brought in the synced version of the file. */
  commit: string | null;
  sync_error: string | null;
  pending: boolean;
  removed: boolean;
  state: string;
  frequency: string;
  next_run: string | null;
  /** Newest first. */
  runs: ValidationRun[];
}

export interface StageDetails {
  started: boolean;
  settings: {
    config_laui: string;
    branch: string;
    repo_url: string;
    folder_path: string;
    schedule: string | null;
    /** How to read the stage's runs, or why that is not possible. */
    run_status: { request: SyncRequest | null; error: string | null } | null;
  } | null;
  monitor: {
    task_laui: string | null;
    state: string | null;
    next_run: string | null;
    head: string | null;
    last_checked_at: string | null;
    last_error: string | null;
    /** Oldest first. */
    syncs: { commit: string; at: string }[];
    file_errors: { path: string; error: string; commit: string | null }[];
  } | null;
  validations: Validation[];
}

/** Result of LeastActionGitRunDetails. */
export interface RunDetails {
  scheduler_running: boolean;
  stages: Record<StageName, StageDetails>;
}
