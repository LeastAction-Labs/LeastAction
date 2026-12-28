/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// services/staging.service.ts
import type {
  FullRun,
  GitData,
  JobsPage,
  RunState,
  StageName,
  StatusData,
  SyncRequest,
  ValidationState,
  ValidationsPage,
} from '@/components/browse/GitTab/types';
import { CORE_BACKEND_URL } from '@/config/urls';

import { httpJson } from './api';
import { searchCatalogItems } from './catalog.service';
import type { SearchCatalogFilters } from './catalog.service';

const SYNC_ACTION_URL = `${CORE_BACKEND_URL}/api/v1/action/sync`;
const TASK_URL = `${CORE_BACKEND_URL}/api/v1/task`;

interface NamedItem {
  laui: string;
  name: string;
  project_laui?: string;
}

const actionLauis = new Map<string, Promise<string>>();

/** The project's own copy of an action if it has one, otherwise the installed one. */
async function findAction(name: string, projectLaui: string): Promise<string> {
  const data = (await searchCatalogItems('action', false, {
    filters: { name },
    projection: ['name', 'project_laui'],
    perPage: 50,
  })) as { items?: NamedItem[] };
  const found = (data.items ?? []).filter((item) => item.name === name);
  const action = found.find((item) => item.project_laui === projectLaui) ?? found[0];
  if (!action) throw new Error(`The action ${name} is not installed, or you may not view it.`);
  return action.laui;
}

async function requestSyncAction<T>(
  request: SyncRequest & { view?: Record<string, unknown> },
): Promise<T> {
  const { result } = await httpJson<{ result: T }>(SYNC_ACTION_URL, {
    method: 'POST',
    quiet: true,
    body: { ...request },
  });
  return result;
}

/**
 * Run an action marked `sync` in the API, as the current user, and return what it returned.
 * Errors are thrown without a notification, so a page can show them in place.
 */
export async function runSyncAction<T>(
  name: string,
  projectLaui: string,
  actionVariables: Record<string, unknown>,
): Promise<T> {
  const key = `${projectLaui}/${name}`;
  let laui = actionLauis.get(key);
  if (!laui) {
    laui = findAction(name, projectLaui);
    actionLauis.set(key, laui);
  }
  try {
    return await requestSyncAction<T>({
      item_laui: await laui,
      connection_laui: null,
      action_variables: actionVariables,
    });
  } catch (error) {
    actionLauis.delete(key); // the action may have been replaced
    throw error;
  }
}

interface ReadOptions {
  limit: number;
  /** Ask Git and the pipeline's service again instead of using an answer from seconds ago. */
  fresh: boolean;
}

export const getGitStatus = (projectLaui: string, options: ReadOptions) =>
  runSyncAction<GitData>('LeastActionGitStatus', projectLaui, {
    project_laui: projectLaui,
    ...options,
  });

export const getValidationStatus = (projectLaui: string, options: ReadOptions) =>
  runSyncAction<StatusData>('LeastActionGitValidationStatus', projectLaui, {
    project_laui: projectLaui,
    ...options,
  });

interface Page<State extends string> {
  states: State[];
  search: string;
  start: number;
  limit: number;
}

export const getValidations = (
  projectLaui: string,
  stage: StageName,
  commit: string,
  { states, search, start, limit }: Page<ValidationState>,
) =>
  runSyncAction<ValidationsPage>('LeastActionGitValidationDetails', projectLaui, {
    project_laui: projectLaui,
    stage,
    commit,
    states,
    search,
    limit,
    page_token: String(start),
  });

export const getPastResults = (projectLaui: string, taskLaui: string) =>
  runSyncAction<{ runs: FullRun[] }>('LeastActionGitValidationDetails', projectLaui, {
    project_laui: projectLaui,
    task_laui: taskLaui,
    limit: 20,
  });

/** One page of a run's jobs. The stage's settings name the action, whichever service it asks. */
export const getJobs = (
  request: SyncRequest,
  run: { id: string; end: string | null },
  { states, search, start, limit }: Page<RunState>,
) =>
  requestSyncAction<JobsPage>({
    ...request,
    action_variables: { ...request.action_variables, run_id: run.id },
    view: { states, search, limit, page_token: String(start), ended: run.end },
  });

export interface StageSettings {
  git: {
    repo_url: string;
    branch: string;
    folder_path: string;
    connection: string;
    connections: { warehouse?: string };
  };
  run_status: { action?: string; connection?: string };
}

export interface StartResult {
  error?: string;
  warnings?: string[];
}

export async function startStage(
  projectLaui: string,
  stage: StageName,
  settings: StageSettings,
): Promise<StartResult> {
  return await runSyncAction<StartResult>('LeastActionGitStagingStart', projectLaui, {
    project_laui: projectLaui,
    stage,
    settings,
  });
}

async function getNames(itemType: string, filters?: SearchCatalogFilters): Promise<string[]> {
  const data = (await searchCatalogItems(itemType, false, {
    filters,
    projection: ['name'],
    perPage: 200,
  })) as { items?: NamedItem[] };
  return [...new Set((data.items ?? []).map((item) => item.name))].sort();
}

export const getConnectionNames = () => getNames('connection');
export const getRunStatusActions = () => getNames('action', { output_format: 'run_status' });

/** Run a task now: the monitor ("Sync now") or a validation ("Rerun"). */
export async function runTaskNow(taskLaui: string, logicalDate?: string): Promise<void> {
  await httpJson(TASK_URL, {
    method: 'POST',
    body: {
      item_type: 'task',
      item_laui: taskLaui,
      ...(logicalDate && { logical_date: logicalDate }),
    },
  });
}
