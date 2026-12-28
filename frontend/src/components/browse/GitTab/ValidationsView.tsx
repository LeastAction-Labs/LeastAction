/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useState } from 'react';

import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle } from '@mui/material';

import { getValidations } from '@/services/staging.service';
import { formatDateTimeInline } from '@/utils/timeFormat';

import { reportUrl } from './RunOutput';
import ValidationPanel from './ValidationPanel';
import { useDebounced, useLoaded } from './hooks';
import { STAGE_LABEL, VALIDATION_LABEL, number, shortSha } from './logic';
import {
  Chips,
  LinkButton,
  Muted,
  Notice,
  PAGE,
  Pager,
  Search,
  Select,
  Status,
  buttonSx,
  duration,
  linkSx,
  tableSx,
} from './parts';
import { STAGES } from './types';
import type {
  Commit,
  Rerun,
  StageDetails,
  StageName,
  StatusData,
  ValidationRow,
  ValidationsFilter,
} from './types';

interface Props {
  projectLaui: string;
  commits: Commit[];
  status: StatusData;
  filter: ValidationsFilter;
  onFilter: (filter: ValidationsFilter) => void;
  version: number;
  canEdit: boolean;
  busy: boolean;
  onRerun: (validations: Rerun[]) => void;
}

export default function ValidationsView(props: Props) {
  const { projectLaui, status, filter, onFilter, version, canEdit, busy, onRerun } = props;
  const { stage, states } = filter;
  const details: StageDetails = status.stages[stage];
  const commits = props.commits.filter((commit) => commit.branches.includes(stage));
  const commit =
    commits.find((c) => c.sha === filter.commit) ??
    commits.find((c) => status.commits[c.sha]?.[stage]?.run) ??
    commits[0];
  const [text, setText] = useState(filter.text);
  const [start, setStart] = useState(0);
  const [selected, setSelected] = useState<ValidationRow | null>(null);
  const [confirm, setConfirm] = useState<Rerun[] | null>(null);
  const search = useDebounced(text);

  useEffect(() => {
    if (search !== filter.text) onFilter({ ...filter, text: search });
    // Only typing changes the text.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const key =
    commit && details.settings ? JSON.stringify([stage, commit.sha, states, search, start]) : '';
  const { data, error, stale, loading } = useLoaded(key, version, () =>
    getValidations(projectLaui, stage, commit.sha, { states, search, start, limit: PAGE }),
  );

  const change = (changes: Partial<ValidationsFilter>) => {
    setStart(0);
    onFilter({ ...filter, ...changes });
  };
  const failed = data?.counts.failed ?? 0;

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5 }}>
        <Select
          label="Stage"
          value={stage}
          options={STAGES.map((name) => ({ value: name, label: STAGE_LABEL[name] }))}
          onChange={(value) => change({ stage: value as StageName, commit: '', states: [] })}
        />
        {commit && (
          <Select
            label="Commit"
            value={commit.sha}
            options={commits.map((c) => ({
              value: c.sha,
              label: `${shortSha(c.sha)} ${c.subject}`,
            }))}
            onChange={(value) => change({ commit: value, states: [] })}
          />
        )}
        <Box sx={{ flex: 1 }} />
        <Search
          value={text}
          onChange={(value) => {
            setText(value);
            setStart(0);
          }}
        />
        {canEdit && failed > 0 && (
          <Button
            size="small"
            variant="outlined"
            sx={buttonSx}
            disabled={busy || stale}
            onClick={() => setConfirm(data?.failed ?? [])}
          >
            Rerun failed
          </Button>
        )}
      </Box>
      {error && <Notice tone="bad">{error}</Notice>}
      {commit && filter.commit && commit.sha !== filter.commit && (
        <Notice tone="busy">
          Commit {shortSha(filter.commit)} of this link is not among the commits that are loaded.
          This is the latest one that ran. Older commits are under Commits, Load more.
        </Notice>
      )}
      {!key && <Muted>{commit ? 'This stage is not started.' : 'No commits.'}</Muted>}
      {data && key && (
        <>
          <Muted>
            {data.run
              ? `Checked after the run of ${formatDateTimeInline(data.run.start)}`
              : details.has_runs
                ? 'No run has used this commit yet'
                : 'Checked after the commit was synced'}
            {data.included_in && `, which ran with ${shortSha(data.included_in)}`}.
          </Muted>
          <Chips
            labels={VALIDATION_LABEL}
            counts={data.counts}
            selected={states}
            onChange={(next) => change({ states: next })}
          />
          <Box sx={{ overflowX: 'auto', opacity: stale ? 0.6 : 1 }}>
            <Box component="table" sx={tableSx}>
              <thead>
                <tr>
                  <th scope="col">Validation</th>
                  <th scope="col">Result</th>
                  <th scope="col">Checks</th>
                  <th scope="col">Ran</th>
                  <th scope="col">Report</th>
                  {canEdit && <th scope="col">Action</th>}
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.task_laui}>
                    <td>
                      <LinkButton onClick={() => setSelected(item)}>{item.name}</LinkButton>
                      <Muted>
                        {item.step ? `after ${item.step}` : 'after the run'}
                        {item.stages?.length === 1 && ` · ${STAGE_LABEL[item.stages[0]]} only`}
                      </Muted>
                      {item.sync_error && <Box sx={{ color: '#dc2626' }}>{item.sync_error}</Box>}
                    </td>
                    <td>
                      <Status label={VALIDATION_LABEL[item.result]} />
                    </td>
                    <td>
                      <Muted>{item.reason ?? item.run?.message ?? '—'}</Muted>
                    </td>
                    <td>
                      {item.run ? (
                        <>
                          {formatDateTimeInline(item.run.start)}
                          <Muted>{duration(item.run.duration)}</Muted>
                        </>
                      ) : (
                        <Muted>—</Muted>
                      )}
                    </td>
                    <td>
                      {item.run?.report_laui ? (
                        <Box
                          component="a"
                          href={reportUrl(item.run.report_laui)}
                          target="_blank"
                          rel="noopener noreferrer"
                          sx={linkSx}
                        >
                          Report
                        </Box>
                      ) : (
                        <Muted>—</Muted>
                      )}
                    </td>
                    {canEdit && (
                      <td>
                        <Button
                          size="small"
                          variant="outlined"
                          sx={buttonSx}
                          disabled={busy || item.state === 'running'}
                          aria-label={`Rerun ${item.name}`}
                          onClick={() => onRerun([item])}
                        >
                          Rerun
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </Box>
          </Box>
          {!data.total && <Muted>No validation matches.</Muted>}
          <Pager
            start={start}
            shown={data.items.length}
            total={data.total}
            busy={loading}
            onPage={setStart}
          />
        </>
      )}
      {selected && (
        <ValidationPanel
          projectLaui={projectLaui}
          validation={selected}
          version={version}
          onClose={() => setSelected(null)}
        />
      )}
      {confirm && (
        <Dialog open onClose={() => setConfirm(null)}>
          <DialogTitle>Rerun failed validations</DialogTitle>
          <DialogContent>
            This starts {number(confirm.length)}{' '}
            {confirm.length === 1 ? 'validation' : 'validations'} in {STAGE_LABEL[stage]}.
            {failed > confirm.length &&
              ` ${number(failed)} have failed; at most ${confirm.length} are started at once.`}
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setConfirm(null)}>Cancel</Button>
            <Button
              variant="contained"
              onClick={() => {
                onRerun(confirm);
                setConfirm(null);
              }}
            >
              Rerun {number(confirm.length)}
            </Button>
          </DialogActions>
        </Dialog>
      )}
    </Box>
  );
}
