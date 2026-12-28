/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// Which pipeline run and which validation results belong to a commit. No React here, so the
// rules can be tested on their own (logic.test.ts).
import type {
  Commit,
  GitData,
  PipelineRun,
  RunStep,
  StageDetails,
  StageName,
  StageRuns,
  Validation,
  ValidationRun,
} from './types';

export type Tone = 'good' | 'bad' | 'busy' | 'idle';

export type RunStatus = 'not_compiled' | 'waiting' | 'running' | 'failed' | 'succeeded';
export type ValidationStatus =
  | 'not_synced'
  | 'waiting'
  | 'step_failed'
  | 'pending'
  | 'running'
  | 'passed'
  | 'failed';
export type CommitStatus =
  | 'not_compiled'
  | 'waiting'
  | 'in_progress'
  | 'failed'
  | 'validated'
  | 'no_validations'
  | 'unknown';

export const RUN_LABEL: Record<RunStatus, [string, Tone]> = {
  not_compiled: ['Not compiled yet', 'idle'],
  waiting: ['Waiting for run', 'idle'],
  running: ['Running', 'busy'],
  failed: ['Failed', 'bad'],
  succeeded: ['Succeeded', 'good'],
};

export const VALIDATION_LABEL: Record<ValidationStatus, [string, Tone]> = {
  not_synced: ['Not synced', 'idle'],
  waiting: ['Waiting for step', 'idle'],
  step_failed: ['Step failed', 'bad'],
  pending: ['Pending', 'idle'],
  running: ['Running', 'busy'],
  passed: ['Passed', 'good'],
  failed: ['Failed', 'bad'],
};

export const COMMIT_LABEL: Record<CommitStatus, [string, Tone]> = {
  not_compiled: ['Not compiled yet', 'idle'],
  waiting: ['Waiting for run', 'idle'],
  in_progress: ['In progress', 'busy'],
  failed: ['Failed', 'bad'],
  validated: ['Validated', 'good'],
  no_validations: ['No validations', 'idle'],
  unknown: ['Unknown', 'idle'],
};

export interface ValidationResult {
  validation: Validation;
  status: ValidationStatus;
  step: RunStep | null;
  /** The run that counts for this commit. */
  run: ValidationRun | null;
}

export interface StageResult {
  status: CommitStatus;
  runStatus: RunStatus | null;
  run: PipelineRun | null;
  /** The newer commit whose run included this one. */
  includedIn: string | null;
  validations: ValidationResult[];
  passed: number;
}

export interface Row {
  commit: Commit;
  beta: StageResult | null;
  prod: StageResult | null;
  /** "none": the commit is not on prod although prod has newer commits of its own. */
  deployed: 'yes' | 'no' | 'none';
}

const time = (value: string | null | undefined): number => (value ? Date.parse(value) : NaN);

/** The commit itself and everything before it. */
export function history(graph: Record<string, string[]>, sha: string): Set<string> {
  const found = new Set<string>([sha]);
  const open = [sha];
  while (open.length) {
    for (const parent of graph[open.pop() as string] ?? []) {
      if (!found.has(parent)) {
        found.add(parent);
        open.push(parent);
      }
    }
  }
  return found;
}

function memoHistory(graph: Record<string, string[]>) {
  const known = new Map<string, Set<string>>();
  return (sha: string): Set<string> => {
    let found = known.get(sha);
    if (!found) {
      found = history(graph, sha);
      known.set(sha, found);
    }
    return found;
  };
}

/** A service that knows no commits runs what was synced last when the run started. */
export function withCommits(runs: PipelineRun[], stage: StageDetails | null): PipelineRun[] {
  return runs.map((run) => {
    if (run.commit) return run;
    const syncs = (stage?.monitor?.syncs ?? []).filter((sync) => time(sync.at) <= time(run.start));
    return { ...run, commit: syncs[syncs.length - 1]?.commit ?? null };
  });
}

type HistoryOf = (sha: string) => Set<string>;

/** A run started by hand may cover only some steps, so it must be as large as a scheduled one. */
export function isFullRun(run: PipelineRun, runs: PipelineRun[]): boolean {
  if (run.scheduled) return true;
  const sizes = runs.filter((r) => r.scheduled).map((r) => r.steps.length);
  return sizes.length > 0 && run.steps.length >= Math.max(...sizes);
}

/**
 * The run that shows this commit: the latest one of the first commit that included it. That is
 * the commit itself when it was run, so its results stay visible after newer runs.
 */
export function findRun(runs: PipelineRun[], sha: string, historyOf: HistoryOf) {
  const covering = runs
    .filter((run) => run.commit && run.start && historyOf(run.commit).has(sha))
    .sort((a, b) => time(a.start) - time(b.start));
  const full = covering.filter((run) => isFullRun(run, runs));
  const candidates = full.length ? full : covering;
  const own = candidates.filter((run) => run.commit === sha);
  if (own.length) return own[own.length - 1];
  const first = candidates[0]?.commit;
  return candidates.filter((run) => run.commit === first).pop() ?? null;
}

export function runStatusOf(run: PipelineRun): RunStatus {
  if (run.state === 'succeeded') return 'succeeded';
  return run.state === 'pending' || run.state === 'running' ? 'running' : 'failed';
}

export const findStep = (run: PipelineRun, name: string): RunStep | null =>
  run.steps.find((step) => step.name === name) ?? null;

/** The first sync by the monitor that included this commit. */
function firstSync(stage: StageDetails | null, sha: string, historyOf: HistoryOf) {
  return stage?.monitor?.syncs.find((entry) => historyOf(entry.commit).has(sha)) ?? null;
}

/** Whether a file version synced at `changed` came with this commit, itself or by a merge. */
function cameWith(changed: string | null, sha: string, sync: string, historyOf: HistoryOf) {
  return !!changed && (changed === sync || historyOf(sha).has(changed));
}

function statusOfRun(run: ValidationRun): ValidationStatus | null {
  if (run.state === 'success') return 'passed';
  if (['error', 'fail', 'timeout', 'cancelled'].includes(run.state)) return 'failed';
  return run.state === 'running' ? 'running' : null;
}

function validate(
  validation: Validation,
  sha: string,
  stage: StageDetails,
  run: PipelineRun | null,
  next: PipelineRun | null,
  hasRuns: boolean,
  historyOf: HistoryOf,
): ValidationResult {
  const result = (
    status: ValidationStatus,
    step: RunStep | null = null,
    found: ValidationRun | null = null,
  ): ValidationResult => ({ validation, status, step, run: found });

  const sync = firstSync(stage, sha, historyOf);
  if (!sync) return result('not_synced');

  let from = time(sync.at);
  let until = Infinity;
  let step: RunStep | null = null;
  if (hasRuns) {
    if (!run) return result('waiting');
    if (validation.step) {
      step = findStep(run, validation.step);
      if (!step || ['pending', 'running'].includes(step.state)) return result('waiting', step);
      if (step.state !== 'succeeded') return result('step_failed', step);
      from = time(step.end);
    } else {
      if (runStatusOf(run) === 'running') return result('waiting');
      from = time(run.end);
    }
    if (next) {
      const nextStep = validation.step ? findStep(next, validation.step) : null;
      // Until the next run rebuilds the step, it still holds this run's data.
      until = time(nextStep?.start ?? next.start);
    }
    // A changed validation must have been synced before it ran.
    if (validation.commit && cameWith(validation.commit, sha, sync.commit, historyOf)) {
      const changed = time(firstSync(stage, validation.commit, historyOf)?.at);
      if (changed > from) from = changed;
    }
  }

  for (const candidate of validation.runs) {
    const start = time(candidate.start);
    const status = statusOfRun(candidate);
    if (status && start >= from && start < until) return result(status, step, candidate);
  }
  return result('pending', step);
}

/**
 * The date a rerun repeats. Once a validation has passed, its task already points at the next
 * date, and running that would wait for the next pipeline run.
 */
export function rerunDate(validation: Validation): string | undefined {
  const date = validation.state === 'success' && validation.runs[0]?.logical_date;
  if (!date) return undefined;
  // Logical dates are UTC, but are stored without a time zone.
  return new Date(/(Z|[+-]\d\d:\d\d)$/.test(date) ? date : `${date}Z`).toISOString();
}

export function stageResult(
  sha: string,
  git: GitData,
  stageRuns: StageRuns | null,
  stage: StageDetails | null,
  historyOf: HistoryOf = memoHistory(git.graph),
): StageResult {
  const hasRuns = !!(stageRuns?.configured ?? stage?.settings?.run_status);
  const runs = withCommits(stageRuns?.data?.runs ?? [], stage);
  const run = hasRuns ? findRun(runs, sha, historyOf) : null;
  const next =
    (run &&
      runs
        .filter((r) => r.scheduled && time(r.start) > time(run.start))
        .sort((a, b) => time(a.start) - time(b.start))[0]) ||
    null;

  const validations = (stage?.validations ?? [])
    .filter((validation) => !validation.removed)
    .map((v) => validate(v, sha, stage as StageDetails, run, next, hasRuns, historyOf));
  const passed = validations.filter((v) => v.status === 'passed').length;

  let runStatus: RunStatus | null = null;
  if (run) runStatus = runStatusOf(run);
  else if (hasRuns && stageRuns?.data) {
    const released = stageRuns.data.released_commit;
    runStatus = released && historyOf(released).has(sha) ? 'waiting' : 'not_compiled';
  }

  // A new validation that could not be created must not go unnoticed.
  const sync = firstSync(stage, sha, historyOf);
  const missing = (stage?.monitor?.file_errors ?? []).some(
    (error) => sync && cameWith(error.commit, sha, sync.commit, historyOf),
  );
  const failed = validations.some((v) => v.status === 'failed' || v.status === 'step_failed');
  let status: CommitStatus;
  if (hasRuns && !runStatus) status = 'unknown';
  else if (runStatus === 'not_compiled' || runStatus === 'waiting') status = runStatus;
  else if (runStatus === 'failed' || failed) status = 'failed';
  else if (missing) status = 'in_progress';
  else if (!validations.length) status = runStatus === 'running' ? 'in_progress' : 'no_validations';
  else if (
    passed === validations.length &&
    (!hasRuns || (run && runStatus === 'succeeded' && isFullRun(run, runs)))
  )
    status = 'validated';
  else status = 'in_progress';

  return {
    status,
    runStatus,
    run,
    includedIn: run && run.commit !== sha ? run.commit : null,
    validations,
    passed,
  };
}

/** Beta commits first, then the prod commits that no beta commit matches. */
export function buildRows(
  git: GitData,
  runs: Record<StageName, StageRuns> | null,
  stages: Record<StageName, StageDetails> | null,
): { beta: Row[]; prodOnly: Row[] } {
  const historyOf = memoHistory(git.graph);
  const result = (commit: Commit, name: StageName) =>
    stageResult(commit.sha, git, runs?.[name] ?? null, stages?.[name] ?? null, historyOf);

  const newestProdOnly = Math.max(...git.prod_only.map((commit) => time(commit.date)));
  const beta = git.beta.map((commit): Row => {
    const onProd = commit.branches.includes('prod');
    return {
      commit,
      beta: result(commit, 'beta'),
      prod: onProd ? result(commit, 'prod') : null,
      deployed: onProd ? 'yes' : newestProdOnly > time(commit.date) ? 'none' : 'no',
    };
  });
  const prodOnly = git.prod_only
    .map(
      (commit): Row => ({
        commit,
        beta: null,
        prod: result(commit, 'prod'),
        deployed: 'yes',
      }),
    )
    // Nothing ties these to a beta commit, so they are ordered by when they ran.
    .sort((a, b) => ranAt(b) - ranAt(a));
  return { beta, prodOnly };
}

const ranAt = (row: Row) => time(row.prod?.run?.start ?? row.commit.date);

export function isBusy(
  runs: Record<StageName, StageRuns> | null,
  stages: Record<StageName, StageDetails> | null,
): boolean {
  const busy = (state: string | null | undefined) =>
    !!state && ['running', 'queued_for_connection', 'queued_in_redis'].includes(state);
  return (
    Object.values(runs ?? {}).some((s) => s.data?.runs.some((r) => runStatusOf(r) === 'running')) ||
    Object.values(stages ?? {}).some(
      (s) => busy(s.monitor?.state) || s.validations.some((v) => busy(v.state)),
    )
  );
}

export const shortSha = (sha: string) => sha.slice(0, 7);
