/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// Words and small decisions of the Git tab. Which run and which results belong to a commit is
// decided on the server (backend/src/core/staging/results.py).
import type {
  Commit,
  CommitStatus,
  GitData,
  RunState,
  StageName,
  StageResult,
  StatusData,
  ValidationState,
} from './types';

export type Tone = 'good' | 'bad' | 'busy' | 'idle';
export type Label = [string, Tone];

export const STAGE_LABEL: Record<StageName, string> = { beta: 'Beta', prod: 'Prod' };

export const RUN_LABEL: Record<RunState, Label> = {
  failed: ['Failed', 'bad'],
  cancelled: ['Cancelled', 'bad'],
  running: ['Running', 'busy'],
  pending: ['Pending', 'idle'],
  skipped: ['Skipped', 'idle'],
  succeeded: ['Done', 'good'],
};

export const VALIDATION_LABEL: Record<ValidationState, Label> = {
  failed: ['Failed', 'bad'],
  blocked: ['Blocked', 'bad'],
  running: ['Running', 'busy'],
  waiting: ['Waiting', 'idle'],
  passed: ['Passed', 'good'],
};

const COMMIT_LABEL: Record<CommitStatus, (stage: string) => Label> = {
  not_compiled: (stage) => [`Not picked up by ${stage} yet`, 'idle'],
  waiting: (stage) => [`Waiting for a run in ${stage}`, 'idle'],
  running: (stage) => [`Running in ${stage}`, 'busy'],
  counting: () => ['Counting…', 'idle'],
  in_progress: (stage) => [`Validating in ${stage}`, 'busy'],
  failed: (stage) => [`Failed in ${stage}`, 'bad'],
  validated: (stage) => [`Validated in ${stage}`, 'good'],
  no_validations: (stage) => [`Done in ${stage}, no validations`, 'idle'],
  unknown: () => ['Unknown', 'idle'],
};

export interface Row {
  commit: Commit;
  beta: StageResult | null;
  prod: StageResult | null;
  /** "none": the commit is not on prod although prod has newer commits of its own. */
  deployed: 'yes' | 'no' | 'none';
}

/** Prod decides once the commit is there and prod has something to say about it. */
export function commitLabel({ beta, prod }: Row): Label | null {
  const started = prod && (prod.run || prod.validations?.total);
  if (prod && (started || !beta)) return COMMIT_LABEL[prod.status]('prod');
  return beta && COMMIT_LABEL[beta.status]('beta');
}

export const number = (value: number) => value.toLocaleString('en-US');

/** "940 passed · 60 blocked", problems last so the good number keeps its place. */
export function countText(counts: Partial<Record<ValidationState, number>>): string {
  const order: ValidationState[] = ['passed', 'running', 'waiting', 'blocked', 'failed'];
  return order
    .filter((state) => counts[state])
    .map((state) => `${number(counts[state] ?? 0)} ${state}`)
    .join(' · ');
}

export function countTone(counts: Partial<Record<ValidationState, number>>): Tone {
  if (counts.failed || counts.blocked) return 'bad';
  if (counts.running) return 'busy';
  return counts.waiting || !counts.passed ? 'idle' : 'good';
}

/** Beta commits first, then the prod commits that no beta commit matches. */
export function buildRows(
  git: GitData,
  status: StatusData | null,
): { beta: Row[]; prodOnly: Row[] } {
  const time = (value: string) => Date.parse(value);
  const of = (commit: Commit) => status?.commits[commit.sha] ?? { beta: null, prod: null };
  const newestProdOnly = Math.max(...git.prod_only.map((commit) => time(commit.date)));
  const beta = git.beta.map((commit): Row => {
    const onProd = commit.branches.includes('prod');
    return {
      commit,
      ...of(commit),
      deployed: onProd ? 'yes' : newestProdOnly > time(commit.date) ? 'none' : 'no',
    };
  });
  const ranAt = ({ commit, prod }: Row) => time(prod?.run?.start ?? commit.date);
  const prodOnly = git.prod_only
    .map((commit): Row => ({ commit, ...of(commit), deployed: 'yes' }))
    // Nothing ties these to a beta commit, so they are ordered by when they ran.
    .sort((a, b) => ranAt(b) - ranAt(a));
  return { beta, prodOnly };
}

const BUSY_TASK = ['running', 'queued_for_connection', 'queued_in_redis'];

/** Whether something changes by itself soon, so the page should look again. */
export function isBusy(status: StatusData | null): boolean {
  if (!status) return false;
  return (
    Object.values(status.stages).some(
      (stage) =>
        BUSY_TASK.includes(stage.monitor?.state ?? '') ||
        stage.runs.some((run) => run.state === 'running' || run.state === 'pending'),
    ) ||
    (status.scheduler_running &&
      Object.values(status.commits).some((commit) =>
        [commit.beta, commit.prod].some(
          (result) =>
            result?.run && (result.status === 'in_progress' || result.status === 'running'),
        ),
      ))
  );
}

export const shortSha = (sha: string) => sha.slice(0, 7);
