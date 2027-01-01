/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';

import HubOutlinedIcon from '@mui/icons-material/HubOutlined';
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Link,
  MenuItem,
  TextField,
  Typography,
} from '@mui/material';

import { useAuth } from '@/contexts/AuthContext';
import { runTask } from '@/services';
import {
  type AgentRule,
  type Connector,
  type ConnectorField,
  type GoogleTokens,
  type MicrosoftTokens,
  connectTool,
  getConnectorStatus,
  getGooglePickerConfig,
  listConnectors,
  runConnector,
  startGoogleOAuth,
  startMicrosoftOAuth,
} from '@/services/am.service';
import { getCatalogItemById, searchCatalogItems } from '@/services/catalog.service';

import { type FullItemData } from '../browse';
import ConnectionConfigDialog from './ConnectionConfigDialog';
import GoogleDrivePickerButton from './GoogleDrivePickerButton';
import OneDriveFilePickerButton from './OneDriveFilePickerButton';
import TagsInput from './TagsInput';

const BRAND = 'var(--accent)';

// OAuth fields declare a `provider` (see registry.py's render_form); this maps each to the
// backend start-endpoint + popup/postMessage source name it uses. Unknown providers fall
// back to `google` (the original, provider-less shape every existing connector still uses).
const OAUTH_PROVIDERS: Record<
  string,
  {
    label: string;
    source: string;
    start: (scopes: string[], state: string) => Promise<{ auth_url: string; state: string }>;
  }
> = {
  google: { label: 'Google', source: 'google-oauth', start: startGoogleOAuth },
  microsoft: { label: 'Microsoft', source: 'microsoft-oauth', start: startMicrosoftOAuth },
};

const SCHEDULES: { label: string; cron: string }[] = [
  { label: 'Every 5 minutes', cron: '*/5 * * * *' },
  { label: 'Every 15 minutes', cron: '*/15 * * * *' },
  { label: 'Hourly', cron: '0 * * * *' },
  { label: 'Daily (9am)', cron: '0 9 * * *' },
  { label: 'Manual only', cron: 'ADHOC' },
];

const TERMINAL = ['success', 'error', 'failed', 'cancelled', 'cost_halted'];

// A file-sync rule is picked as separate fields and saved as the "a + b" subtext.
// LeastActionInvokeAgent matches against the card's name + tags (all parts must match).
type FileRule = AgentRule & { ftype?: string; change?: string; name?: string };
const FILE_TYPES: [string, string][] = [
  ['', 'Any'],
  ['type-doc', 'Doc'],
  ['type-sheet', 'Sheet'],
  ['type-slides', 'Slides'],
  ['type-pdf', 'PDF'],
  ['type-word', 'Word'],
];
const FILE_CHANGES: [string, string][] = [
  ['', 'New or changed'],
  ['drive-new', 'New'],
  ['drive-changed', 'Changed'],
];
const fileRuleText = (r: FileRule) =>
  [r.ftype, r.change, r.name?.trim().toLowerCase()].filter(Boolean).join(' + ') || '*';

interface Props {
  open: boolean;
  onClose: () => void;
  /** team to default the sync to (the currently-selected Inbox team) */
  teamLaui?: string;
  /** fired after a connect/sync (so the feed can refresh) */
  onConnected?: () => void;
}

/** Summarize a task's last_run_output into a one-liner. */
function summarizeRun(state: string | undefined, out: unknown): string {
  const r = ((out as { result?: unknown })?.result ?? out) as
    | { created?: number; skipped?: number; total?: number; error?: string; detail?: string }
    | undefined;
  if (r && (r.created != null || r.skipped != null)) {
    return `+${r.created ?? 0} new${r.skipped ? `, ${r.skipped} already present` : ''}`;
  }
  if (r && (r.error || r.detail)) return String(r.error || r.detail);
  return state === 'success' ? 'done' : state || 'started';
}

/**
 * "Connect a tool" — pick a tool, fill a generated form (rendered from the connector
 * operator's own connection template — no AM hardcoding), then connect. Saves a normal
 * connection in <team>/Connections and a scheduled sync task in <team>/Automations;
 * the task's run log is the feedback.
 */
export default function ConnectToolDialog({ open, onClose, teamLaui, onConnected }: Props) {
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [opLaui, setOpLaui] = useState('');
  const [freq, setFreq] = useState('0 * * * *');
  const [tags, setTags] = useState<string[]>([]);
  const [team, setTeam] = useState<FullItemData | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState('');
  const [existing, setExisting] = useState<
    {
      laui: string;
      name: string;
      subtype: string;
      individual?: boolean;
      task_laui?: string;
    }[]
  >([]);
  const [reusableIndividualConnections, setReusableIndividualConnections] = useState<
    Record<string, { laui: string; name: string }>
  >({});
  const [syncing, setSyncing] = useState('');
  const [syncMsg, setSyncMsg] = useState<Record<string, string>>({});
  const [oauthInfo, setOauthInfo] = useState<Record<string, string>>({}); // field key -> connected email
  const [oauthBusy, setOauthBusy] = useState('');
  const [pickerApiKey, setPickerApiKey] = useState('');
  const [pickerError, setPickerError] = useState('');
  // after-sync agent routing (requests connectors only)
  const [agents, setAgents] = useState<{ laui: string; name: string; parent_laui?: string }[]>([]);
  const [agentRules, setAgentRules] = useState<FileRule[]>([]);
  const [agentRuleMode, setAgentRuleMode] = useState('per_email');

  const selected = useMemo(
    () => connectors.find((c) => c.operator_laui === opLaui),
    [connectors, opLaui],
  );
  const selectedSubtype = selected
    ? selected.item_type.split('.').slice(1).join('.').toLowerCase()
    : '';
  const reusableIndividualConnection =
    selected?.individual && selectedSubtype
      ? reusableIndividualConnections[selectedSubtype]
      : undefined;

  // Agents live under the selected team; only show agents belonging to this team.
  const teamAgents = useMemo(
    () => agents.filter((a) => a.parent_laui && a.parent_laui === team?.laui),
    [agents, team],
  );

  const setRule = (i: number, patch: Partial<FileRule>) =>
    setAgentRules((rs) => rs.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  const { authState } = useAuth();
  const username = authState.user?.username;
  useEffect(() => {
    if (!open) return;
    setOpLaui('');
    setValues({});
    setTags([]);
    setAgentRules([]);
    setAgentRuleMode('per_email');
    setError('');
    setDone('');
    setSyncMsg({});
    setOauthInfo({});
    setReusableIndividualConnections({});
    getGooglePickerConfig()
      .then((r) => setPickerApiKey(r.api_key || ''))
      .catch((e) =>
        setPickerError(e instanceof Error ? e.message : 'Google Picker is not configured.'),
      );

    void (async () => {
      try {
        const user_folder_laui = (
          await searchCatalogItems('folder.user', false, { filters: { name: username } })
        ).items[0].laui;
        const user_connection_folder_laui = (
          await searchCatalogItems('folder.connection', false, {
            filters: { parent_laui: user_folder_laui },
          })
        ).items[0]?.laui;
        const [connRes, teamRes, individualConnectionsRes, connsRes, agentRes] = await Promise.all([
          listConnectors(),
          getCatalogItemById(teamLaui),
          user_connection_folder_laui
            ? searchCatalogItems('connection', false, {
                filters: { parent_laui: user_connection_folder_laui },
                perPage: 200,
                projection: ['name', 'item_type'],
              })
            : { items: [] },
          searchCatalogItems('connection', false, {
            filters: { team_laui: teamLaui },
            perPage: 200,
            projection: ['name', 'item_type'],
          }),
          searchCatalogItems('agent_task', false, {
            filters: { parent_laui: teamLaui },
            perPage: 200,
            projection: ['name', 'parent_laui'],
          }),
        ]);
        setTeam(teamRes);
        const list = connRes.connectors ?? [];
        const getSubtype = (itemType?: string) => {
          if (!itemType || !itemType.includes('.')) return '';
          return itemType.split('.').slice(1).join('.').toLowerCase();
        };

        const individualConnections = (individualConnectionsRes.items ?? []) as Array<{
          laui: string;
          name: string;
          item_type?: string;
        }>;

        // Fetch the task for every user-level/individual connection in this team.
        // No task means the saved connection can be reused to create a new team task.
        const individualConnectionTasks = await Promise.all(
          individualConnections.map(async (connection) => {
            const taskRes = await searchCatalogItems('task', false, {
              filters: { team_laui: teamLaui, connection_laui: connection.laui },
              perPage: 1,
              projection: ['name', 'connection_laui'],
            });
            return { connection, task: taskRes.items?.[0] ?? null };
          }),
        );

        const teamConnections = (connsRes?.items ?? []) as Array<{
          laui: string;
          name: string;
          item_type?: string;
        }>;

        const teamConnectionSubtypes = new Set(
          teamConnections.map((connection) => getSubtype(connection.item_type)).filter(Boolean),
        );

        const individualBySubtype = new Map(
          individualConnectionTasks
            .map(
              ({ connection, task }) =>
                [getSubtype(connection.item_type), { connection, task }] as const,
            )
            .filter(([subtype]) => Boolean(subtype)),
        );

        // A connector is hidden when:
        // - it is team-scoped and that team already has the connection, or
        // - it is individual-scoped and its saved connection already has a task in this team.
        //
        // An individual connector whose connection exists but whose task does not remains
        // selectable; connect() will reuse that connection and create only the missing task.
        const filteredList = list.filter((connector: any) => {
          const subtype = getSubtype(connector.item_type);

          if (!connector.individual) {
            return !teamConnectionSubtypes.has(subtype);
          }

          const individual = individualBySubtype.get(subtype);
          return !individual?.task;
        });

        setConnectors(filteredList);

        // Keep the individual saved connections that do not yet have a task available for
        // the selected connector's form/connect flow.
        setReusableIndividualConnections(
          Object.fromEntries(
            individualConnectionTasks
              .filter(({ task }) => !task)
              .map(({ connection }) => [
                getSubtype(connection.item_type),
                { laui: connection.laui, name: connection.name },
              ])
              .filter(([subtype]) => Boolean(subtype)),
          ),
        );

        setAgents(
          (agentRes?.items ?? []) as { laui: string; name: string; parent_laui?: string }[],
        );
        // Existing connections shown in the Connected section are:
        // 1) normal/team connections, and
        // 2) individual connections that already have a task in this team.
        const connectorSubtypes = new Set(list.map((c: any) => getSubtype(c.item_type)));
        const existingTeamConnections = teamConnections
          .filter((connection) => connectorSubtypes.has(getSubtype(connection.item_type)))
          .map((connection) => ({
            laui: connection.laui,
            name: connection.name,
            subtype: getSubtype(connection.item_type),
            individual: false,
          }));

        const existingIndividualConnections = individualConnectionTasks
          .filter(
            ({ connection, task }) =>
              task && connectorSubtypes.has(getSubtype(connection.item_type)),
          )
          .map(({ connection, task }) => ({
            laui: connection.laui,
            name: connection.name,
            subtype: getSubtype(connection.item_type),
            individual: true,
            task_laui: task.laui,
          }));

        setExisting([...existingTeamConnections, ...existingIndividualConnections]);
      } catch {
        setConnectors([]);
        setTeam(null);
        setExisting([]);
        setAgents([]);
      }
    })();
  }, [open, teamLaui]);

  // seed field defaults + cadence when the tool changes
  useEffect(() => {
    if (!selected) return;
    const init: Record<string, string> = {};
    for (const f of selected.fields) init[f.key] = f.default ?? '';
    setValues(init);
    setFreq(selected.default_cron || '0 * * * *');
    setAgentRules([]);
    setAgentRuleMode('per_email');
    setDone('');
    setError('');
    setOauthInfo({});
  }, [selected, reusableIndividualConnection]);

  // First syncs mint a Google token, fetch + extract file content, then chunk/embed into
  // Qdrant — comfortably over the old 21s window for anything beyond a trivial text file.
  const pollStatus = useCallback(async (connLaui: string): Promise<string> => {
    for (let i = 0; i < 40; i++) {
      const s = await getConnectorStatus(connLaui).catch(() => null);
      if (s?.state && TERMINAL.includes(s.state)) return summarizeRun(s.state, s.last_run_output);
      await new Promise((r) => setTimeout(r, 1500));
    }
    return 'running… (see the task log)';
  }, []);

  const syncNow = useCallback(
    async (laui: string, taskLaui?: string) => {
      setSyncing(laui);
      setSyncMsg((m) => ({ ...m, [laui]: 'syncing…' }));
      try {
        if (taskLaui) await runTask({ item_laui: taskLaui, item_type: 'task' });
        else await runConnector(laui);
        const msg = await pollStatus(laui);
        setSyncMsg((m) => ({ ...m, [laui]: msg }));
        onConnected?.();
      } catch (e) {
        setSyncMsg((m) => ({ ...m, [laui]: e instanceof Error ? e.message : 'sync failed' }));
      } finally {
        setSyncing('');
      }
    },
    [onConnected, pollStatus],
  );

  const setField = (k: string, v: string) => setValues((p) => ({ ...p, [k]: v }));
  const missingRequired = !!selected?.fields.some((f) => {
    if (reusableIndividualConnection && f.destination === 'connection') return false;
    return f.required && !values[f.key]?.trim();
  });

  // OAuth field: open the provider consent popup, then store the returned tokens (as a
  // JSON blob) under the field key so the normal connect flow saves them in the connection.
  // ``field.provider`` picks which provider's start/callback pair runs — "google" (default)
  // or "microsoft" (OneDrive storage connector); both post back the same message shape.
  const startOAuth = useCallback(async (field: ConnectorField) => {
    const provider = OAUTH_PROVIDERS[field.provider ?? 'google'] ?? OAUTH_PROVIDERS.google;
    setOauthBusy(field.key);
    setError('');
    try {
      const state = Math.random().toString(36).slice(2) + Date.now().toString(36);
      const { auth_url } = await provider.start(field.scopes ?? [], state);
      const popup = window.open(auth_url, provider.source, 'width=520,height=680');
      if (!popup) {
        setError('Popup blocked — allow popups for this site and try again.');
        setOauthBusy('');
        return;
      }
      const onMessage = (ev: MessageEvent) => {
        if (ev.origin !== window.location.origin) return;
        const data = ev.data as {
          source?: string;
          ok?: boolean;
          tokens?: GoogleTokens | MicrosoftTokens;
          error?: string;
          state?: string;
        };
        if (data?.source !== provider.source || data.state !== state) return;
        window.removeEventListener('message', onMessage);
        setOauthBusy('');
        if (data.ok && data.tokens?.refresh_token) {
          setField(field.key, JSON.stringify(data.tokens));
          setOauthInfo((p) => ({ ...p, [field.key]: data.tokens?.email || 'Connected' }));
        } else {
          setError(data.error || `${provider.label} connection failed.`);
        }
      };
      window.addEventListener('message', onMessage);
    } catch (e) {
      setError(e instanceof Error ? e.message : `Could not start ${provider.label} sign-in.`);
      setOauthBusy('');
    }
  }, []);

  const connect = useCallback(async () => {
    if (!selected || !team) return;
    setError('');
    setBusy(true);
    try {
      const isFiles = selected.target === 'knowledge';
      const rules: AgentRule[] = agentRules
        .map((r) => ({
          subtext: isFiles ? fileRuleText(r) : r.subtext,
          agent_laui: r.agent_laui,
        }))
        .filter((r) => r.subtext.trim() && r.agent_laui);
      const processedValues: {
        connection: Record<string, string>;
        payload: Record<string, string>;
      } = {
        connection: {},
        payload: {},
      };

      if (selected.individual) {
        for (const [key, value] of Object.entries(values)) {
          const field = selected.fields.find((candidate) => candidate.key === key);
          if (!field) continue;

          if (field.destination === 'payload') {
            processedValues.payload[key] = value;
          } else if (!reusableIndividualConnection) {
            // Connection fields are only sent when a new individual connection is needed.
            processedValues.connection[key] = value;
          }
        }
      }

      // Special individual flow: the user-level connection already exists, but this team
      // does not have a task for it yet. Create only the task, then run that task.
      if (selected.individual && reusableIndividualConnection) {
        const workflow_laui = (
          await searchCatalogItems('folder.workflow', false, {
            filters: { parent_laui: team.laui },
          })
        ).items[0].laui;
        const taskRes = await runTask({
          operator_laui: selected.operator_laui,
          connection_laui: reusableIndividualConnection.laui,
          team_laui: team.laui || '',
          cron: freq,
          payload: processedValues.payload,
          tags,
          agent_rules: rules.length ? rules : undefined,
          agent_rule_mode: rules.length ? agentRuleMode : undefined,
          inherit: false,
          account_laui: team.account_laui,
          project_laui: team.project_laui,
          parent_laui: workflow_laui,
          name: selected.display_name + ' ' + username,
          item_type: 'task',
        });

        if (!taskRes?.item_laui) {
          setError(taskRes?.error || 'Could not create the task.');
          return;
        }

        await runTask({
          item_laui: taskRes.item_laui,
          item_type: 'task',
        });

        const cadence = SCHEDULES.find((x) => x.cron === freq)?.label ?? 'scheduled';
        const when = freq === 'ADHOC' ? 'manual only' : `auto-syncs ${cadence.toLowerCase()}`;
        setDone(`Connected ${selected.display_name} (${when}).`);
        onConnected?.();
        return;
      }

      // Existing behavior: create the connection (and task) normally.
      const res = await connectTool(
        selected.operator_laui,
        selected.individual ? processedValues : values,
        team.laui || '',
        freq,
        undefined,
        tags,
        rules.length ? rules : undefined,
        rules.length ? agentRuleMode : undefined,
        selected.individual,
      );
      if (!res.connection_laui) {
        setError('Could not save the connection.');
        return;
      }
      if (res.task_error) {
        setError(res.task_error);
        return;
      }
      const cadence = SCHEDULES.find((x) => x.cron === freq)?.label ?? 'scheduled';
      const when = freq === 'ADHOC' ? 'manual only' : `auto-syncs ${cadence.toLowerCase()}`;
      setDone(
        `Connected ${selected.display_name} (${when}). First sync: ${await pollStatus(res.connection_laui)}.`,
      );
      onConnected?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Connect failed.');
    } finally {
      setBusy(false);
    }
  }, [
    selected,
    team,
    values,
    freq,
    tags,
    agentRules,
    agentRuleMode,
    reusableIndividualConnection,
    onConnected,
    pollStatus,
  ]);

  const [connectionConfigDialogState, setConnectonConfigDialogState] = useState<any>({
    open: false,
  });
  const configureConnectionFolder = (connection_type: string) => {
    const name = connection_type.charAt(0).toUpperCase() + connection_type.slice(1);
    setConnectonConfigDialogState({ subtype: name, open: true });
  };

  return (
    <>
      <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <HubOutlinedIcon sx={{ fontSize: 20, color: BRAND }} />
          Connect a tool to {team?.name} agent team
        </DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: '0.8rem', color: 'var(--text-secondary)', mb: 2 }}>
            Pick a tool, fill in your details, and connect. New items flow into your team Inbox on a
            schedule you choose — no developer setup.
          </Typography>

          {existing.length > 0 && (
            <Box sx={{ mb: 2 }}>
              <Typography
                sx={{
                  fontSize: '0.72rem',
                  fontWeight: 700,
                  color: 'var(--text-secondary)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  mb: 0.5,
                }}
              >
                Connected
              </Typography>
              {existing.map((c) => (
                <Box
                  key={c.laui}
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 1,
                    py: 0.5,
                    borderBottom: '1px solid rgba(var(--color-text-base), 0.05)',
                  }}
                >
                  <Typography
                    sx={{
                      fontSize: '0.82rem',
                      flex: 1,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {c.name}
                  </Typography>
                  {syncMsg[c.laui] && (
                    <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)' }}>
                      {syncMsg[c.laui]}
                    </Typography>
                  )}
                  <Button
                    size="small"
                    disabled={syncing === c.laui}
                    startIcon={syncing === c.laui ? <CircularProgress size={12} /> : undefined}
                    onClick={
                      c.individual
                        ? () => void syncNow(c.laui, c.task_laui)
                        : () => void syncNow(c.laui)
                    }
                    sx={{ textTransform: 'none', color: BRAND, fontSize: '0.72rem', minWidth: 0 }}
                  >
                    Sync now
                  </Button>
                  {!c.individual && (
                    <Button
                      size="small"
                      disabled={syncing === c.laui}
                      startIcon={syncing === c.laui ? <CircularProgress size={12} /> : undefined}
                      onClick={() => configureConnectionFolder(c.subtype)}
                      sx={{ textTransform: 'none', color: BRAND, fontSize: '0.72rem', minWidth: 0 }}
                    >
                      Configure
                    </Button>
                  )}
                </Box>
              ))}
            </Box>
          )}

          <TextField
            select
            label="Tool"
            size="small"
            fullWidth
            value={opLaui}
            onChange={(e) => setOpLaui(e.target.value)}
            sx={{ mb: 2 }}
          >
            {connectors.map((c) => (
              <MenuItem key={c.operator_laui} value={c.operator_laui}>
                {c.display_name}
              </MenuItem>
            ))}
            {connectors.length === 0 && (
              <MenuItem value="" disabled>
                No connectors available
              </MenuItem>
            )}
          </TextField>

          {selected && (
            <>
              <TextField
                select
                label="How often?"
                size="small"
                fullWidth
                value={freq}
                onChange={(e) => setFreq(e.target.value)}
                sx={{ mb: 2 }}
                helperText="How often we pull new items into the Inbox"
              >
                {SCHEDULES.map((s) => (
                  <MenuItem key={s.cron} value={s.cron}>
                    {s.label}
                  </MenuItem>
                ))}
              </TextField>

              <Box sx={{ mb: 2 }}>
                <TagsInput
                  value={tags}
                  onChange={setTags}
                  label="Tags"
                  helperText="Type a tag and press Enter to add it — applied to every item this tool syncs in, browse them under the Document/Inbox Tags view."
                />
              </Box>

              {(selected.target === 'requests' || selected.target === 'knowledge') && (
                <Box
                  sx={{
                    mb: 2,
                    p: 1.5,
                    border: '1px solid rgba(var(--color-text-base), 0.08)',
                    borderRadius: 1,
                  }}
                >
                  <Typography sx={{ fontSize: '0.78rem', fontWeight: 700, mb: 0.25 }}>
                    After each sync (optional)
                  </Typography>
                  <Typography sx={{ fontSize: '0.68rem', color: 'var(--text-secondary)', mb: 1 }}>
                    {selected.target === 'knowledge'
                      ? 'Send new or changed files to an agent. Leave a field on Any / blank to not filter on it. The first sync only records what is there — rules fire from the next one. The first matching rule wins.'
                      : 'Route newly-synced items to an agent when their subject, body, or sender contains a phrase. The first matching rule wins.'}
                  </Typography>

                  {agentRules.map((r, i) => (
                    <Box key={i} sx={{ display: 'flex', gap: 1, mb: 1, alignItems: 'center' }}>
                      {selected.target === 'knowledge' ? (
                        <>
                          <TextField
                            select
                            size="small"
                            label="File type"
                            SelectProps={{ displayEmpty: true }}
                            InputLabelProps={{ shrink: true }}
                            value={r.ftype ?? ''}
                            onChange={(e) => setRule(i, { ftype: e.target.value })}
                            sx={{ minWidth: 110 }}
                          >
                            {FILE_TYPES.map(([v, l]) => (
                              <MenuItem key={v} value={v}>
                                {l}
                              </MenuItem>
                            ))}
                          </TextField>
                          <TextField
                            select
                            size="small"
                            label="When"
                            SelectProps={{ displayEmpty: true }}
                            InputLabelProps={{ shrink: true }}
                            value={r.change ?? ''}
                            onChange={(e) => setRule(i, { change: e.target.value })}
                            sx={{ minWidth: 130 }}
                          >
                            {FILE_CHANGES.map(([v, l]) => (
                              <MenuItem key={v} value={v}>
                                {l}
                              </MenuItem>
                            ))}
                          </TextField>
                          <TextField
                            size="small"
                            label="Name contains"
                            placeholder="Any name"
                            InputLabelProps={{ shrink: true }}
                            value={r.name ?? ''}
                            onChange={(e) => setRule(i, { name: e.target.value })}
                            sx={{ flex: 1 }}
                          />
                        </>
                      ) : (
                        <TextField
                          size="small"
                          label="If it contains…"
                          placeholder="invoice"
                          value={r.subtext}
                          onChange={(e) => setRule(i, { subtext: e.target.value })}
                          sx={{ flex: 1 }}
                        />
                      )}
                      <TextField
                        select
                        size="small"
                        label="Send to agent"
                        value={r.agent_laui}
                        onChange={(e) => setRule(i, { agent_laui: e.target.value })}
                        sx={{ flex: 1 }}
                      >
                        {teamAgents.map((a) => (
                          <MenuItem key={a.laui} value={a.laui}>
                            {a.name}
                          </MenuItem>
                        ))}
                        {teamAgents.length === 0 && (
                          <MenuItem value="" disabled>
                            No agents yet
                          </MenuItem>
                        )}
                      </TextField>
                      <Button
                        size="small"
                        onClick={() => setAgentRules((rs) => rs.filter((_, j) => j !== i))}
                        sx={{ textTransform: 'none', color: 'var(--text-secondary)', minWidth: 0 }}
                      >
                        Remove
                      </Button>
                    </Box>
                  ))}

                  <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 0.5 }}>
                    <Button
                      size="small"
                      onClick={() =>
                        setAgentRules((rs) => [...rs, { subtext: '', agent_laui: '' }])
                      }
                      sx={{ textTransform: 'none', color: BRAND, minWidth: 0 }}
                    >
                      + Add rule
                    </Button>
                    {agentRules.length > 0 && (
                      <TextField
                        select
                        size="small"
                        label="How"
                        value={agentRuleMode}
                        onChange={(e) => setAgentRuleMode(e.target.value)}
                        sx={{ ml: 'auto', minWidth: 200 }}
                        helperText={
                          agentRuleMode === 'batched'
                            ? 'One chat per rule (all matching items together)'
                            : 'One chat per item'
                        }
                      >
                        <MenuItem value="per_email">One chat per item</MenuItem>
                        <MenuItem value="batched">One chat per rule (batched)</MenuItem>
                      </TextField>
                    )}
                  </Box>
                </Box>
              )}
              {selected.fields
                .filter((f) => f.key !== 'type')
                .map((f) =>
                  f.type === 'oauth' ? (
                    <Box key={f.key} sx={{ mb: 2 }}>
                      <Button
                        variant={oauthInfo[f.key] ? 'outlined' : 'contained'}
                        onClick={() => void startOAuth(f)}
                        disabled={
                          oauthBusy === f.key ||
                          Boolean(reusableIndividualConnection && f.destination === 'connection')
                        }
                        startIcon={oauthBusy === f.key ? <CircularProgress size={14} /> : undefined}
                        sx={{
                          textTransform: 'none',
                          ...(oauthInfo[f.key] ? { color: BRAND, borderColor: BRAND } : {}),
                        }}
                      >
                        {reusableIndividualConnection && f.destination === 'connection'
                          ? `Connected: ${reusableIndividualConnection.name}`
                          : oauthInfo[f.key]
                            ? `Connected: ${oauthInfo[f.key]} · Reconnect`
                            : `Connect with ${OAUTH_PROVIDERS[f.provider ?? 'google']?.label ?? f.label}${f.required ? ' *' : ''}`}
                      </Button>
                      {f.help && (
                        <Typography
                          sx={{
                            fontSize: '0.68rem',
                            color: 'var(--text-secondary)',
                            mt: 0.5,
                            ml: 0.25,
                          }}
                        >
                          {f.help}
                        </Typography>
                      )}
                    </Box>
                  ) : f.type === 'drive_picker' ? (
                    pickerError ? (
                      <Typography key={f.key} sx={{ fontSize: '0.75rem', color: '#dc2626', mb: 2 }}>
                        {pickerError}
                      </Typography>
                    ) : (
                      (() => {
                        const authField = f.auth_field || 'google_auth';
                        let accessToken = '';
                        try {
                          accessToken =
                            (JSON.parse(values[authField] || '{}') as GoogleTokens).access_token ||
                            '';
                        } catch {
                          /* not connected yet */
                        }
                        return (
                          <GoogleDrivePickerButton
                            key={f.key}
                            accessToken={accessToken}
                            apiKey={pickerApiKey}
                            value={values[f.key] ?? ''}
                            onChange={(v) => setField(f.key, v)}
                            disabled={
                              Boolean(
                                reusableIndividualConnection && f.destination === 'connection',
                              ) ||
                              !accessToken ||
                              !pickerApiKey
                            }
                            required={f.required}
                          />
                        );
                      })()
                    )
                  ) : f.type === 'onedrive_picker' ? (
                    (() => {
                      const authField = f.auth_field || 'microsoft_auth';
                      let refreshToken = '';
                      try {
                        refreshToken =
                          (JSON.parse(values[authField] || '{}') as MicrosoftTokens)
                            .refresh_token || '';
                      } catch {
                        /* not connected yet */
                      }
                      return (
                        <OneDriveFilePickerButton
                          key={f.key}
                          refreshToken={refreshToken}
                          value={values[f.key] ?? ''}
                          onChange={(v) => setField(f.key, v)}
                          disabled={
                            Boolean(
                              reusableIndividualConnection && f.destination === 'connection',
                            ) || !refreshToken
                          }
                          required={f.required}
                        />
                      );
                    })()
                  ) : f.type === 'select' ? (
                    <Box key={f.key} sx={{ mb: 2 }}>
                      <TextField
                        select
                        label={f.label + (f.required ? ' *' : '')}
                        size="small"
                        fullWidth
                        value={values[f.key] ?? ''}
                        onChange={(e) => setField(f.key, e.target.value)}
                      >
                        {(f.options ?? []).map((o) => (
                          <MenuItem key={o} value={o}>
                            {o}
                          </MenuItem>
                        ))}
                      </TextField>
                    </Box>
                  ) : (
                    <Box key={f.key} sx={{ mb: 2 }}>
                      <TextField
                        label={f.label + (f.required ? ' *' : '')}
                        size="small"
                        fullWidth
                        type={f.type === 'password' ? 'password' : 'text'}
                        placeholder={f.placeholder}
                        value={
                          reusableIndividualConnection && f.destination === 'connection'
                            ? 'filled from connection'
                            : values[f.key]
                        }
                        onChange={(e) => setField(f.key, e.target.value)}
                        disabled={reusableIndividualConnection && f.destination === 'connection'}
                      />
                      {(f.help || f.help_url) && (
                        <Typography
                          sx={{
                            fontSize: '0.68rem',
                            color: 'var(--text-secondary)',
                            mt: 0.5,
                            ml: 0.25,
                          }}
                        >
                          {f.help}
                          {f.help_url && (
                            <>
                              {' '}
                              <Link
                                href={f.help_url}
                                target="_blank"
                                rel="noopener"
                                sx={{ color: BRAND }}
                              >
                                Get it here ↗
                              </Link>
                            </>
                          )}
                        </Typography>
                      )}
                    </Box>
                  ),
                )}
            </>
          )}

          {error && (
            <Typography sx={{ fontSize: '0.8rem', color: '#dc2626', mt: 1 }}>{error}</Typography>
          )}
          {done && (
            <Typography sx={{ fontSize: '0.8rem', color: '#16a34a', mt: 1 }}>{done}</Typography>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose} sx={{ textTransform: 'none' }}>
            {done ? 'Close' : 'Cancel'}
          </Button>
          {selected && !done && (
            <Button
              variant="contained"
              onClick={() => void connect()}
              disabled={busy || missingRequired || !team}
              startIcon={busy ? <CircularProgress size={14} /> : undefined}
              sx={{ textTransform: 'none' }}
            >
              {busy ? 'Connecting…' : 'Connect'}
            </Button>
          )}
        </DialogActions>
      </Dialog>
      <ConnectionConfigDialog
        open={connectionConfigDialogState.open}
        onClose={() => setConnectonConfigDialogState({ open: false })}
        teamLaui={teamLaui}
        connectionSubtype={connectionConfigDialogState.subtype}
      />
    </>
  );
}
