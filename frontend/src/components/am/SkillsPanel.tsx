/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useState } from 'react';

import AddIcon from '@mui/icons-material/Add';
import CloseIcon from '@mui/icons-material/Close';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Box,
  Button,
  Chip,
  CircularProgress,
  Drawer,
  IconButton,
  MenuItem,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';

import EmptyState from '@/components/ui/EmptyState';
import {
  createCatalogItem,
  getCatalogItemById,
  getChildCatalogNodesByType,
} from '@/services/catalog.service';

interface Refinement {
  laui: string;
  name?: string;
  diff_summary?: string;
  rationale?: string;
  section_from?: string;
  section_to?: string;
  state?: string;
}

/** Apply a sectional from→to diff to a skill body (empty `from` = append).
 *  `override` is the reviewer's edited wording — a proposal is usually close but
 *  not exactly right, and "approve it as-is or lose it" is how people stop
 *  reviewing at all. */
function applyDiff(content: string, ref: Refinement, override?: string): string {
  const from = ref.section_from || '';
  const to = (override ?? ref.section_to) || '';
  if (!from) return `${content.replace(/\s*$/, '')}\n${to}`;
  return content.includes(from)
    ? content.replace(from, to)
    : `${content.replace(/\s*$/, '')}\n${to}`;
}
function reverseDiff(content: string, ref: Refinement): string {
  const from = ref.section_from || '';
  const to = ref.section_to || '';
  if (!from) return content.replace(`\n${to}`, '').replace(to, '');
  return content.includes(to) ? content.replace(to, from) : content;
}

const MODES = [
  { value: 'locked', label: 'Locked — human only' },
  { value: 'suggest', label: 'Suggest — needs approval' },
  { value: 'auto', label: 'Auto-apply (recorded)' },
  { value: 'auto_silent', label: 'Auto-apply (silent)' },
];
const MODE_COLOR: Record<string, string> = {
  locked: '#6b7280',
  suggest: '#2563eb',
  auto: '#16a34a',
  auto_silent: '#16a34a',
};

interface Props {
  open: boolean;
  agentTaskLaui: string;
  agentName?: string;
  onClose: () => void;
}

/**
 * Agent skills surface (frontend story §2.7 / design §3.6). The agent's
 * "knowledge base": role, team, infra, project docs. The human curates them
 * (edit / add / remove / set learning mode); the agent proposes refinements a
 * human approves. Approve applies the proposed content to the real skill item.
 */
export default function SkillsPanel({ open, agentTaskLaui, agentName, onClose }: Props) {
  const [agent, setAgent] = useState<any>(null);
  const [skills, setSkills] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [refs, setRefs] = useState<Record<string, Refinement[]>>({});
  // Reviewer's edited wording per pending refinement, keyed by its laui. Absent
  // means "as proposed" — so opening the editor and closing it changes nothing.
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [drafts, setDrafts] = useState<Record<string, { content: string; mode: string }>>({});
  const [savingLaui, setSavingLaui] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const a = (await getCatalogItemById(agentTaskLaui)) as any;
      setAgent(a);
      const lauis: string[] = [];
      if (a?.skill_laui) lauis.push(String(a.skill_laui));
      for (const sl of (a?.skill_lauis ?? []) as string[]) {
        if (sl && !lauis.includes(String(sl))) lauis.push(String(sl));
      }
      const items = await Promise.all(lauis.map((l) => getCatalogItemById(l).catch(() => null)));
      const got = items.filter(Boolean) as any[];
      setSkills(got);
      setDrafts(
        Object.fromEntries(
          got.map((s) => [
            s.laui,
            { content: s.content ?? '', mode: s.learning_mode ?? 'suggest' },
          ]),
        ),
      );
    } finally {
      setLoading(false);
    }
  }, [agentTaskLaui]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const isPrimary = (laui: string) =>
    agent?.skill_laui && String(agent.skill_laui) === String(laui);

  const loadRefs = useCallback(async (skillLaui: string) => {
    try {
      const res = await getChildCatalogNodesByType(
        skillLaui,
        'skill_refinement',
        'view',
        false,
        1,
        50,
      );
      const lauis = (res.items ?? []).map((n: any) => n.item.laui);
      const full = await Promise.all(
        lauis.map((l: string) => getCatalogItemById(l).catch(() => null)),
      );
      setRefs((p) => ({ ...p, [skillLaui]: full.filter(Boolean) as Refinement[] }));
    } catch {
      setRefs((p) => ({ ...p, [skillLaui]: [] }));
    }
  }, []);

  const saveSkill = useCallback(
    async (skill: any) => {
      const draft = drafts[skill.laui];
      if (!draft) return;
      setSavingLaui(skill.laui);
      try {
        await createCatalogItem({ ...skill, content: draft.content, learning_mode: draft.mode });
        await load();
      } finally {
        setSavingLaui(null);
      }
    },
    [drafts, load],
  );

  const removeSkill = useCallback(
    async (skillLaui: string) => {
      if (!agent) return;
      const next = ((agent.skill_lauis ?? []) as string[]).filter(
        (l) => String(l) !== String(skillLaui),
      );
      await createCatalogItem({ ...agent, skill_lauis: next });
      await load();
    },
    [agent, load],
  );

  const addSkill = useCallback(async () => {
    if (!agent || !newName.trim()) return;
    setAdding(false);
    const res: any = await createCatalogItem({
      item_type: 'skill',
      name: newName.trim(),
      // skills must live in a folder (server enforces folder-parent) — create it in
      // the agent's own folder, then reference it from the agent via skill_lauis.
      parent_laui: agent.parent_laui,
      project_laui: agent.project_laui,
      account_laui: agent.account_laui,
      content: `# ${newName.trim()}\n\n`,
      learning_mode: 'suggest',
    });
    const newLaui = res?.item_laui ?? res?.laui;
    if (newLaui) {
      const next = [...((agent.skill_lauis ?? []) as string[]), newLaui];
      await createCatalogItem({ ...agent, skill_lauis: next });
    }
    setNewName('');
    await load();
  }, [agent, newName, load]);

  const onApprove = useCallback(
    async (skill: any, ref: Refinement, override?: string) => {
      // apply the sectional from→to to the real skill (proven upsert), then mark applied
      const to = (override ?? ref.section_to ?? '').trim();
      await createCatalogItem({ ...skill, content: applyDiff(skill.content ?? '', ref, to) });
      const full = (await getCatalogItemById(ref.laui).catch(() => null)) as any;
      // Record what was ACTUALLY applied, not what was proposed — otherwise the
      // history says the agent learned one thing while the skill says another,
      // and a later rollback would try to remove text that was never added.
      if (full) await createCatalogItem({ ...full, section_to: to, state: 'applied' });
      setEdits((prev) => {
        const next = { ...prev };
        delete next[ref.laui];
        return next;
      });
      await load();
      await loadRefs(skill.laui);
    },
    [load, loadRefs],
  );

  const onReject = useCallback(
    async (skillLaui: string, ref: Refinement) => {
      const full = (await getCatalogItemById(ref.laui).catch(() => null)) as any;
      if (full) await createCatalogItem({ ...full, state: 'rejected' });
      await loadRefs(skillLaui);
    },
    [loadRefs],
  );

  const onRollback = useCallback(
    async (skill: any, ref: Refinement) => {
      await createCatalogItem({ ...skill, content: reverseDiff(skill.content ?? '', ref) });
      const full = (await getCatalogItemById(ref.laui).catch(() => null)) as any;
      if (full) await createCatalogItem({ ...full, state: 'rolled_back' });
      await load();
      await loadRefs(skill.laui);
    },
    [load, loadRefs],
  );

  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      slotProps={{ paper: { sx: { width: 520, maxWidth: '92vw' } } }}
    >
      <Box
        sx={{
          p: 2,
          display: 'flex',
          alignItems: 'center',
          gap: 1,
          borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
        }}
      >
        <Typography sx={{ fontWeight: 700, fontSize: '0.95rem', flex: 1 }}>
          Skills · {agentName ?? 'Agent'}
        </Typography>
        <Tooltip title="Add skill">
          <IconButton size="small" onClick={() => setAdding((v) => !v)}>
            <AddIcon sx={{ fontSize: 20 }} />
          </IconButton>
        </Tooltip>
        <IconButton size="small" onClick={onClose}>
          <CloseIcon sx={{ fontSize: 20 }} />
        </IconButton>
      </Box>

      {adding && (
        <Box
          sx={{
            p: 2,
            display: 'flex',
            gap: 1,
            borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
          }}
        >
          <TextField
            size="small"
            fullWidth
            autoFocus
            placeholder="New skill name (e.g. Productx — Data Contract)"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && void addSkill()}
          />
          <Button variant="contained" onClick={() => void addSkill()} disabled={!newName.trim()}>
            Create
          </Button>
        </Box>
      )}

      <Box sx={{ flex: 1, overflow: 'auto', p: 1.5 }}>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
            <CircularProgress size={22} />
          </Box>
        ) : skills.length === 0 ? (
          <EmptyState
            message="No skills yet"
            hint="Add the agent's role, team, infra, and project docs."
          />
        ) : (
          skills.map((skill) => {
            const draft = drafts[skill.laui] ?? {
              content: skill.content ?? '',
              mode: skill.learning_mode ?? 'suggest',
            };
            const allRefs = refs[skill.laui] ?? [];
            const pending = allRefs.filter((r) => (r.state ?? 'pending') === 'pending');
            const applied = allRefs.filter((r) => r.state === 'applied');
            return (
              <Accordion
                key={skill.laui}
                disableGutters
                onChange={(_, expanded) => expanded && void loadRefs(skill.laui)}
                sx={{
                  mb: 1,
                  '&:before': { display: 'none' },
                  border: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
                  borderRadius: 1,
                }}
              >
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, width: '100%', pr: 1 }}>
                    <Typography sx={{ fontSize: '0.86rem', fontWeight: 600, flex: 1 }} noWrap>
                      {skill.name}
                    </Typography>
                    <Chip
                      label={draft.mode}
                      size="small"
                      sx={{
                        height: 18,
                        fontSize: '0.62rem',
                        color: '#fff',
                        bgcolor: MODE_COLOR[draft.mode] ?? '#6b7280',
                      }}
                    />
                    {pending.length > 0 && (
                      <Chip
                        label={`${pending.length} proposed`}
                        size="small"
                        color="warning"
                        sx={{ height: 18, fontSize: '0.62rem' }}
                      />
                    )}
                  </Box>
                </AccordionSummary>
                <AccordionDetails>
                  <TextField
                    select
                    size="small"
                    label="How this skill evolves"
                    value={draft.mode}
                    onChange={(e) =>
                      setDrafts((p) => ({ ...p, [skill.laui]: { ...draft, mode: e.target.value } }))
                    }
                    sx={{ mb: 1.5, minWidth: 240 }}
                  >
                    {MODES.map((m) => (
                      <MenuItem key={m.value} value={m.value} sx={{ fontSize: '0.82rem' }}>
                        {m.label}
                      </MenuItem>
                    ))}
                  </TextField>
                  <TextField
                    multiline
                    minRows={6}
                    maxRows={20}
                    fullWidth
                    value={draft.content}
                    onChange={(e) =>
                      setDrafts((p) => ({
                        ...p,
                        [skill.laui]: { ...draft, content: e.target.value },
                      }))
                    }
                    sx={{
                      '& .MuiInputBase-input': {
                        fontSize: '0.82rem',
                        fontFamily: 'var(--font-mono)',
                      },
                    }}
                  />
                  <Box sx={{ display: 'flex', gap: 1, mt: 1.5, alignItems: 'center' }}>
                    <Button
                      variant="contained"
                      size="small"
                      onClick={() => void saveSkill(skill)}
                      disabled={savingLaui === skill.laui}
                    >
                      {savingLaui === skill.laui ? 'Saving…' : 'Save'}
                    </Button>
                    <Box sx={{ flex: 1 }} />
                    {!isPrimary(skill.laui) && (
                      <Tooltip title="Remove from agent">
                        <IconButton
                          size="small"
                          onClick={() => void removeSkill(skill.laui)}
                          sx={{ color: '#dc2626' }}
                        >
                          <DeleteOutlineIcon sx={{ fontSize: 18 }} />
                        </IconButton>
                      </Tooltip>
                    )}
                  </Box>

                  {pending.length > 0 && (
                    <Box sx={{ mt: 2 }}>
                      <Typography
                        sx={{
                          fontSize: '0.72rem',
                          fontWeight: 700,
                          color: 'var(--text-secondary)',
                          textTransform: 'uppercase',
                          mb: 0.75,
                        }}
                      >
                        Proposed updates ({pending.length})
                      </Typography>
                      {pending.map((r) => (
                        <Box
                          key={r.laui}
                          sx={{
                            p: 1.25,
                            mb: 1,
                            borderRadius: 1,
                            border:
                              '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
                          }}
                        >
                          <Typography sx={{ fontSize: '0.82rem', fontWeight: 600, mb: 0.5 }}>
                            {r.diff_summary || r.name}
                          </Typography>
                          {/* What this changes: struck-through red is removed,
                              green is added. Editing swaps the added half for a
                              field, so the reviewer fixes the wording here
                              rather than approving something not-quite-right and
                              correcting the skill afterwards. */}
                          {r.section_from && (
                            <Box
                              sx={{
                                fontFamily: 'var(--font-mono)',
                                fontSize: '0.72rem',
                                color: '#b91c1c',
                                textDecoration: 'line-through',
                                whiteSpace: 'pre-wrap',
                                mb: 0.5,
                              }}
                            >
                              − {r.section_from}
                            </Box>
                          )}
                          {edits[r.laui] !== undefined ? (
                            <TextField
                              size="small"
                              fullWidth
                              multiline
                              maxRows={8}
                              value={edits[r.laui]}
                              onChange={(e) =>
                                setEdits((p) => ({ ...p, [r.laui]: e.target.value }))
                              }
                              sx={{
                                mb: 0.5,
                                '& .MuiInputBase-input': {
                                  fontFamily: 'var(--font-mono)',
                                  fontSize: '0.72rem',
                                },
                              }}
                            />
                          ) : (
                            <Box
                              sx={{
                                color: '#15803d',
                                fontFamily: 'var(--font-mono)',
                                fontSize: '0.72rem',
                                whiteSpace: 'pre-wrap',
                                mb: 0.5,
                              }}
                            >
                              + {r.section_to}
                            </Box>
                          )}
                          {r.rationale && (
                            <Typography
                              sx={{
                                fontSize: '0.7rem',
                                color: 'var(--text-secondary)',
                                mb: 0.75,
                                fontStyle: 'italic',
                              }}
                            >
                              “{(r.rationale || '').slice(0, 140)}”
                            </Typography>
                          )}
                          <Box sx={{ display: 'flex', gap: 1 }}>
                            <Button
                              size="small"
                              variant="contained"
                              color="success"
                              disabled={edits[r.laui] !== undefined && !edits[r.laui].trim()}
                              onClick={() => void onApprove(skill, r, edits[r.laui])}
                            >
                              {edits[r.laui] !== undefined ? 'Apply my version' : 'Approve & apply'}
                            </Button>
                            <Button
                              size="small"
                              variant="text"
                              color="inherit"
                              onClick={() =>
                                setEdits((p) => {
                                  const next = { ...p };
                                  if (next[r.laui] !== undefined) delete next[r.laui];
                                  else next[r.laui] = r.section_to ?? '';
                                  return next;
                                })
                              }
                            >
                              {edits[r.laui] !== undefined ? 'Cancel edit' : 'Edit'}
                            </Button>
                            <Button
                              size="small"
                              variant="outlined"
                              color="inherit"
                              onClick={() => void onReject(skill.laui, r)}
                            >
                              Reject
                            </Button>
                          </Box>
                        </Box>
                      ))}
                    </Box>
                  )}
                  {applied.length > 0 && (
                    <Box sx={{ mt: 1.5 }}>
                      <Typography
                        sx={{
                          fontSize: '0.72rem',
                          fontWeight: 700,
                          color: 'var(--text-secondary)',
                          textTransform: 'uppercase',
                          mb: 0.75,
                        }}
                      >
                        Applied ({applied.length})
                      </Typography>
                      {applied.map((r) => (
                        <Box
                          key={r.laui}
                          sx={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 1,
                            p: 0.75,
                            mb: 0.5,
                            borderRadius: 1,
                            bgcolor: 'var(--bg-secondary, #f3f4f6)',
                          }}
                        >
                          <Typography sx={{ fontSize: '0.78rem', flex: 1 }} noWrap>
                            ✓ {r.diff_summary || r.name}
                          </Typography>
                          <Button
                            size="small"
                            variant="text"
                            color="inherit"
                            onClick={() => void onRollback(skill, r)}
                          >
                            Roll back
                          </Button>
                        </Box>
                      ))}
                    </Box>
                  )}
                </AccordionDetails>
              </Accordion>
            );
          })
        )}
      </Box>
    </Drawer>
  );
}
