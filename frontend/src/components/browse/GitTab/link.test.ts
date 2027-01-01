/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  jobsFilter,
  jobsSearch,
  readGitSearch,
  validationsFilter,
  validationsSearch,
} from './link.ts';
import type { JobsFilter, ValidationsFilter } from './types.ts';

void test('a filter survives the address', () => {
  const jobs: JobsFilter = {
    stage: 'prod',
    runId: 'r1',
    states: ['failed', 'skipped'],
    text: 'orders',
  };
  assert.deepEqual(jobsFilter(readGitSearch({ ...jobsSearch(jobs) })), jobs);
  const validations: ValidationsFilter = { stage: 'beta', commit: '', states: [], text: '' };
  assert.deepEqual(
    validationsFilter(readGitSearch({ ...validationsSearch(validations) })),
    validations,
  );
});

void test('unknown values in the address are left out', () => {
  const search = readGitSearch({
    view: 'x',
    stage: 'test',
    state: 'failed,nope',
    run: 12,
    full: 1,
  });
  assert.equal(search.view, undefined);
  assert.equal(search.full, true);
  assert.deepEqual(jobsFilter(search), {
    stage: 'beta',
    runId: '12',
    states: ['failed'],
    text: '',
  });
});
