/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// What the Git tab shows is kept in the address, so a link or a bookmark opens the same view.
import { RUN_LABEL, VALIDATION_LABEL } from './logic.ts';
import { STAGES } from './types.ts';
import type { JobsFilter, StageName, ValidationsFilter, ViewName } from './types.ts';

export interface GitSearch {
  view?: ViewName;
  stage?: StageName;
  run?: string;
  commit?: string;
  /** Names separated by commas. */
  state?: string;
  q?: string;
  /** Only the Git view, without the rest of the page. */
  full?: boolean;
}

/** Removes the values of the Git tab from an address. */
export const NO_GIT_SEARCH = {
  view: undefined,
  stage: undefined,
  run: undefined,
  commit: undefined,
  state: undefined,
  q: undefined,
  full: undefined,
};

const text = (value: unknown) =>
  typeof value === 'string' || typeof value === 'number' ? String(value) || undefined : undefined;
const known = <Name extends string>(names: readonly Name[], value: unknown) =>
  names.find((name) => name === value);

/** Reads the values of an address, which anyone can type. */
export function readGitSearch(search: Record<string, unknown>): GitSearch {
  return {
    view: known(['commits', 'jobs', 'validations'], search.view),
    stage: known(STAGES, search.stage),
    run: text(search.run),
    commit: text(search.commit),
    state: text(search.state),
    q: text(search.q),
    full: search.full === true || search.full === 1 || undefined,
  };
}

const states = <State extends string>(labels: Record<State, unknown>, value = '') =>
  value.split(',').filter((name): name is State => name in labels);

export const jobsFilter = ({ stage, run, state, q }: GitSearch): JobsFilter => ({
  stage: stage ?? 'beta',
  runId: run ?? '',
  states: states(RUN_LABEL, state),
  text: q ?? '',
});

export const jobsSearch = (filter: JobsFilter): GitSearch => ({
  view: 'jobs',
  stage: filter.stage,
  run: filter.runId || undefined,
  state: filter.states.join(',') || undefined,
  q: filter.text || undefined,
});

export const validationsFilter = ({ stage, commit, state, q }: GitSearch): ValidationsFilter => ({
  stage: stage ?? 'beta',
  commit: commit ?? '',
  states: states(VALIDATION_LABEL, state),
  text: q ?? '',
});

export const validationsSearch = (filter: ValidationsFilter): GitSearch => ({
  view: 'validations',
  stage: filter.stage,
  commit: filter.commit || undefined,
  state: filter.states.join(',') || undefined,
  q: filter.text || undefined,
});
