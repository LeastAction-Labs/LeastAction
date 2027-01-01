/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { Box } from '@mui/material';

import { FONT_WEIGHTS } from '@/constants';
import { formatDateTimeInline } from '@/utils/timeFormat';

import { RUN_LABEL, commitLabel, countText, countTone, number, shortSha } from './logic';
import type { Row } from './logic';
import { LinkButton, Muted, Sha, Status, between, tableSx } from './parts';
import type { RunState, StageDetails, StageName, StageResult, ValidationState } from './types';

export interface OpenView {
  jobs: (stage: StageName, runId: string, states: RunState[]) => void;
  validations: (stage: StageName, commit: string, states: ValidationState[]) => void;
}

function Line({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: '78px 1fr', gap: 1 }}>
      <Muted>{name}</Muted>
      <Box>{children}</Box>
    </Box>
  );
}

interface CellProps {
  stage: StageName;
  sha: string;
  result: StageResult | null;
  details: StageDetails | null;
  open: OpenView;
}

function StageCell({ stage, sha, result, details, open }: CellProps) {
  const { run, jobs, validations } = result ?? {};
  if (!result || (!run && !validations?.total)) return <Muted>—</Muted>;
  const counting = !result.complete;
  const problems = (jobs?.counts.failed ?? 0) + (jobs?.counts.cancelled ?? 0);
  const bad = (['failed', 'blocked'] as const).filter((state) => validations?.counts[state]);
  return (
    <Box sx={{ display: 'grid', gap: 0.5, minWidth: 260 }}>
      {run && (
        <Line name="Jobs">
          <LinkButton onClick={() => open.jobs(stage, run.id, problems ? ['failed'] : [])}>
            <Status label={RUN_LABEL[run.state]} /> {between(run.start, run.end)}
            {counting && ' · Counting…'}
            {jobs && ` · ${number(jobs.counts.succeeded ?? 0)} of ${number(jobs.total)}`}
          </LinkButton>
        </Line>
      )}
      {(validations?.total ?? details?.validation_count ?? 0) > 0 && (
        <Line name="Validations">
          {validations ? (
            <LinkButton onClick={() => open.validations(stage, sha, bad)}>
              <Status label={[countText(validations.counts), countTone(validations.counts)]} />
            </LinkButton>
          ) : (
            <Muted>Counting…</Muted>
          )}
        </Line>
      )}
      {run && (
        <Muted>
          {formatDateTimeInline(run.start)}
          {result.included_in && ` · ran with ${shortSha(result.included_in)}`}
          {!run.scheduled && ' · started by hand'}
        </Muted>
      )}
    </Box>
  );
}

interface Props {
  rows: { beta: Row[]; prodOnly: Row[] };
  stages: Record<StageName, StageDetails> | null;
  open: OpenView;
}

export default function CommitsView({ rows, stages, open }: Props) {
  const renderRow = (row: Row) => {
    const { commit, beta, prod } = row;
    const label = commitLabel(row);
    return (
      <tr key={commit.sha}>
        <td>
          <Box sx={{ minWidth: 200, overflowWrap: 'anywhere' }}>
            {commit.subject || 'No message'}
            <Muted>
              <Sha>{commit.sha}</Sha> {commit.author}, {formatDateTimeInline(commit.date)}
            </Muted>
          </Box>
        </td>
        <td>{label && <Status label={label} />}</td>
        <td>
          <StageCell
            stage="beta"
            sha={commit.sha}
            result={beta}
            details={stages?.beta ?? null}
            open={open}
          />
        </td>
        <td>
          {row.deployed === 'yes' ? (
            <StageCell
              stage="prod"
              sha={commit.sha}
              result={prod}
              details={stages?.prod ?? null}
              open={open}
            />
          ) : (
            <Muted>{row.deployed === 'none' ? 'No match in prod' : 'Not deployed'}</Muted>
          )}
        </td>
      </tr>
    );
  };

  return (
    <Box sx={{ overflowX: 'auto' }}>
      <Box component="table" sx={tableSx}>
        <thead>
          <tr>
            <th scope="col">Commit</th>
            <th scope="col">Status</th>
            <th scope="col">Beta</th>
            <th scope="col">Prod</th>
          </tr>
        </thead>
        <tbody>
          {rows.beta.map(renderRow)}
          {rows.prodOnly.length > 0 && (
            <tr>
              <Box component="td" colSpan={4} sx={{ bgcolor: 'var(--bg-secondary)' }}>
                <Box sx={{ fontWeight: FONT_WEIGHTS.WEIGHT_600 }}>
                  No matching beta commit: ordered by run time
                </Box>
                <Muted>
                  These commits are only on prod, for example after a squash merge or a hotfix. Use
                  normal merges from beta to prod to see both stages in one row.
                </Muted>
              </Box>
            </tr>
          )}
          {rows.prodOnly.map(renderRow)}
        </tbody>
      </Box>
    </Box>
  );
}
