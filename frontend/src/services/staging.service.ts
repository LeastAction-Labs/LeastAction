/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// services/staging.service.ts
import type {
  GitData,
  RunDetails,
  RunStatusData,
  StageDetails,
  StageName,
  StageRuns,
  SyncRequest,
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

async function requestSyncAction<T>(request: SyncRequest): Promise<T> {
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

const read = <T>(action: string) => {
  return (projectLaui: string) =>
    runSyncAction<T>(action, projectLaui, { project_laui: projectLaui });
};

export const getGitStatus = read<GitData>('LeastActionGitStatus');
export const getStagingRunDetails = read<RunDetails>('LeastActionGitRunDetails');

/**
 * Read a stage's runs with the action its settings name. The page knows no service: the API
 * makes sure that every such action returns the run_status format.
 */
export async function getRunStatus(stage: StageDetails): Promise<StageRuns> {
  const setting = stage.settings?.run_status;
  if (!setting) return { configured: false, data: null, error: null };
  if (!setting.request) return { configured: true, data: null, error: setting.error };
  try {
    const data = await requestSyncAction<RunStatusData>(setting.request);
    return { configured: true, data, error: null };
  } catch (e) {
    const error = e instanceof Error ? e.message : 'The runs could not be read';
    return { configured: true, data: null, error };
  }
}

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
