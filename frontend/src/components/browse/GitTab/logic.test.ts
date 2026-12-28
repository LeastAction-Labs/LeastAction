/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { buildRows, commitLabel, countText, countTone, isBusy } from './logic.ts';
import type { Row } from './logic.ts';
import type { Commit, GitData, StageResult, StatusData } from './types.ts';

const commit = (sha: string, day: number, branches: Commit['branches'] = ['beta']): Commit => ({
  sha,
  parents: [],
  author: 'A',
  date: `2026-05-0${day}T00:00:00Z`,
  subject: sha,
  branches,
});
const git = (beta: Commit[], prod_only: Commit[] = []): GitData => ({
  branches: { beta: 'beta', prod: 'prod' },
  beta,
  prod_only,
  more: false,
  error: null,
});
const result = (status: StageResult['status'], start?: string) =>
  ({ status, run: start ? { start, state: 'succeeded' } : null, validations: null }) as StageResult;
const status = (commits: StatusData['commits'], more: object = {}) =>
  ({ scheduler_running: true, stages: {}, commits, complete: true, ...more }) as StatusData;

void test('the status says where', () => {
  const label = (beta: StageResult | null, prod: StageResult | null) =>
    commitLabel({ beta, prod } as Row)?.[0];
  const ran = '2026-05-02T04:00:00Z';
  assert.equal(label(result('validated', ran), null), 'Validated in beta');
  assert.equal(label(result('validated', ran), result('failed', ran)), 'Failed in prod');
  // Merged, but prod has not run it yet: beta is still the news.
  assert.equal(label(result('validated', ran), result('waiting')), 'Validated in beta');
  assert.equal(label(null, result('waiting')), 'Waiting for a run in prod');
  assert.equal(label(null, null), undefined);
});

void test('numbers', () => {
  assert.equal(countText({ blocked: 60, passed: 1940 }), '1,940 passed · 60 blocked');
  assert.equal(countTone({ blocked: 60, passed: 1940 }), 'bad');
  assert.equal(countTone({ passed: 5 }), 'good');
  assert.equal(countTone({ passed: 5, waiting: 1 }), 'idle');
  assert.equal(countTone({}), 'idle');
});

void test('prod rows', () => {
  const data = git(
    [commit('c3', 3), commit('c1', 1, ['beta', 'prod'])],
    [commit('p1', 2, ['prod']), commit('p2', 1, ['prod'])],
  );
  // p2 ran after p1 although it is older.
  const found = buildRows(
    data,
    status({
      p1: { beta: null, prod: result('validated', '2026-05-05T04:00:00Z') },
      p2: { beta: null, prod: result('validated', '2026-05-06T04:00:00Z') },
    }),
  );
  assert.deepEqual(
    found.beta.map((row) => row.deployed),
    ['no', 'yes'],
  );
  assert.deepEqual(
    found.prodOnly.map((row) => row.commit.sha),
    ['p2', 'p1'],
  );
  const newer = buildRows({ ...data, prod_only: [commit('p1', 4, ['prod'])] }, null);
  assert.equal(newer.beta[0].deployed, 'none');
});

void test('looks again only while something changes', () => {
  const stage = (state: string, runs: object[] = []) => ({ monitor: { state }, runs });
  const ran = '2026-05-02T04:00:00Z';
  assert.equal(isBusy(null), false);
  assert.equal(isBusy(status({}, { stages: { beta: stage('running') } })), true);
  assert.equal(isBusy(status({}, { stages: { beta: stage('x', [{ state: 'running' }]) } })), true);
  const waiting = { c1: { beta: result('in_progress', ran), prod: null } };
  assert.equal(isBusy(status(waiting)), true);
  assert.equal(isBusy(status(waiting, { scheduler_running: false })), false);
  assert.equal(isBusy(status({ c1: { beta: result('validated', ran), prod: null } })), false);
});
