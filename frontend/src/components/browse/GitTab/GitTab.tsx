/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { SyntheticEvent } from 'react';

import { Box, Button, CircularProgress, Tab, Tabs } from '@mui/material';

import { FONT_SIZES, FONT_WEIGHTS } from '@/constants';
import { getGitStatus, getValidationStatus, runTaskNow } from '@/services/staging.service';

import CommitsView from './CommitsView';
import JobsView from './JobsView';
import StageHeader from './StageHeader';
import StartDialog from './StartDialog';
import ValidationsView from './ValidationsView';
import { useLoaded } from './hooks';
import { jobsFilter, jobsSearch, validationsFilter, validationsSearch } from './link';
import type { GitSearch } from './link';
import { buildRows, isBusy } from './logic';
import { Muted, Notice, buttonSx } from './parts';
import { STAGES } from './types';
import type { Rerun, StageName, ViewName } from './types';

const REFRESH_MS = 20_000;
const RECOUNT_MS = 3_000;
const COMMITS = 20;
const RERUNS_AT_ONCE = 4;
const VIEWS: [ViewName, string][] = [
  ['commits', 'Commits'],
  ['jobs', 'Jobs'],
  ['validations', 'Validations'],
];

interface Props {
  projectLaui: string;
  projectName: string;
  canEdit: boolean;
  /** What to show, from the address of the page. */
  search: GitSearch;
  onSearch: (search: GitSearch, replace: boolean) => void;
  onOpenScheduler: (event: SyntheticEvent) => void;
}

export default function GitTab(props: Props) {
  const { projectLaui, projectName, canEdit, search, onSearch, onOpenScheduler } = props;
  const { view = 'commits', full } = search;
  // Changing the view keeps what the other views showed.
  const last = useRef<Partial<Record<ViewName, GitSearch>>>({});
  useEffect(() => {
    last.current[view] = search;
  }, [view, search]);
  const [limit, setLimit] = useState(COMMITS);
  // `fresh` skips the answers from a few seconds ago: only when a person asks for it.
  const [reload, setReload] = useState({ version: 0, fresh: false });
  const [busy, setBusy] = useState(false);
  const [starting, setStarting] = useState<StageName | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);

  const refresh = useCallback(
    (fresh: boolean) => setReload(({ version }) => ({ version: version + 1, fresh })),
    [],
  );

  const key = `${projectLaui}/${limit}`;
  const options = { limit, fresh: reload.fresh };
  const git = useLoaded(key, reload.version, () => getGitStatus(projectLaui, options));
  const status = useLoaded(key, reload.version, () => getValidationStatus(projectLaui, options));
  const loading = git.loading || status.loading;

  const stages = status.data?.stages ?? null;
  const counting = !!status.data && !status.data.complete;
  const active = counting || isBusy(status.data);

  useEffect(() => {
    if (!active || loading) return undefined;
    const timer = setTimeout(() => refresh(false), counting ? RECOUNT_MS : REFRESH_MS);
    return () => clearTimeout(timer);
  }, [active, counting, loading, refresh]);

  const rows = useMemo(
    () => (git.data ? buildRows(git.data, status.data) : null),
    [git.data, status.data],
  );

  const run = async (tasks: Rerun[]) => {
    setBusy(true);
    const open = [...tasks];
    const worker = async () => {
      for (let task = open.shift(); task; task = open.shift()) {
        // The API client shows the error. The others still start.
        await runTaskNow(task.task_laui, task.rerun_date ?? undefined).catch(() => undefined);
      }
    };
    await Promise.all(Array.from({ length: RERUNS_AT_ONCE }, worker));
    setBusy(false);
    refresh(false);
  };

  const started = STAGES.some((name) => stages?.[name].started);
  const errors = [
    ['Git', git.error ?? git.data?.error],
    ['LeastAction', status.error],
  ].filter(([, error]) => error);

  return (
    <Box
      sx={{
        p: 2,
        display: 'flex',
        flexDirection: 'column',
        gap: 2,
        color: 'var(--text-primary)',
        fontSize: FONT_SIZES.SM,
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
        {full && (
          <Box component="h1" sx={{ m: 0, fontSize: FONT_SIZES.MD, fontWeight: 600 }}>
            {projectName}
          </Box>
        )}
        <Tabs
          value={view}
          onChange={(_, value: ViewName) => {
            const stage = view === 'commits' ? undefined : search.stage;
            onSearch({ stage, ...last.current[value], view: value, full }, false);
          }}
          aria-label="Git views"
          sx={{
            minHeight: 34,
            '& .MuiTab-root': {
              minHeight: 34,
              py: 0,
              textTransform: 'none',
              fontSize: FONT_SIZES.SM,
              fontWeight: FONT_WEIGHTS.WEIGHT_600,
              color: 'var(--text-secondary)',
            },
            '& .Mui-selected': { color: 'var(--text-primary) !important' },
            '& .MuiTabs-indicator': { bgcolor: 'var(--accent)' },
          }}
        >
          {VIEWS.map(([name, label]) => (
            <Tab key={name} value={name} label={label} disabled={name !== 'commits' && !started} />
          ))}
        </Tabs>
        <Box sx={{ flex: 1 }} />
        {loading && <CircularProgress size={14} sx={{ color: 'var(--text-secondary)' }} />}
        <Button
          size="small"
          variant="outlined"
          sx={buttonSx}
          disabled={loading}
          onClick={() => {
            setWarnings([]);
            refresh(true);
          }}
        >
          Refresh
        </Button>
        <Button
          size="small"
          variant="outlined"
          sx={buttonSx}
          onClick={() => onSearch({ ...search, full: !full || undefined }, false)}
        >
          {full ? 'Exit full screen' : 'Full screen'}
        </Button>
      </Box>

      {errors.map(([source, error]) => (
        <Notice key={source} tone="bad">
          {source}: {error}
        </Notice>
      ))}
      {warnings.map((warning) => (
        <Notice key={warning} tone="busy">
          {warning}
        </Notice>
      ))}
      {started && status.data && !status.data.scheduler_running && (
        <Notice tone="busy">
          The project scheduler is stopped, so commits are not synced and validations do not run on
          their schedule.
          {canEdit && (
            <Button size="small" variant="outlined" sx={buttonSx} onClick={onOpenScheduler}>
              Open Scheduler
            </Button>
          )}
        </Notice>
      )}

      {view === 'commits' && (
        <>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2 }}>
            {STAGES.map((name) => (
              <StageHeader
                key={name}
                name={name}
                stage={stages?.[name] ?? null}
                schedulerRunning={!!status.data?.scheduler_running}
                canEdit={canEdit}
                busy={busy}
                onStart={() => setStarting(name)}
                onSync={() => {
                  const laui = stages?.[name].monitor?.task_laui;
                  if (laui) void run([{ task_laui: laui, rerun_date: null }]);
                }}
              />
            ))}
          </Box>
          {rows && (rows.beta.length > 0 || rows.prodOnly.length > 0) && (
            <CommitsView
              rows={rows}
              stages={stages}
              open={{
                jobs: (stage, runId, states) =>
                  onSearch({ ...jobsSearch({ stage, runId, states, text: '' }), full }, false),
                validations: (stage, commit, states) =>
                  onSearch(
                    { ...validationsSearch({ stage, commit, states, text: '' }), full },
                    false,
                  ),
              }}
            />
          )}
          {git.data?.more && (
            <Box>
              <Button
                size="small"
                variant="outlined"
                sx={buttonSx}
                disabled={loading}
                onClick={() => setLimit(limit + COMMITS)}
              >
                Load more
              </Button>
            </Box>
          )}
        </>
      )}
      {view !== 'commits' && !status.data && <Muted>Loading…</Muted>}
      {view === 'jobs' && stages && (
        <JobsView
          stages={stages}
          filter={jobsFilter(search)}
          onFilter={(filter) => onSearch({ ...jobsSearch(filter), full }, true)}
          version={reload.version}
        />
      )}
      {view === 'validations' && status.data && git.data && (
        <ValidationsView
          projectLaui={projectLaui}
          commits={[...git.data.beta, ...git.data.prod_only]}
          status={status.data}
          filter={validationsFilter(search)}
          onFilter={(filter) => onSearch({ ...validationsSearch(filter), full }, true)}
          version={reload.version}
          canEdit={canEdit}
          busy={busy}
          onRerun={(tasks) => void run(tasks)}
        />
      )}

      {starting && (
        <StartDialog
          projectLaui={projectLaui}
          stage={starting}
          other={stages?.[starting === 'beta' ? 'prod' : 'beta'] ?? null}
          onClose={() => setStarting(null)}
          onStarted={(found) => {
            setWarnings(found);
            setStarting(null);
            refresh(true);
          }}
        />
      )}
    </Box>
  );
}
