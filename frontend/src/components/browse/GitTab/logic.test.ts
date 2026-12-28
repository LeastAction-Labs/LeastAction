/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// Run with: npm test
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { buildRows, findRun, history, rerunDate, stageResult } from './logic.ts';
import type {
  Commit,
  GitData,
  PipelineRun,
  RunStep,
  StageDetails,
  StageRuns,
  Validation,
  ValidationRun,
} from './types.ts';

// c1 <- c2 <- c3 on beta
const commit = (sha: string, day: number, branches: Commit['branches'] = ['beta']): Commit => ({
  sha,
  parents: [],
  author: 'A',
  date: `2026-05-0${day}T00:00:00Z`,
  subject: sha,
  branches,
});
const git: GitData = {
  branches: { beta: 'beta', prod: 'prod' },
  beta: [commit('c3', 3), commit('c2', 2), commit('c1', 1)],
  prod_only: [],
  graph: { c3: ['c2'], c2: ['c1'], c1: [] },
  error: null,
};

/** A run on a day at 04:00; the table is done at 04:10 and the run ends at 05:00. */
const run = (id: string, sha: string, day: number, changes: Partial<PipelineRun> = {}) =>
  ({
    id,
    commit: sha,
    state: 'succeeded',
    scheduled: true,
    start: `2026-05-0${day}T04:00:00Z`,
    end: `2026-05-0${day}T05:00:00Z`,
    steps: [
      {
        name: 'x.orders',
        state: 'succeeded',
        start: `2026-05-0${day}T04:05:00Z`,
        end: `2026-05-0${day}T04:10:00Z`,
        error: null,
      },
      { name: 'x.items', state: 'succeeded', start: null, end: null, error: null },
    ],
    url: '',
    ...changes,
  }) as PipelineRun;

const stageRuns = (runs: PipelineRun[], released = 'c3', error: string | null = null) =>
  ({
    configured: true,
    data: error ? null : { runs, released_commit: released, schedule: null, step_label: 'tables' },
    error,
  }) as StageRuns;

const result = (start: string, state = 'success') => ({ start, state }) as ValidationRun;

const validation = (runs: ValidationRun[], changes: Partial<Validation> = {}) =>
  ({
    name: 'orders',
    step: 'x.orders',
    commit: 'c1',
    removed: false,
    state: 'scheduled',
    runs,
    ...changes,
  }) as Validation;

const stage = (validations: Validation[], changes: object = {}) =>
  ({
    started: true,
    settings: { run_status: { request: null, error: null } },
    monitor: {
      syncs: [
        { commit: 'c1', at: '2026-05-01T00:05:00Z' },
        { commit: 'c2', at: '2026-05-02T00:05:00Z' },
        { commit: 'c3', at: '2026-05-03T00:05:00Z' },
      ],
      file_errors: [],
      ...changes,
    },
    validations,
  }) as unknown as StageDetails;

const status = (sha: string, runs: PipelineRun[], validations: Validation[], more: object = {}) =>
  stageResult(sha, git, stageRuns(runs), stage(validations, more));

void test('history includes merged commits', () => {
  assert.deepEqual([...history({ m: ['a', 'b'], a: ['r'], b: ['r'] }, 'm')].sort(), [
    'a',
    'b',
    'm',
    'r',
  ]);
});

void test('a commit without its own run is shown with the run of the next commit', () => {
  const runs = [run('2', 'c3', 4), run('1', 'c2', 3)];
  const historyOf = (sha: string) => history(git.graph, sha);
  assert.equal(findRun(runs, 'c1', historyOf)?.id, '1');
  assert.equal(findRun(runs, 'c3', historyOf)?.id, '2');
  assert.equal(status('c1', runs, []).includedIn, 'c2');
  assert.equal(status('c2', runs, []).includedIn, null);
});

void test('the latest run of the same commit is used', () => {
  assert.equal(status('c3', [run('2', 'c3', 5), run('1', 'c3', 4)], []).run?.id, '2');
});

void test('before a run', () => {
  assert.equal(stageResult('c3', git, stageRuns([], 'c2'), stage([])).status, 'not_compiled');
  assert.equal(stageResult('c2', git, stageRuns([], 'c2'), stage([])).status, 'waiting');
  assert.equal(stageResult('c2', git, stageRuns([], 'c2', 'Down'), stage([])).status, 'unknown');
});

void test('validated only when the full run and every validation succeeded', () => {
  const passed = validation([result('2026-05-04T04:11:00Z')]);
  const other = validation([], { name: 'items' });
  assert.equal(status('c3', [run('1', 'c3', 4)], [passed]).status, 'validated');
  assert.equal(status('c3', [run('1', 'c3', 4)], [passed, other]).status, 'in_progress');
  assert.equal(status('c3', [run('1', 'c3', 4)], []).status, 'no_validations');
});

void test('a validation can pass while the full run goes on', () => {
  const passed = validation([result('2026-05-04T04:11:00Z')]);
  const found = status('c3', [run('1', 'c3', 4, { state: 'running', end: null })], [passed]);
  assert.equal(found.validations[0].status, 'passed');
  assert.equal(found.status, 'in_progress');
});

void test('a validation from before the step was done does not count', () => {
  const early = validation([result('2026-05-04T04:09:00Z')]);
  const found = status('c3', [run('1', 'c3', 4)], [early]);
  assert.equal(found.validations[0].status, 'pending');
  assert.equal(found.status, 'in_progress');
});

void test('results after the next run belong to the next commit', () => {
  const runs = [run('2', 'c3', 4), run('1', 'c2', 3)];
  const both = validation([
    result('2026-05-04T04:11:00Z', 'error'),
    result('2026-05-03T04:11:00Z'),
  ]);
  assert.equal(status('c3', runs, [both]).status, 'failed');
  assert.equal(status('c2', runs, [both]).status, 'validated');
});

void test('a changed validation must run after it was synced', () => {
  const changed = validation([result('2026-05-04T04:11:00Z')], { commit: 'c3' });
  const late = [{ commit: 'c3', at: '2026-05-04T06:00:00Z' }];
  assert.equal(status('c3', [run('1', 'c3', 4)], [changed], { syncs: late }).status, 'in_progress');
});

void test('step states', () => {
  const withStep = (state: RunStep['state']) =>
    run('1', 'c3', 4, { steps: [{ ...run('1', 'c3', 4).steps[0], state }] });
  const first = (r: PipelineRun) => status('c3', [r], [validation([])]).validations[0].status;
  assert.equal(first(withStep('running')), 'waiting');
  assert.equal(first(withStep('failed')), 'step_failed');
  assert.equal(first(withStep('skipped')), 'step_failed');
  assert.equal(first(withStep('succeeded')), 'pending');
  assert.equal(first(run('1', 'c3', 4, { steps: [] })), 'waiting');
});

void test('not synced, removed and broken files', () => {
  const passed = validation([result('2026-05-04T04:11:00Z')]);
  const runs = [run('1', 'c3', 4)];
  assert.equal(
    status('c3', runs, [passed], { syncs: [{ commit: 'c2', at: '2026-05-02T00:00:00Z' }] })
      .validations[0].status,
    'not_synced',
  );
  assert.equal(status('c3', runs, [validation([], { removed: true })]).status, 'no_validations');
  const broken = { file_errors: [{ path: 'a', error: 'No header', commit: 'c3' }] };
  assert.equal(status('c3', runs, [passed], broken).status, 'in_progress');
});

void test('a small run started by hand does not validate a commit', () => {
  const passed = validation([result('2026-05-04T04:11:00Z')]);
  const scheduled = run('0', 'c1', 2);
  const small = run('1', 'c3', 4, { scheduled: false, steps: run('1', 'c3', 4).steps.slice(0, 1) });
  const full = run('1', 'c3', 4, { scheduled: false });
  assert.equal(status('c3', [small, scheduled], [passed]).status, 'in_progress');
  assert.equal(status('c3', [full, scheduled], [passed]).status, 'validated');
});

void test('after a merge commit a changed validation must run after the sync of the merge', () => {
  const merged: GitData = { ...git, graph: { ...git.graph, m: ['c1', 'c3'] } };
  const prod = (at: string) =>
    stageResult(
      'c3',
      merged,
      stageRuns([run('1', 'm', 4)]),
      stage([validation([result('2026-05-04T04:11:00Z')], { commit: 'm' })], {
        syncs: [{ commit: 'm', at }],
      }),
    );
  assert.equal(prod('2026-05-03T12:00:00Z').status, 'validated');
  assert.equal(prod('2026-05-03T12:00:00Z').includedIn, 'm');
  assert.equal(prod('2026-05-04T06:00:00Z').status, 'in_progress');
});

void test('a run without a commit belongs to what was synced when it started', () => {
  const passed = validation([result('2026-05-02T04:11:00Z')]);
  const found = status('c2', [{ ...run('1', '', 2), commit: null }], [passed]);
  assert.equal(found.status, 'validated');
  assert.equal(found.includedIn, null);
});

void test('without a pipeline a validation counts after its sync', () => {
  const plain = (start: string) => ({
    ...stage([validation([result(start)], { step: null })]),
    settings: { run_status: null } as StageDetails['settings'],
  });
  assert.equal(
    stageResult('c3', git, null, plain('2026-05-03T00:06:00Z') as StageDetails).status,
    'validated',
  );
  assert.equal(
    stageResult('c3', git, null, plain('2026-05-03T00:04:00Z') as StageDetails).status,
    'in_progress',
  );
});

void test('prod rows', () => {
  const squash: GitData = {
    ...git,
    beta: [commit('c3', 3), commit('c1', 1, ['beta', 'prod'])],
    prod_only: [commit('p1', 2), commit('p2', 1)],
    graph: { ...git.graph, p1: ['c1'], p2: ['c1'] },
  };
  const stages = { beta: stage([]), prod: stage([]) };
  // p2 ran after p1 although it is older.
  const runs = {
    beta: stageRuns([]),
    prod: stageRuns([run('2', 'p2', 6), run('1', 'p1', 5)]),
  };
  const rows = buildRows(squash, runs, stages);
  assert.deepEqual(
    rows.beta.map((row) => [row.deployed, !!row.prod]),
    [
      ['no', false],
      ['yes', true],
    ],
  );
  assert.deepEqual(
    rows.prodOnly.map((row) => row.commit.sha),
    ['p2', 'p1'],
  );
  assert.ok(rows.prodOnly.every((row) => row.beta === null));

  const newer = buildRows({ ...squash, prod_only: [commit('p1', 4)] }, runs, stages);
  assert.equal(newer.beta[0].deployed, 'none');
});

void test('a rerun repeats the last finished date, not the next one', () => {
  const done = { ...result('2026-05-02T04:11:00Z'), logical_date: '2026-05-02T04:00:00' };
  assert.equal(rerunDate(validation([done], { state: 'success' })), '2026-05-02T04:00:00.000Z');
  // Still waiting for its step: the task already points at the right date.
  assert.equal(rerunDate(validation([done], { state: 'scheduled' })), undefined);
  assert.equal(rerunDate(validation([], { state: 'success' })), undefined);
});
