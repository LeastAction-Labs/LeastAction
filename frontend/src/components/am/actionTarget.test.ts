/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { formatCallArgs, resolveActionTarget, type TargetLookups } from './actionTarget.ts';

const action = { laui: 'act', agent_task_laui: 'agent', thread_laui: 'thr', source_wiki_laui: 'wiki' };
const lookups = (over: Partial<TargetLookups> = {}): TargetLookups => ({
  getCard: async (laui) => ({ laui, kind: 'request', team_laui: 'team' }),
  findCardByThread: async () => null,
  teamOf: () => 'agent-team',
  ...over,
});

test('opens the inbox item with the action selected', async () => {
  assert.deepEqual(await resolveActionTarget(action, lookups()), {
    view: 'mailbox', action: 'act', team: 'team', folder: 'inbox', card: 'wiki', tab: 'details',
  });
});

test('finds the inbox item through the conversation when the action has none', async () => {
  const t = await resolveActionTarget(
    { ...action, source_wiki_laui: undefined },
    lookups({ findCardByThread: async () => ({ laui: 'plan', kind: 'request' }) }),
  );
  assert.equal(t.card, 'plan');
  assert.equal(t.team, 'agent-team');
});

test('falls back to the chat when the inbox item is missing or deleted', async () => {
  for (const getCard of [async () => null, async () => ({ laui: 'wiki', is_deleted: true })]) {
    assert.deepEqual(await resolveActionTarget(action, lookups({ getCard })), {
      view: 'config', action: 'act', team: 'agent-team', laui: 'agent', thread: 'thr',
    });
  }
});

test('falls back to the queue when there is no item and no chat', async () => {
  const t = await resolveActionTarget({ laui: 'act' }, lookups());
  assert.equal(t.view, 'actions');
});

test('formats captured arguments, keeping text that is not JSON', () => {
  assert.equal(formatCallArgs('{"a":1}'), '{\n  "a": 1\n}');
  assert.equal(formatCallArgs('plain'), 'plain');
  assert.equal(formatCallArgs(undefined), '');
});
