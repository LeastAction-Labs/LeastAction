/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useMemo, useState } from 'react';

import {
  Box,
  Button,
  Checkbox,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';

import { type AvailableTool, type ToolGrant, createSubagent } from '@/services/am.service';

interface Props {
  /** Where the new `subagent` item is created (the parent agent's team), so it
   *  lives alongside its siblings and can be attached to any agent. */
  parentLaui: string;
  projectLaui?: string;
  accountLaui?: string;
  /** Default LLM connection for the subagent (the parent agent's), overridable. */
  connectionLaui?: string;
  availableTools: AvailableTool[];
  open: boolean;
  onClose: () => void;
  onCreated: (created: { laui: string; name: string }) => void;
}

/**
 * Create a brand-new subagent entirely from the UI: a name, a one-line
 * description (what the lead sees when deciding to delegate), its instructions
 * (its system prompt / role), and the tools it may use — each optionally
 * approval-gated. On save it's created under the parent's team and handed back
 * to the caller to attach as a delegate.
 */
export default function CreateSubagentDialog({
  parentLaui,
  projectLaui,
  accountLaui,
  connectionLaui,
  availableTools,
  open,
  onClose,
  onCreated,
}: Props) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [instructions, setInstructions] = useState('');
  const [maxToolCalls, setMaxToolCalls] = useState('30');
  const [grants, setGrants] = useState<ToolGrant[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const mcpTools = useMemo(
    () => availableTools.filter((t) => t.source === 'mcp'),
    [availableTools],
  );
  const builtinTools = useMemo(
    () => availableTools.filter((t) => t.source === 'builtin'),
    [availableTools],
  );

  const included = (n: string) => grants.some((g) => g.name === n);
  const grantFor = (n: string) => grants.find((g) => g.name === n);

  const toggleTool = (n: string, on: boolean) =>
    setGrants((prev) =>
      on ? [...prev, { name: n, requires_approval: false }] : prev.filter((g) => g.name !== n),
    );
  const toggleApproval = (n: string, on: boolean) =>
    setGrants((prev) => prev.map((g) => (g.name === n ? { ...g, requires_approval: on } : g)));

  const reset = () => {
    setName('');
    setDescription('');
    setInstructions('');
    setMaxToolCalls('30');
    setGrants([]);
    setError(null);
  };

  const save = async () => {
    if (!name.trim()) {
      setError('Name is required.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const created = await createSubagent({
        name: name.trim(),
        description: description.trim(),
        content: instructions.trim(),
        // no tools checked → null means "all tools" (default); an empty list
        // would mean "no tools", which is rarely intended here.
        tool_allowlist: grants.length ? grants : null,
        max_tool_calls:
          Number.isFinite(Number(maxToolCalls)) && Number(maxToolCalls) > 0
            ? Number(maxToolCalls)
            : undefined,
        connection_laui: connectionLaui,
        parent_laui: parentLaui,
        project_laui: projectLaui,
        account_laui: accountLaui,
      });
      onCreated(created);
      reset();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create subagent.');
    } finally {
      setSaving(false);
    }
  };

  const renderToolRow = (t: AvailableTool) => {
    const g = grantFor(t.name);
    return (
      <Box
        key={t.name}
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 1,
          py: 0.4,
          borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
        }}
      >
        <Checkbox
          size="small"
          checked={included(t.name)}
          onChange={(e) => toggleTool(t.name, e.target.checked)}
        />
        <Tooltip title={t.description ?? ''}>
          <Typography sx={{ fontSize: '0.8rem', fontFamily: 'var(--font-mono)', flex: 1 }}>
            {t.name}
          </Typography>
        </Tooltip>
        <FormControlLabel
          control={
            <Checkbox
              size="small"
              checked={!!g?.requires_approval}
              disabled={!included(t.name)}
              onChange={(e) => toggleApproval(t.name, e.target.checked)}
            />
          }
          label={<Typography sx={{ fontSize: '0.7rem' }}>requires approval</Typography>}
        />
      </Box>
    );
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ fontSize: '1rem', fontWeight: 700 }}>New subagent</DialogTitle>
      <DialogContent dividers sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
        <TextField
          size="small"
          label="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Email Fact Checker"
          fullWidth
        />
        <TextField
          size="small"
          label="Description (what the lead sees when deciding to delegate)"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Verifies claims in a draft and reports issues — delegate target only."
          fullWidth
        />
        <TextField
          size="small"
          label="Instructions (its role / system prompt)"
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
          placeholder="You verify claims in a drafted reply against the wiki and report inaccuracies. You never draft or send — only report findings back to the lead."
          fullWidth
          multiline
          minRows={4}
        />
        <TextField
          size="small"
          type="number"
          label="Max tool calls per delegation"
          value={maxToolCalls}
          onChange={(e) => setMaxToolCalls(e.target.value)}
          helperText="The subagent is told its budget up front and finishes gracefully with what it has when it runs out."
          sx={{ width: 260 }}
          inputProps={{ min: 1 }}
        />

        <Box>
          <Typography sx={{ fontSize: '0.8rem', fontWeight: 700, mb: 0.25 }}>Tools</Typography>
          <Typography sx={{ fontSize: '0.68rem', color: 'var(--text-secondary)', mb: 0.5 }}>
            Check the tools this subagent may use. Leave all unchecked to give it every tool
            (default). Mark a tool "requires approval" to hard-pause its calls for a human.
          </Typography>
          {mcpTools.length > 0 && (
            <Box>
              <Typography
                sx={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-secondary)' }}
              >
                YOUR TOOLS
              </Typography>
              {mcpTools.map(renderToolRow)}
            </Box>
          )}
          {builtinTools.length > 0 && (
            <Box>
              <Typography
                sx={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-secondary)', mt: 1 }}
              >
                BUILT-IN
              </Typography>
              {builtinTools.map(renderToolRow)}
            </Box>
          )}
        </Box>

        {error && <Typography sx={{ fontSize: '0.75rem', color: '#dc2626' }}>{error}</Typography>}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={saving || !name.trim()}
          startIcon={saving ? <CircularProgress size={14} /> : undefined}
          onClick={() => void save()}
        >
          Create & attach
        </Button>
      </DialogActions>
    </Dialog>
  );
}
