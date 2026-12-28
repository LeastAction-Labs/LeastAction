/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useState } from 'react';

import { Box } from '@mui/material';

import { getJobs } from '@/services/staging.service';
import { formatDateTimeInline } from '@/utils/timeFormat';

import { useDebounced, useLoaded } from './hooks';
import { RUN_LABEL, STAGE_LABEL, number, shortSha } from './logic';
import {
  Chips,
  Muted,
  Notice,
  PAGE,
  Pager,
  Search,
  Select,
  Status,
  between,
  linkSx,
  tableSx,
} from './parts';
import { STAGES } from './types';
import type { JobsFilter, PipelineRun, StageDetails, StageName } from './types';

const RECOUNT_MS = 3_000;

const runLabel = (run: PipelineRun) =>
  [
    run.start ? formatDateTimeInline(run.start) : 'Not started',
    RUN_LABEL[run.state][0],
    run.commit && shortSha(run.commit),
  ]
    .filter(Boolean)
    .join(' · ');

interface Props {
  stages: Record<StageName, StageDetails>;
  filter: JobsFilter;
  onFilter: (filter: JobsFilter) => void;
  version: number;
}

export default function JobsView({ stages, filter, onFilter, version }: Props) {
  const { stage, states } = filter;
  const { runs, details_request: request, validations_by_job, run_error, has_runs } = stages[stage];
  const run = runs.find((r) => r.id === filter.runId) ?? runs[0];
  const [text, setText] = useState(filter.text);
  const [start, setStart] = useState(0);
  const [recount, setRecount] = useState(0);
  const search = useDebounced(text);

  useEffect(() => {
    if (search !== filter.text) onFilter({ ...filter, text: search });
    // Only typing changes the text.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const key = run && request ? JSON.stringify([stage, run.id, run.end, states, search, start]) : '';
  const { data, error, stale, loading } = useLoaded(key, version + recount, () =>
    getJobs(request!, run, { states, search, start, limit: PAGE }),
  );
  const counting = !!data && !data.complete && !data.error;

  useEffect(() => {
    if (!counting) return undefined;
    const timer = setTimeout(() => setRecount((n) => n + 1), RECOUNT_MS);
    return () => clearTimeout(timer);
  }, [counting, data]);

  const change = (changes: Partial<JobsFilter>) => {
    setStart(0);
    onFilter({ ...filter, ...changes });
  };

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5 }}>
        <Select
          label="Stage"
          value={stage}
          options={STAGES.map((name) => ({ value: name, label: STAGE_LABEL[name] }))}
          onChange={(value) => change({ stage: value as StageName, runId: '', states: [] })}
        />
        {run && (
          <Select
            label="Run"
            value={run.id}
            options={runs.map((r) => ({ value: r.id, label: runLabel(r) }))}
            onChange={(value) => change({ runId: value, states: [] })}
          />
        )}
        {run?.url && (
          <Box component="a" href={run.url} target="_blank" rel="noopener noreferrer" sx={linkSx}>
            Open run
          </Box>
        )}
        <Box sx={{ flex: 1 }} />
        {run && (
          <Search
            value={text}
            onChange={(value) => {
              setText(value);
              setStart(0);
            }}
          />
        )}
      </Box>
      {(error ?? data?.error ?? run_error) && (
        <Notice tone="bad">{error ?? data?.error ?? run_error}</Notice>
      )}
      {run && filter.runId && run.id !== filter.runId && (
        <Notice tone="busy">
          The run of this link is no longer among the latest runs. This is the latest one.
        </Notice>
      )}
      {!run && !run_error && (
        <Muted>
          {has_runs
            ? 'The pipeline has not run yet.'
            : 'This stage names no action that reports pipeline runs. Set one in its settings.'}
        </Muted>
      )}
      {run && counting && <Muted>Reading the jobs of this run for the first time…</Muted>}
      {run && data?.complete && (
        <>
          <Chips
            labels={RUN_LABEL}
            counts={data.counts}
            selected={states}
            onChange={(selected) => change({ states: selected })}
          />
          <Box sx={{ overflowX: 'auto', opacity: stale ? 0.6 : 1 }}>
            <Box component="table" sx={tableSx}>
              <thead>
                <tr>
                  <th scope="col">Job</th>
                  <th scope="col">State</th>
                  <th scope="col">Duration</th>
                  <th scope="col">Validations</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((job) => {
                  const waiting = validations_by_job[job.name] ?? 0;
                  const blocks = ['failed', 'cancelled', 'skipped'].includes(job.state);
                  return (
                    <tr key={job.name}>
                      <td>
                        {job.url ? (
                          <Box
                            component="a"
                            href={job.url}
                            {...(!job.url.startsWith('/') && {
                              target: '_blank',
                              rel: 'noopener noreferrer',
                            })}
                            sx={linkSx}
                          >
                            {job.name}
                          </Box>
                        ) : (
                          job.name
                        )}
                        {job.error && <Muted>{job.error}</Muted>}
                      </td>
                      <td>
                        <Status label={RUN_LABEL[job.state]} />
                      </td>
                      <td>{between(job.start, job.end)}</td>
                      <td>
                        {waiting ? (
                          `${blocks ? 'Blocks ' : ''}${number(waiting)}`
                        ) : (
                          <Muted>—</Muted>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </Box>
          </Box>
          {!data.total && <Muted>No job matches.</Muted>}
          <Pager
            start={start}
            shown={data.items.length}
            total={data.total}
            busy={loading}
            onPage={setStart}
          />
        </>
      )}
    </Box>
  );
}
