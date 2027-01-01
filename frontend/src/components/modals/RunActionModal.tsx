/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useState } from 'react';

import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import { Box, Button, Typography } from '@mui/material';

import type { RunActionModalDataType } from '@/contexts/ActionContext';
import { RunActionModalMode, useActionContext } from '@/contexts/ActionContext';
import { useGlobal } from '@/contexts/GlobalContext';
import { getCatalogItemById, runAction } from '@/services/index';
import type { TaskRunResponse } from '@/services/task.service';

import SessionDetailView from '../logs/SessionDetailView';
import {
  AutocompleteCom,
  BaseModal,
  ModalForm,
  QuickSearch,
  StyledTextField,
  SyncChip,
} from '../ui';

interface Outcome {
  ok: boolean;
  error?: string;
  /** What a sync action returned. A worker only reports whether the action worked. */
  data?: string;
}

const MAX_RESULT_CHARS = 100_000;

async function getOutcome(run: Promise<TaskRunResponse>): Promise<Outcome> {
  try {
    const { sync, result } = await run;
    const data = sync ? (JSON.stringify(result, null, 2) ?? 'null') : undefined;
    return { ok: result !== false, data: data?.slice(0, MAX_RESULT_CHARS) };
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : 'The action could not be run' };
  }
}

interface ActionVariablesModalProps {
  open: boolean;
  loading?: boolean;
}

export default function RunActionModal({
  open,
  loading: dataLoading = false,
}: ActionVariablesModalProps) {
  const { runActionModalData, setRunActionModalData } = useActionContext();

  const { accountLaui, projectLauis } = useGlobal();

  const [actionVariablesFormValues, setActionVariablesFormValues] = useState<Record<string, any>>(
    {},
  ); // ActionVariablesForm
  const [name, setName] = useState<string>('');
  const [description, setDescription] = useState<string>('');
  const projects =
    projectLauis.length != 0
      ? projectLauis
      : JSON.parse(localStorage.getItem('la_project_lauis') || '[]');
  // Selected values
  const [selectedWorkflow, setSelectedWorkflow] = useState<string>('');
  const [selectedConnection, setSelectedConnection] = useState<string>('');
  const [selectedProject, setSelectedProject] = useState<string>(projectLauis[0]);

  // State management from second file
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessionDate, setSessionDate] = useState<string>('');
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  const [isSync, setIsSync] = useState(false);

  const actionLaui = runActionModalData?.actionLaui;
  useEffect(() => {
    setIsSync(false);
    if (!open || !actionLaui) return;
    let shown = true;
    getCatalogItemById(actionLaui)
      .then((action) => {
        if (shown) setIsSync(action.sync === true);
      })
      .catch(() => {
        /* Only the label is missing. Running the action reports the problem. */
      });
    return () => {
      shown = false;
    };
  }, [open, actionLaui]);

  const started = runActionModalData?.started;
  useEffect(() => {
    if (!started) return;
    let shown = true;
    setOutcome(null);
    setSessionId(started.sessionId);
    setSessionDate(new Date().toISOString().split('T')[0]);
    void getOutcome(started.run).then((result) => {
      if (shown) setOutcome(result);
    });
    return () => {
      shown = false;
    };
  }, [started]);

  useEffect(() => {
    if (runActionModalData?.actionVariables) {
      // Initialize form values with default values from actionVariables
      const initialValues: Record<string, any> = {};
      Object.entries(runActionModalData.actionVariables).forEach(([key, value]) => {
        initialValues[key] = value;
      });
      setActionVariablesFormValues(initialValues);
    }
  }, [runActionModalData]);

  if (!runActionModalData || !setRunActionModalData) return null;

  const handleClose = () => {
    setError(null);
    setSessionId(null);
    setSessionDate('');
    setOutcome(null);
    setName('');
    setDescription('');
    setSelectedWorkflow('');
    setSelectedConnection('');
    setRunActionModalData({
      ...runActionModalData,
      isOpen: false,
      started: undefined,
    } as RunActionModalDataType);
  };

  const handleSubmit = async () => {
    setError(null);
    if (runActionModalData.mode === RunActionModalMode.CREATE) {
      if (!selectedProject || !selectedWorkflow || !name) {
        setError('project,workflow and name cannot be empty');
        return;
      }
    }
    setSubmitting(true);
    setOutcome(null);
    const preSessionId = crypto.randomUUID();
    setSessionId(preSessionId);
    setSessionDate(new Date().toISOString().split('T')[0]);
    const run = async (): Promise<TaskRunResponse> => {
      if (runActionModalData.mode === RunActionModalMode.RUN) {
        return await runAction(
          {
            item_laui: runActionModalData.actionLaui,
            action_variables: actionVariablesFormValues,
            connection_laui: selectedConnection || null,
          },
          preSessionId,
        );
      } else {
        const { item_laui } = await runAction({
          ...runActionModalData.operatorData,
          name: name,
          description: description,
          parent_laui: selectedWorkflow,
          project_laui: selectedProject,
          connection_laui: selectedConnection || null,
          account_laui: accountLaui || localStorage.getItem('la_account_laui'),
          action_variables: actionVariablesFormValues,
        });
        return await runAction(
          {
            item_laui: item_laui,
            action_variables: actionVariablesFormValues,
            connection_laui: selectedConnection || null,
          },
          preSessionId,
        );
      }
    };
    setOutcome(await getOutcome(run()));
    setSubmitting(false);
  };

  const loading = submitting || dataLoading;

  const logsActions = (
    <Button
      onClick={handleClose}
      size="small"
      variant="contained"
      sx={{
        bgcolor: 'var(--text-primary)',
        color: 'var(--bg-secondary)',
        textTransform: 'none',
        fontWeight: 'bold',
        '&:hover': {
          bgcolor: 'var(--bg-secondary)',
          color: 'var(--text-primary)',
        },
        py: 0.5,
        px: 1.5,
      }}
    >
      Close
    </Button>
  );

  const ModalActions = sessionId ? (
    logsActions
  ) : (
    <>
      <Button
        onClick={handleClose}
        disabled={loading}
        size="small"
        variant="outlined"
        sx={{
          color: 'var(--text-secondary)',
          borderColor: 'var(--border)',
          '&:hover': {
            borderColor: 'var(--primary-main)',
            color: 'var(--text-primary)',
          },
        }}
      >
        Cancel
      </Button>
      <Button
        onClick={() => void handleSubmit()}
        disabled={loading}
        size="small"
        variant="contained"
        startIcon={<PlayArrowIcon />}
        sx={{
          bgcolor: 'var(--text-primary)',
          color: 'var(--bg-secondary)',
          textTransform: 'none',
          fontWeight: 'bold',
          '&:hover': {
            bgcolor: 'var(--bg-secondary)',
            color: 'var(--text-primary)',
          },
          py: 0.5,
          px: 1.5,
          '&:disabled': {
            bgcolor: 'var(--bg-tertiary)',
            color: 'var(--text-disabled)',
          },
        }}
      >
        {submitting ? 'Running...' : dataLoading ? 'Loading...' : 'Run Action'}
      </Button>
    </>
  );

  return (
    <BaseModal
      open={open}
      onClose={handleClose}
      title={sessionId ? 'Execution Logs' : 'Run Action'}
      subtitle={sessionId ? `Session: ${sessionId}` : 'Configure and execute the action'}
      actions={ModalActions}
      loading={loading && !sessionId}
      loadingText={submitting ? 'Running action...' : 'Loading data...'}
      maxWidth={sessionId ? 'md' : 'sm'}
    >
      {isSync && (
        <Box sx={{ mb: 1 }}>
          <SyncChip />
        </Box>
      )}
      {sessionId ? (
        <>
          <Typography
            role="status"
            sx={{
              mb: 1,
              fontWeight: 600,
              overflowWrap: 'anywhere',
              color: !outcome ? 'var(--text-secondary)' : outcome.ok ? '#16a34a' : '#dc2626',
            }}
          >
            {!outcome ? 'Running…' : outcome.ok ? 'Finished' : 'Failed'}
            {outcome?.error && `: ${outcome.error}`}
          </Typography>
          {outcome?.data !== undefined && (
            <Box
              component="pre"
              aria-label="Result"
              sx={{
                m: 0,
                mb: 1,
                p: 1,
                maxHeight: '220px',
                overflow: 'auto',
                fontSize: '12px',
                border: '1px solid var(--border)',
                borderRadius: 1,
                bgcolor: 'var(--bg-tertiary)',
                color: 'var(--text-primary)',
              }}
            >
              {outcome.data}
            </Box>
          )}
          <Box sx={{ height: '500px', overflow: 'hidden' }}>
            {/* The new key loads the logs again when the run has finished. */}
            <SessionDetailView
              key={outcome ? 'finished' : 'running'}
              sessionId={sessionId}
              sessionDate={sessionDate}
              pollUntilStable
            />
          </Box>
        </>
      ) : (
        <Box sx={{ marginTop: '20px' }}>
          {runActionModalData.mode === RunActionModalMode.CREATE && (
            <>
              <StyledTextField
                label="Name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={loading}
                placeholder="Enter action name"
                required
                error={!!error && !name.trim()}
              />

              <StyledTextField
                label="Description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                disabled={loading}
                placeholder="Optional description"
                multiline
                rows={2}
              />
              <QuickSearch
                label="Workflow"
                value={selectedWorkflow}
                filters={{ item_type: 'folder.workflow' }}
                disabled={loading}
                onSelect={(item) => {
                  const raw = item as Record<string, unknown>;
                  const laui = (raw._laui ?? raw.laui ?? raw.id ?? '') as string;
                  setSelectedWorkflow(laui);
                }}
                placeholder="Search workflow…"
              />
              <AutocompleteCom
                label="Project"
                value={selectedProject}
                options={projects.map((p: string) => ({ value: p, label: p }))}
                onChange={(value) => setSelectedProject(value)}
                disabled={loading}
                required={true}
                fieldType="Project"
                sx={{ mb: 2, mt: 2 }}
              />
            </>
          )}
          <QuickSearch
            label="Connection (Optional)"
            value={selectedConnection}
            filters={{ item_type: 'connection' }}
            disabled={loading}
            onSelect={(item) => {
              const raw = item as Record<string, unknown>;
              const laui = (raw._laui ?? raw.laui ?? raw.id ?? '') as string;
              setSelectedConnection(laui);
            }}
            placeholder="Search connection…"
          />
          <Box>
            <Typography>Action Variables</Typography>
            <ModalForm
              formValues={actionVariablesFormValues}
              setFormValues={setActionVariablesFormValues}
            />
          </Box>
        </Box>
      )}
    </BaseModal>
  );
}
