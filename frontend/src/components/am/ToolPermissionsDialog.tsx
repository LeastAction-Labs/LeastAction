/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useMemo, useRef, useState } from 'react';

import AddIcon from '@mui/icons-material/Add';
import {
  Autocomplete,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  Switch,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';

import {
  type AvailableTool,
  type ToolGrant,
  getAgentTaskConfig,
  listAvailableTools,
  listSubagents,
  updateAgentTaskConfig,
} from '@/services/am.service';

import CreateSubagentDialog from './CreateSubagentDialog';

interface Props {
  agentTaskLaui: string;
  agentName?: string;
  open: boolean;
  onClose: () => void;
}

/**
 * Per-agent configuration: which tools it may call (an explicit allowlist —
 * anything unchecked is never even offered to the model, not merely refused),
 * which of those calls hard-pause for human approval, and which other agents
 * it may delegate to as subagents. Switching "Use an explicit allowlist" off
 * restores the legacy behaviour (every available tool, no gating).
 */
export default function ToolPermissionsDialog({ agentTaskLaui, agentName, open, onClose }: Props) {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [engine, setEngine] = useState<'legacy' | 'deep'>('legacy');
  const [automationMode, setAutomationMode] = useState<'automatic' | 'manual_confirmation'>(
    'manual_confirmation',
  );
  const [useAllowlist, setUseAllowlist] = useState(false);
  const [grants, setGrants] = useState<ToolGrant[]>([]);
  const [availableTools, setAvailableTools] = useState<AvailableTool[]>([]);
  const [subagentLauis, setSubagentLauis] = useState<string[]>([]);
  const [agentOptions, setAgentOptions] = useState<{ laui: string; name: string }[]>([]);
  const [createOpen, setCreateOpen] = useState(false);
  // Run limits ('' = unset → backend default applies).
  const [maxTurns, setMaxTurns] = useState<string>('');
  const [maxToolCalls, setMaxToolCalls] = useState<string>('');
  const [toolTimeout, setToolTimeout] = useState<string>('');
  const [costCeiling, setCostCeiling] = useState<string>('');
  // The agent's own location + connection, so a new subagent is created in the
  // same team with the same LLM by default.
  const [loc, setLoc] = useState<{
    parent_laui?: string;
    project_laui?: string;
    account_laui?: string;
    connection_laui?: string;
  }>({});
  // Last-known full grant per tool name, so un-checking then re-checking a
  // tool restores its interrupt_when/param_constraints instead of dropping them.
  const knownGrants = useRef<Record<string, ToolGrant>>({});

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    void Promise.all([getAgentTaskConfig(agentTaskLaui), listAvailableTools(), listSubagents()])
      .then(([cfg, tools, subagents]) => {
        setEngine(cfg.engine === 'deep' ? 'deep' : 'legacy');
        setAutomationMode(
          cfg.automation_mode === 'automatic' ? 'automatic' : 'manual_confirmation',
        );
        setUseAllowlist(!!cfg.tool_allowlist);
        setGrants(cfg.tool_allowlist ?? []);
        knownGrants.current = Object.fromEntries(
          (cfg.tool_allowlist ?? []).map((g) => [g.name, g]),
        );
        setSubagentLauis((cfg.subagents ?? []).map((s) => s.laui));
        setMaxTurns(cfg.max_turns != null ? String(cfg.max_turns) : '');
        setMaxToolCalls(cfg.max_tool_calls != null ? String(cfg.max_tool_calls) : '');
        setToolTimeout(cfg.tool_timeout_seconds != null ? String(cfg.tool_timeout_seconds) : '');
        setCostCeiling(
          cfg.cost_ceiling_thread_usd != null ? String(cfg.cost_ceiling_thread_usd) : '',
        );
        setAvailableTools(tools);
        setAgentOptions(subagents);
        setLoc({
          parent_laui: cfg.parent_laui,
          project_laui: cfg.project_laui,
          account_laui: cfg.account_laui,
          connection_laui: cfg.connection_laui,
        });
      })
      .finally(() => setLoading(false));
  }, [open, agentTaskLaui]);

  // Keep the last-known grant for every tool currently in the allowlist, so a
  // later re-check (after an un-check) restores the richest version we've seen.
  useEffect(() => {
    for (const g of grants) knownGrants.current[g.name] = g;
  }, [grants]);

  const grantFor = (name: string): ToolGrant =>
    grants.find((g) => g.name === name) ?? { name, requires_approval: false };

  const toggleTool = (name: string, included: boolean) => {
    setGrants((prev) => {
      if (included) {
        // Restore the tool's full grant (preserving any interrupt_when /
        // param_constraints seeded on it, e.g. the Gmail send-only gate)
        // rather than rebuilding a bare grant that would silently disarm it.
        const known = knownGrants.current[name];
        return [...prev, known ?? { name, requires_approval: false }];
      }
      return prev.filter((g) => g.name !== name);
    });
  };

  const toggleApproval = (name: string, requiresApproval: boolean) => {
    setGrants((prev) =>
      prev.map((g) => (g.name === name ? { ...g, requires_approval: requiresApproval } : g)),
    );
  };

  const mcpTools = useMemo(
    () => availableTools.filter((t) => t.source === 'mcp'),
    [availableTools],
  );
  const builtinTools = useMemo(
    () => availableTools.filter((t) => t.source === 'builtin'),
    [availableTools],
  );

  const num = (s: string): number | undefined => {
    const n = Number(s);
    return s.trim() !== '' && Number.isFinite(n) && n > 0 ? n : undefined;
  };

  const save = async () => {
    setSaving(true);
    try {
      await updateAgentTaskConfig(agentTaskLaui, {
        engine,
        automation_mode: automationMode,
        tool_allowlist: useAllowlist ? grants : null,
        subagents: subagentLauis.map((laui) => ({ laui })),
        max_turns: num(maxTurns),
        max_tool_calls: num(maxToolCalls),
        tool_timeout_seconds: num(toolTimeout),
        cost_ceiling_thread_usd: num(costCeiling),
      });
      onClose();
    } finally {
      setSaving(false);
    }
  };

  const renderToolRow = (t: AvailableTool) => {
    const grant = grantFor(t.name);
    const included = grants.some((g) => g.name === t.name);
    // Surface a seeded per-call gate so it isn't invisible ("hardcoded"):
    // interrupt_when pauses only matching calls for approval; param_constraints
    // hard-restrict which calls are even allowed (e.g. run_action → one action).
    const gate = grant.interrupt_when
      ? { label: 'approval gate', detail: JSON.stringify(grant.interrupt_when), color: '#d97706' }
      : grant.param_constraints
        ? { label: 'restricted', detail: JSON.stringify(grant.param_constraints), color: '#7c3aed' }
        : null;
    return (
      <Box
        key={t.name}
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 1,
          py: 0.5,
          borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.06))',
        }}
      >
        <Checkbox
          size="small"
          checked={included}
          disabled={!useAllowlist}
          onChange={(e) => toggleTool(t.name, e.target.checked)}
        />
        <Tooltip title={t.description ?? ''}>
          <Typography sx={{ fontSize: '0.8rem', fontFamily: 'var(--font-mono)' }}>
            {t.name}
          </Typography>
        </Tooltip>
        {gate && (
          <Tooltip title={gate.detail}>
            <Chip
              label={gate.label}
              size="small"
              sx={{
                height: 18,
                fontSize: '0.62rem',
                fontWeight: 600,
                color: '#fff',
                bgcolor: gate.color,
              }}
            />
          </Tooltip>
        )}
        <Box sx={{ flex: 1 }} />
        <FormControlLabel
          control={
            <Checkbox
              size="small"
              checked={grant.requires_approval}
              disabled={!useAllowlist || !included}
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
      <DialogTitle sx={{ fontSize: '1rem', fontWeight: 700 }}>
        Tool permissions — {agentName ?? agentTaskLaui}
      </DialogTitle>
      <DialogContent dividers sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
            <CircularProgress size={24} />
          </Box>
        ) : (
          <>
            <FormControlLabel
              control={
                <Switch
                  checked={engine === 'deep'}
                  onChange={(e) => setEngine(e.target.checked ? 'deep' : 'legacy')}
                />
              }
              label={
                <Box>
                  <Typography sx={{ fontSize: '0.82rem', fontWeight: 600 }}>Deep engine</Typography>
                  <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)' }}>
                    Planning (write_todos), subagent delegation, and hard approval gates. Off = the
                    original single-pass agent.
                  </Typography>
                </Box>
              }
            />

            <Divider />

            <Box>
              <Typography sx={{ fontSize: '0.85rem', fontWeight: 700, mb: 0.25 }}>
                External actions
              </Typography>
              <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)', mb: 0.75 }}>
                How this agent runs actions that touch an external service (GitHub, Jira, Gmail,
                Drive, Slack, …).
              </Typography>
              <FormControlLabel
                control={
                  <Switch
                    checked={automationMode === 'manual_confirmation'}
                    onChange={(e) =>
                      setAutomationMode(e.target.checked ? 'manual_confirmation' : 'automatic')
                    }
                  />
                }
                label={
                  <Typography sx={{ fontSize: '0.8rem' }}>
                    {automationMode === 'manual_confirmation'
                      ? 'Require my approval — each external action is queued for you to approve or decline before it runs.'
                      : 'Run automatically — external actions execute without asking.'}
                  </Typography>
                }
              />
            </Box>

            <Divider />

            <Box>
              <Box sx={{ display: 'flex', alignItems: 'center', mb: 0.5 }}>
                <Typography sx={{ fontSize: '0.85rem', fontWeight: 700, flex: 1 }}>
                  Delegates to
                </Typography>
                <Button
                  size="small"
                  startIcon={<AddIcon sx={{ fontSize: 16 }} />}
                  onClick={() => setCreateOpen(true)}
                >
                  New subagent
                </Button>
              </Box>
              <Autocomplete
                multiple
                size="small"
                options={agentOptions}
                getOptionLabel={(o) => o.name}
                // Derive the chips from what's actually configured, not from the
                // options list: an attached delegate whose item can't be resolved
                // must still show (as its laui) rather than silently disappear.
                value={subagentLauis.map(
                  (laui) => agentOptions.find((o) => o.laui === laui) ?? { laui, name: laui },
                )}
                isOptionEqualToValue={(o, v) => o.laui === v.laui}
                onChange={(_e, val) => setSubagentLauis(val.map((v) => v.laui))}
                renderInput={(params) => (
                  <TextField {...params} placeholder="Pick subagents this agent may delegate to…" />
                )}
                renderTags={(value, getTagProps) =>
                  value.map((option, index) => (
                    <Chip
                      label={option.name}
                      size="small"
                      {...getTagProps({ index })}
                      key={option.laui}
                    />
                  ))
                }
              />
              <Typography sx={{ fontSize: '0.68rem', color: 'var(--text-secondary)', mt: 0.4 }}>
                Only used when the deep engine is on. Each subagent runs with its own skills/tools.
              </Typography>
            </Box>
            <CreateSubagentDialog
              parentLaui={loc.parent_laui ?? ''}
              projectLaui={loc.project_laui}
              accountLaui={loc.account_laui}
              connectionLaui={loc.connection_laui}
              availableTools={availableTools}
              open={createOpen}
              onClose={() => setCreateOpen(false)}
              onCreated={(c) => {
                // add to the picker options and select it immediately; the
                // attach persists when the user saves this dialog.
                setAgentOptions((prev) =>
                  prev.some((o) => o.laui === c.laui) ? prev : [...prev, c],
                );
                setSubagentLauis((prev) => (prev.includes(c.laui) ? prev : [...prev, c.laui]));
                if (engine !== 'deep') setEngine('deep'); // delegation needs the deep engine
              }}
            />

            <Divider />

            <Box>
              <Typography sx={{ fontSize: '0.85rem', fontWeight: 700, mb: 0.25 }}>
                Run limits
              </Typography>
              <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)', mb: 1 }}>
                When a limit is hit the agent finishes gracefully with what it has — nothing errors
                out. Subagents get their own tool-call budget (set on the subagent itself). Blank =
                default.
              </Typography>
              <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                <TextField
                  size="small"
                  type="number"
                  label="Max tool calls"
                  value={maxToolCalls}
                  onChange={(e) => setMaxToolCalls(e.target.value)}
                  placeholder="100"
                  sx={{ width: 130 }}
                  inputProps={{ min: 1 }}
                />
                <TextField
                  size="small"
                  type="number"
                  label="Max turns"
                  value={maxTurns}
                  onChange={(e) => setMaxTurns(e.target.value)}
                  placeholder="50"
                  sx={{ width: 110 }}
                  inputProps={{ min: 1 }}
                />
                <TextField
                  size="small"
                  type="number"
                  label="Tool timeout (s)"
                  value={toolTimeout}
                  onChange={(e) => setToolTimeout(e.target.value)}
                  placeholder="120"
                  sx={{ width: 130 }}
                  inputProps={{ min: 1 }}
                />
                <TextField
                  size="small"
                  type="number"
                  label="Cost ceiling ($)"
                  value={costCeiling}
                  onChange={(e) => setCostCeiling(e.target.value)}
                  placeholder="none"
                  sx={{ width: 130 }}
                  inputProps={{ min: 0, step: 0.5 }}
                />
              </Box>
            </Box>

            <Divider />

            <FormControlLabel
              control={
                <Switch
                  checked={useAllowlist}
                  onChange={(e) => setUseAllowlist(e.target.checked)}
                />
              }
              label={
                <Box>
                  <Typography sx={{ fontSize: '0.82rem', fontWeight: 600 }}>
                    Restrict tools
                  </Typography>
                  <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)' }}>
                    Off = every tool you have access to is available (today's default). On = only
                    the checked tools are ever offered to the model.
                  </Typography>
                </Box>
              }
            />

            {mcpTools.length > 0 && (
              <Box>
                <Typography
                  sx={{
                    fontSize: '0.72rem',
                    fontWeight: 700,
                    color: 'var(--text-secondary)',
                    mb: 0.25,
                  }}
                >
                  YOUR TOOLS
                </Typography>
                {mcpTools.map(renderToolRow)}
              </Box>
            )}
            {builtinTools.length > 0 && (
              <Box>
                <Typography
                  sx={{
                    fontSize: '0.72rem',
                    fontWeight: 700,
                    color: 'var(--text-secondary)',
                    mt: 1,
                    mb: 0.25,
                  }}
                >
                  BUILT-IN
                </Typography>
                {builtinTools.map(renderToolRow)}
              </Box>
            )}
          </>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={loading || saving} onClick={() => void save()}>
          Save
        </Button>
      </DialogActions>
    </Dialog>
  );
}
