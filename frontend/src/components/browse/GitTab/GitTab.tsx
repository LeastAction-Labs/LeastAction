/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import type { SyntheticEvent } from 'react';

import { Box, Button, CircularProgress } from '@mui/material';

import { FONT_SIZES, FONT_WEIGHTS } from '@/constants';
import {
  getGitStatus,
  getRunStatus,
  getStagingRunDetails,
  runTaskNow,
} from '@/services/staging.service';
import { formatDateTimeInline } from '@/utils/timeFormat';

import AllRuns from './AllRuns';
import CommitDetails from './CommitDetails';
import StageHeader from './StageHeader';
import StartDialog from './StartDialog';
import { COMMIT_LABEL, RUN_LABEL, buildRows, isBusy, shortSha } from './logic';
import type { Row, StageResult, Tone } from './logic';
import { Muted, Notice, Sha, Status, between, buttonSx, tableSx } from './parts';
import { STAGES } from './types';
import type { GitData, RunDetails, StageName, StageRuns } from './types';

const REFRESH_MS = 30_000;
const COLUMNS = 7;

interface Loaded<T> {
  data: T | null;
  error: string | null;
}
const nothing = { data: null, error: null };

/** Keeps the last good data on screen when a refresh fails. */
async function load<T>(
  request: Promise<T>,
  set: (update: (before: Loaded<T>) => Loaded<T>) => void,
  isCurrent: () => boolean,
) {
  try {
    const data = await request;
    if (isCurrent()) set(() => ({ data, error: null }));
  } catch (e) {
    const error = e instanceof Error ? e.message : 'The request failed';
    if (isCurrent()) set((before) => ({ ...before, error }));
  }
}

function RunCell({ result, label }: { result: StageResult | null; label: string }) {
  if (!result) return <>—</>;
  if (!result.runStatus) return <Muted>{result.status === 'unknown' ? 'Unknown' : '—'}</Muted>;
  const { run } = result;
  return (
    <>
      <Status label={RUN_LABEL[result.runStatus]} />
      {run && (
        <Muted>
          {run.steps.filter((step) => step.state === 'succeeded').length} of {run.steps.length}{' '}
          {label}, {between(run.start, run.end)}
          {!run.scheduled && ', by hand'}
          <br />
          {result.includedIn
            ? `Included in ${shortSha(result.includedIn)}`
            : formatDateTimeInline(run.start)}
        </Muted>
      )}
    </>
  );
}

function ValidationCell({ result }: { result: StageResult | null }) {
  if (!result?.validations.length) return <>—</>;
  const { validations, passed } = result;
  const failed = validations.some((v) => v.status === 'failed' || v.status === 'step_failed');
  const running = validations.some((v) => v.status === 'running');
  const tone: Tone = failed
    ? 'bad'
    : passed === validations.length
      ? 'good'
      : running
        ? 'busy'
        : 'idle';
  return <Status label={[`${passed} of ${validations.length} passed`, tone]} />;
}

interface Props {
  projectLaui: string;
  canEdit: boolean;
  onOpenScheduler: (event: SyntheticEvent) => void;
}

export default function GitTab({ projectLaui, canEdit, onOpenScheduler }: Props) {
  const [git, setGit] = useState<Loaded<GitData>>(nothing);
  const [runs, setRuns] = useState<Record<StageName, StageRuns> | null>(null);
  const [details, setDetails] = useState<Loaded<RunDetails>>(nothing);
  const [version, setVersion] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [starting, setStarting] = useState<StageName | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);

  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let current = true;
    const isCurrent = () => current;
    setLoading(true);
    const readStages = async () => {
      const found = await getStagingRunDetails(projectLaui);
      if (!isCurrent()) return found;
      // The stage's settings name the action that reports its runs.
      const read = await Promise.all(STAGES.map((name) => getRunStatus(found.stages[name])));
      if (isCurrent()) {
        setRuns((before) => ({
          beta: { ...read[0], data: read[0].data ?? before?.beta.data ?? null },
          prod: { ...read[1], data: read[1].data ?? before?.prod.data ?? null },
        }));
      }
      return found;
    };
    void Promise.all([
      load(getGitStatus(projectLaui), setGit, isCurrent),
      load(readStages(), setDetails, isCurrent),
    ]).then(() => {
      if (current) setLoading(false);
    });
    return () => {
      current = false;
    };
  }, [projectLaui, version]);

  const stages = details.data?.stages ?? null;
  const active = isBusy(runs, stages);

  useEffect(() => {
    if (!active || loading) return undefined;
    const timer = setTimeout(refresh, REFRESH_MS);
    return () => clearTimeout(timer);
  }, [active, loading, refresh]);

  const rows = useMemo(
    () => (git.data ? buildRows(git.data, runs, stages) : null),
    [git.data, runs, stages],
  );

  const stepLabels = {
    beta: runs?.beta.data?.step_label ?? 'steps',
    prod: runs?.prod.data?.step_label ?? 'steps',
  };

  const run = async (taskLaui: string, logicalDate?: string) => {
    setBusy(true);
    try {
      await runTaskNow(taskLaui, logicalDate);
    } catch {
      // The API client has shown the error.
    } finally {
      setBusy(false);
      refresh();
    }
  };

  const started = STAGES.some((name) => stages?.[name].started);
  const requestErrors = [
    ['Git', git.error ?? git.data?.error],
    ['LeastAction', details.error],
  ].filter(([, error]) => error);

  const renderRow = (row: Row) => {
    const { commit, beta, prod } = row;
    const isOpen = open === commit.sha;
    // Prod decides once the commit is there.
    const status = (prod ?? beta)?.status;
    return (
      <Fragment key={commit.sha}>
        <tr>
          <td>
            <Box sx={{ minWidth: 220 }}>
              <Button
                aria-expanded={isOpen}
                onClick={() => setOpen(isOpen ? null : commit.sha)}
                sx={{
                  p: 0,
                  textTransform: 'none',
                  textAlign: 'left',
                  justifyContent: 'flex-start',
                  fontSize: FONT_SIZES.SM,
                  color: 'var(--text-primary)',
                }}
              >
                {commit.subject || 'No message'}
              </Button>
              <Muted>
                <Sha>{commit.sha}</Sha> {commit.author}, {formatDateTimeInline(commit.date)}
              </Muted>
            </Box>
          </td>
          <td>{status && <Status label={COMMIT_LABEL[status]} />}</td>
          <td>
            <RunCell result={beta} label={stepLabels.beta} />
          </td>
          <td>
            <ValidationCell result={beta} />
          </td>
          <td>
            {row.deployed === 'yes' ? (
              'On prod'
            ) : (
              <Muted>{row.deployed === 'none' ? 'No match in prod' : 'Not deployed'}</Muted>
            )}
          </td>
          <td>
            <RunCell result={prod} label={stepLabels.prod} />
          </td>
          <td>
            <ValidationCell result={prod} />
          </td>
        </tr>
        {isOpen && (
          <tr>
            <Box component="td" colSpan={COLUMNS} sx={{ p: '0 !important' }}>
              <CommitDetails
                row={row}
                stepLabels={stepLabels}
                canEdit={canEdit}
                busy={busy}
                onRerun={(laui, logicalDate) => void run(laui, logicalDate)}
              />
            </Box>
          </tr>
        )}
      </Fragment>
    );
  };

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
        <Box
          component="h2"
          sx={{ m: 0, fontSize: FONT_SIZES.BASE, fontWeight: FONT_WEIGHTS.WEIGHT_600 }}
        >
          Git
        </Box>
        <Box sx={{ flex: 1 }} />
        {loading && <CircularProgress size={14} sx={{ color: 'var(--text-secondary)' }} />}
        <Button
          size="small"
          variant="outlined"
          sx={buttonSx}
          disabled={loading}
          onClick={() => {
            setWarnings([]);
            refresh();
          }}
        >
          Refresh
        </Button>
      </Box>

      {requestErrors.map(([source, error]) => (
        <Notice key={source} tone="bad">
          {source}: {error}
        </Notice>
      ))}
      {warnings.map((warning) => (
        <Notice key={warning} tone="busy">
          {warning}
        </Notice>
      ))}
      {started && details.data && !details.data.scheduler_running && (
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

      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2 }}>
        {STAGES.map((name) => (
          <StageHeader
            key={name}
            name={name}
            stage={stages?.[name] ?? null}
            runs={runs?.[name] ?? null}
            schedulerRunning={!!details.data?.scheduler_running}
            canEdit={canEdit}
            busy={busy}
            onStart={() => setStarting(name)}
            onSync={() => {
              const laui = stages?.[name].monitor?.task_laui;
              if (laui) void run(laui);
            }}
          />
        ))}
      </Box>

      {rows && (rows.beta.length > 0 || rows.prodOnly.length > 0) && (
        <Box sx={{ overflowX: 'auto' }}>
          <Box component="table" sx={tableSx}>
            <thead>
              <tr>
                <th scope="col">Commit</th>
                <th scope="col">Status</th>
                <th scope="col">Beta run</th>
                <th scope="col">Pre validation</th>
                <th scope="col">Deployed</th>
                <th scope="col">Prod run</th>
                <th scope="col">Post validation</th>
              </tr>
            </thead>
            <tbody>
              {rows.beta.map(renderRow)}
              {rows.prodOnly.length > 0 && (
                <tr>
                  <Box component="td" colSpan={COLUMNS} sx={{ bgcolor: 'var(--bg-secondary)' }}>
                    <Box sx={{ fontWeight: FONT_WEIGHTS.WEIGHT_600 }}>
                      No matching beta commit: ordered by run time
                    </Box>
                    <Muted>
                      These commits are only on prod, for example after a squash merge or a hotfix.
                      Use normal merges from beta to prod to see both stages in one row.
                    </Muted>
                  </Box>
                </tr>
              )}
              {rows.prodOnly.map(renderRow)}
            </tbody>
          </Box>
        </Box>
      )}

      {started && details.data && (
        <Box component="section" sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
          <Box
            component="h3"
            sx={{ m: 0, fontSize: FONT_SIZES.BASE, fontWeight: FONT_WEIGHTS.WEIGHT_600 }}
          >
            All runs
          </Box>
          <AllRuns details={details.data} />
        </Box>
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
            refresh();
          }}
        />
      )}
    </Box>
  );
}
