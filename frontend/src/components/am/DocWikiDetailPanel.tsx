/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';

import AddIcon from '@mui/icons-material/Add';
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import CloseIcon from '@mui/icons-material/Close';
import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined';
import DownloadOutlinedIcon from '@mui/icons-material/DownloadOutlined';
import GitHubIcon from '@mui/icons-material/GitHub';
import LaunchIcon from '@mui/icons-material/Launch';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import RateReviewOutlinedIcon from '@mui/icons-material/RateReviewOutlined';
import ReplayIcon from '@mui/icons-material/Replay';
import SearchIcon from '@mui/icons-material/Search';
import StopCircleOutlinedIcon from '@mui/icons-material/StopCircleOutlined';
import TagOutlinedIcon from '@mui/icons-material/Tag';
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  IconButton,
  Link,
  Menu,
  MenuItem,
  Tab,
  Tabs,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';

import MarkdownRenderer from '@/components/browse/MarkdownRenderer';
import {
  type CR,
  type WikiSearchHit,
  type WikiStep,
  type WikiThread,
  addDocTag,
  approveWikiStep,
  cancelThread,
  createCR,
  downloadDoc,
  listWikiThreads,
  removeDocTag,
  runAgentTask,
  searchWiki,
  updateWiki,
} from '@/services/am.service';
import { getCatalogItemById, getChildCatalogNodesByType } from '@/services/catalog.service';

import AgentChatSurface from './AgentChatSurface';
import DocEditorPanel from './DocEditorPanel';
import DocTemplateDialog from './DocTemplateDialog';
import EmailDetailView from './EmailDetailView';
import PlanDoc, { normTitle, revisePrompt } from './PlanDoc';
import {
  type DocWikiCard,
  SCROLL_BRAND,
  isEmailSource,
  statusColor,
  tagStyle,
  timeAgo,
  whoseTurn,
} from './scrollFeedShared';

interface AgentOption {
  laui: string;
  name: string;
  parent_laui?: string; // the team folder.agent_team the agent lives under
}

interface Version extends DocWikiCard {
  revision?: number;
}

type TabKey = 'details' | 'chat' | 'docs';

interface Props {
  card: DocWikiCard | null;
  agents: AgentOption[];
  /** Something changed (status / new version / new thread) — refresh the feed. */
  onChanged: () => void;
  /** URL-controlled active sub-tab. */
  tab?: string;
  onTabChange?: (t: TabKey) => void;
  /** The selected team folder — tags are placed under <team>/tags/<tag>. */
  teamLaui?: string;
}

/**
 * Right pane of the inbox shell — a single subject (a doc_wiki card) shown under
 * **Details / Chat / Docs** sub-tabs. Details = summary + status + Approve/Execute;
 * Chat = the card's linked agent thread; Docs = the deliverable reader + version
 * picker. The non-tech Read · Ask · Approve loop.
 */
export default function DocWikiDetailPanel({
  card,
  agents,
  onChanged,
  tab: propTab,
  onTabChange,
  teamLaui,
}: Props) {
  const tab: TabKey = propTab === 'chat' || propTab === 'docs' ? propTab : 'details';
  const setTab = (t: TabKey) => onTabChange?.(t);

  // details: execute + approve
  const [agentLaui, setAgentLaui] = useState('');
  const [instruction, setInstruction] = useState('');
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);

  // details: vector search (knowledge cards)
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<WikiSearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);

  // docs: versions + body
  const [versions, setVersions] = useState<Version[]>([]);
  const [docLaui, setDocLaui] = useState('');
  const [body, setBody] = useState<string>('');
  const [docLoading, setDocLoading] = useState(false);

  // docs: download the drafted markdown as DOCX / PDF
  const [dlAnchor, setDlAnchor] = useState<null | HTMLElement>(null);
  const [dlBusy, setDlBusy] = useState<'docx' | 'pdf' | null>(null);

  // chat: one conversation per agent on this card
  const [chatThreads, setChatThreads] = useState<WikiThread[]>([]);
  const [chatAgent, setChatAgent] = useState('');
  const [chatThread, setChatThread] = useState(''); // a specific thread (a step's run) over the agent's newest

  // docs: gated plan steps (on the card) — rendered + approved via <PlanDoc>
  const [steps, setSteps] = useState<WikiStep[]>([]);

  // docs: change-requests (CR) on the deliverable
  const [crs, setCrs] = useState<CR[]>([]);
  const [selText, setSelText] = useState('');
  const [crInstruction, setCrInstruction] = useState('');
  const [crBusy, setCrBusy] = useState(false);

  // details: cross-cutting tags
  const [tags, setTags] = useState<string[]>([]);
  const [tagInput, setTagInput] = useState('');
  const [tagBusy, setTagBusy] = useState(false);

  // details (email cards): the doc-attachment editor + template manager
  const [editorOpen, setEditorOpen] = useState(false);
  const [templateMgrOpen, setTemplateMgrOpen] = useState(false);
  const [attachmentsRefreshKey, setAttachmentsRefreshKey] = useState(0);

  const agentName = (laui?: string) => agents.find((a) => a.laui === laui)?.name ?? 'Agent';

  // "Ask an agent" should list only this team's agents (fall back to all if none match)
  const teamAgents = useMemo(() => {
    const scoped = agents.filter((a) => a.parent_laui && a.parent_laui === teamLaui);
    return scoped.length ? scoped : agents;
  }, [agents, teamLaui]);

  // Provenance chip: where this card came from + a link back to the origin.
  const sourceMeta = useMemo(() => {
    const url = card?.source_url;
    if (!url) return null;
    if (card?.source === 'github') {
      const m = url.match(/github\.com\/([^/]+\/[^/]+)/i);
      const label = m ? `${m[1]}${card?.source_ref ? ` · ${card.source_ref}` : ''}` : 'GitHub';
      return { url, label, icon: <GitHubIcon sx={{ fontSize: 15 }} /> };
    }
    return { url, label: card?.source_ref || card?.source || 'source', icon: null };
  }, [card?.source_url, card?.source, card?.source_ref]);

  // reset when the selected card changes
  useEffect(() => {
    setInstruction('');
    setAgentLaui(card?.assigned_agent_laui ?? '');
    setQuery('');
    setHits(null);
    setVersions([]);
    setDocLaui('');
    setBody('');
    setChatThreads([]);
    setChatAgent(card?.assigned_agent_laui ?? '');
    setChatThread('');
    setSteps([]);
    setCrs([]);
    setSelText('');
    setCrInstruction('');
    setTags(card?.tags ?? []);
    setTagInput('');
    // Reset only when the *selected card* changes — NOT when the card object is
    // re-created by a feed refresh (assigned_agent_laui / tags get new refs each
    // load), which would wipe what the user is typing in "What should it do?".
  }, [card?.laui]);

  // Default the "Ask an agent" picker so it is never blank: keep the card's assigned
  // agent, else the team's first.
  useEffect(() => {
    if (agentLaui || !teamAgents.length) return;
    setAgentLaui(teamAgents[0].laui);
  }, [teamAgents, agentLaui]);

  // load this card's conversations (across agents) for the Chat sub-tabs
  const loadChatThreads = useCallback(async () => {
    if (!card?.laui) return;
    try {
      const res = await listWikiThreads(card.laui);
      setChatThreads(res.threads ?? []);
    } catch {
      setChatThreads([]);
    }
  }, [card?.laui]);

  useEffect(() => {
    void loadChatThreads();
  }, [loadChatThreads]);

  // one tab per agent (newest thread per agent); legacy fallback = the card's pointer
  const chatAgents = useMemo(() => {
    const m = new Map<string, { agent: string; thread: string }>();
    for (const t of chatThreads) {
      if (!m.has(t.agent_task_laui))
        m.set(t.agent_task_laui, { agent: t.agent_task_laui, thread: t.thread_laui });
    }
    if (m.size === 0 && card?.thread_laui && card?.assigned_agent_laui) {
      m.set(card.assigned_agent_laui, {
        agent: card.assigned_agent_laui,
        thread: card.thread_laui,
      });
    }
    return [...m.values()];
  }, [chatThreads, card?.thread_laui, card?.assigned_agent_laui]);

  // load change-requests for this card
  const loadCRs = useCallback(async () => {
    if (!card?.laui) return;
    try {
      const res = await getChildCatalogNodesByType(card.laui, 'doc_cr', 'view', false, 1, 200);
      const list = (res.items ?? [])
        .map((n: any) => n.item as CR)
        .sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')));
      setCrs(list);
    } catch {
      setCrs([]);
    }
  }, [card?.laui]);

  useEffect(() => {
    void loadCRs();
  }, [loadCRs]);

  const captureSelection = useCallback(() => {
    const s = window.getSelection?.()?.toString() ?? '';
    if (s.trim().length > 2) setSelText(s.trim());
  }, []);

  // file (queue) a change-request — it sits `open` until "Act on requests"
  const fileCR = useCallback(async () => {
    if (!card?.laui || !selText.trim() || !crInstruction.trim()) return;
    setCrBusy(true);
    try {
      const sv = versions.find((v) => v.laui === docLaui);
      await createCR(card.laui, {
        anchor: selText.trim(),
        instruction: crInstruction.trim(),
        target_revision: sv?.revision,
        agent_laui: card.assigned_agent_laui,
      });
      setSelText('');
      setCrInstruction('');
      await loadCRs();
    } finally {
      setCrBusy(false);
    }
  }, [card, selText, crInstruction, versions, docLaui, loadCRs]);

  const addTag = useCallback(async () => {
    const t = tagInput.trim();
    if (!card?.laui || !t || !teamLaui || tags.includes(t)) return;
    setTagBusy(true);
    try {
      const res = await addDocTag(card.laui, t, teamLaui);
      setTags(res.tags ?? [...tags, t]);
      setTagInput('');
      onChanged();
    } finally {
      setTagBusy(false);
    }
  }, [card?.laui, tagInput, teamLaui, tags, onChanged]);

  const removeTag = useCallback(
    async (t: string) => {
      if (!card?.laui || !teamLaui) return;
      setTagBusy(true);
      try {
        const res = await removeDocTag(card.laui, t, teamLaui);
        setTags(res.tags ?? tags.filter((x) => x !== t));
        onChanged();
      } finally {
        setTagBusy(false);
      }
    },
    [card?.laui, teamLaui, tags, onChanged],
  );

  const openCrs = useMemo(() => crs.filter((c) => c.status === 'open'), [crs]);
  const canAct = !!card?.assigned_agent_laui && !!card?.thread_laui && openCrs.length > 0;

  // batch: feed every open CR back into the doc's OWN thread (full drafting
  // context) → one revision that resolves them all (update_wiki cr_lauis=[…])
  const actOnRequests = useCallback(
    async (list: CR[]) => {
      if (!card?.laui || !card.assigned_agent_laui || !card.thread_laui || !list.length) return;
      setCrBusy(true);
      try {
        await runAgentTask(card.assigned_agent_laui, {
          prompt: revisePrompt(String(card.laui), list, steps.length > 0),
          thread_laui: card.thread_laui,
          source_wiki_laui: card.laui,
        });
        onTabChange?.('chat');
        onChanged();
        await loadCRs();
      } finally {
        setCrBusy(false);
      }
    },
    [card, steps.length, onChanged, loadCRs, onTabChange],
  );

  // steps live on the card (full item — not in the feed projection); a new version
  // may redeclare them, and a running step is polled until its run reports back
  const loadSteps = useCallback(async () => {
    if (!card?.laui) return;
    try {
      const full: any = await getCatalogItemById(String(card.laui));
      setSteps(Array.isArray(full?.steps) ? full.steps : []);
    } catch {
      /* keep the last known steps */
    }
  }, [card?.laui]);

  useEffect(() => {
    void loadSteps();
  }, [loadSteps, versions.length]);

  const stepsInFlight = steps.some((s) => s.status === 'running' || s.status === 'approved');
  useEffect(() => {
    if (!stepsInFlight) return;
    const id = window.setInterval(() => void loadSteps(), 5000);
    return () => window.clearInterval(id);
  }, [stepsInFlight, loadSteps]);

  // human approval → the step(s) run in a new thread; open that conversation
  const approveStep = useCallback(
    async (s: WikiStep, all: boolean) => {
      if (!card?.laui) return;
      const res = await approveWikiStep(String(card.laui), s.id, { all });
      setSteps(res.steps);
      await loadChatThreads();
      setChatAgent(s.agent_laui || card.assigned_agent_laui || '');
      setChatThread(res.thread_laui);
      onChanged();
      setTab('chat');
    },
    [card, loadChatThreads, onChanged],
  );

  // plan-mode "no, change this": file the feedback as a CR on the step, revise now
  const rejectStep = useCallback(
    async (s: WikiStep, instruction: string) => {
      if (!card?.laui) return;
      const sv = versions.find((v) => v.laui === docLaui);
      const res = await createCR(card.laui, {
        anchor: s.title,
        instruction,
        target_revision: sv?.revision,
        agent_laui: card.assigned_agent_laui,
      });
      if (res.cr_laui)
        await actOnRequests([{ laui: res.cr_laui, anchor: s.title, instruction, status: 'open' }]);
    },
    [card, versions, docLaui, actOnRequests],
  );

  const openRun = useCallback(
    (s: WikiStep) => {
      if (!s.thread_laui) return;
      setChatAgent(s.agent_laui || card?.assigned_agent_laui || '');
      setChatThread(s.thread_laui);
      setTab('chat');
    },
    [card?.assigned_agent_laui],
  );

  // load versions (for the Docs tab) when the card changes
  const loadVersions = useCallback(async () => {
    if (!card?.laui) return;
    try {
      // no server sort — the link/child endpoint drops soft-linked children when
      // sort_by is set; fetch then sort client-side (newest first).
      const res = await getChildCatalogNodesByType(card.laui, 'doc_wiki', 'view', false, 1, 100);
      const vs = (res.items ?? [])
        .map((n: any) => n.item as Version)
        .sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')));
      setVersions(vs);
      setDocLaui((prev) => prev || vs[0]?.laui || String(card?.laui ?? ''));
    } catch {
      setVersions([]);
    }
  }, [card?.laui]);

  useEffect(() => {
    void loadVersions();
  }, [loadVersions]);

  // load the selected document body when Docs is open
  useEffect(() => {
    if (tab !== 'docs' || !docLaui) return;
    setDocLoading(true);
    void (async () => {
      try {
        const full: any = await getCatalogItemById(String(docLaui));
        setBody(full?.body || full?.summary || '_No document content yet._');
      } catch {
        setBody('_Could not load the document._');
      } finally {
        setDocLoading(false);
      }
    })();
  }, [tab, docLaui]);

  // shared runner: kick off the selected agent with a prompt, mark the card in-progress,
  // and jump to its chat thread. Both "Run" and "Fix issue with agent" go through this.
  const runAgentWithPrompt = useCallback(
    async (prompt: string) => {
      if (!card?.laui || !agentLaui) return;
      setRunning(true);
      try {
        const res = await runAgentTask(agentLaui, { prompt, source_wiki_laui: card.laui });
        await updateWiki(card.laui, {
          status: 'in_progress',
          thread_laui: res.thread_laui,
          assigned_agent_laui: agentLaui,
        }).catch(() => undefined);
        onChanged();
        await loadChatThreads();
        setChatAgent(agentLaui);
        setTab('chat');
      } finally {
        setRunning(false);
      }
    },
    [card, agentLaui, onChanged, loadChatThreads],
  );

  // Card-level cancel: stop the run behind an in-progress card without opening
  // its chat, and put the card back to `assigned` so its badge stays truthful.
  const [stopping, setStopping] = useState(false);
  const stopAgent = useCallback(async () => {
    if (!card?.laui || !card.thread_laui) return;
    setStopping(true);
    try {
      await cancelThread(card.thread_laui);
      await updateWiki(card.laui, { status: 'assigned' }).catch(() => undefined);
      onChanged();
    } finally {
      setStopping(false);
    }
  }, [card, onChanged]);

  const execute = useCallback(async () => {
    if (!card?.laui) return;
    const ask = instruction.trim();
    const prompt =
      (ask
        ? `${ask}\n\n(This is about the card "${card.name}" — doc_wiki ${card.laui}.) `
        : `Work on doc_wiki ${card.laui} ("${card.name}"). `) +
      `Read it with get_catalog_item (use search_wiki if it helps), do the work, then call ` +
      `update_wiki(wiki_laui="${card.laui}", status="needs_review", child_content=<the drafted document>, child_summary=<a one-line summary>).`;
    await runAgentWithPrompt(prompt);
  }, [card, instruction, runAgentWithPrompt]);

  // approve a deliverable version → it (and the request card) move to done
  const approveVersion = useCallback(
    async (versionLaui: string) => {
      if (!card?.laui) return;
      setBusy(true);
      try {
        await updateWiki(versionLaui, { status: 'done' });
        await updateWiki(card.laui, { status: 'done' });
        onChanged();
        await loadVersions();
      } finally {
        setBusy(false);
      }
    },
    [card?.laui, onChanged, loadVersions],
  );

  // reopen a done card → back to Pending. Also revert any approved draft to
  // 'needs_review' so its "Looks good" button comes back (mirror of approve).
  const reopen = useCallback(async () => {
    if (!card?.laui) return;
    setBusy(true);
    try {
      await Promise.all(
        versions
          .filter((v) => v.status === 'done')
          .map((v) => updateWiki(String(v.laui), { status: 'needs_review' })),
      );
      await updateWiki(card.laui, { status: versions.length ? 'needs_review' : 'new' });
      onChanged();
      await loadVersions();
    } finally {
      setBusy(false);
    }
  }, [card?.laui, versions, onChanged, loadVersions]);

  const downloadAs = useCallback(
    async (format: 'docx' | 'pdf') => {
      if (!body.trim() || !card) return;
      setDlAnchor(null);
      setDlBusy(format);
      try {
        const sv = versions.find((v) => v.laui === docLaui);
        const label = sv?.revision ? `${card.name} v${sv.revision}` : card.name;
        const safe = (label || 'document').replace(/[^A-Za-z0-9._ -]/g, '_').trim() || 'document';
        await downloadDoc(body, safe, format, card.name);
      } catch {
        /* notify handled upstream / ignore */
      } finally {
        setDlBusy(null);
      }
    },
    [body, card, versions, docLaui],
  );

  const runSearch = useCallback(async () => {
    if (!card?.laui || !query.trim()) return;
    setSearching(true);
    try {
      const res = await searchWiki(card.laui, query.trim(), 5);
      setHits(res.results ?? []);
    } catch {
      setHits([]);
    } finally {
      setSearching(false);
    }
  }, [card?.laui, query]);

  if (!card) {
    return (
      <Box sx={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Typography sx={{ fontSize: '0.9rem', color: 'var(--text-secondary)' }}>
          Select an item to view it.
        </Typography>
      </Box>
    );
  }

  const turn = whoseTurn(card.status);
  const selectedVersion = versions.find((v) => v.laui === docLaui);

  // plan steps: approvals only on the latest version
  const isLatest = !!selectedVersion && versions[0]?.laui === selectedVersion.laui;

  return (
    <Box sx={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      {/* Header */}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 1,
          px: 2,
          py: 1.25,
          borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
        }}
      >
        <Typography
          sx={{
            fontSize: '0.95rem',
            fontWeight: 700,
            color: 'var(--text-primary)',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
        >
          {card.name}
        </Typography>
        <Box sx={{ flex: 1 }} />
        <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
          {isEmailSource(card.source) ? '' : [card.source_ref].filter(Boolean).join(' · ')}
        </Typography>
        {card.status && (
          <Chip
            label={card.status}
            size="small"
            sx={{
              height: 18,
              fontSize: '0.6rem',
              bgcolor: statusColor(card.status),
              color: '#fff',
            }}
          />
        )}
      </Box>

      <Tabs
        value={tab}
        onChange={(_, v) => setTab(v)}
        sx={{
          px: 1.5,
          minHeight: 38,
          borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
          '& .MuiTabs-indicator': { backgroundColor: SCROLL_BRAND },
        }}
      >
        <Tab value="details" label="Details" sx={{ minHeight: 38, textTransform: 'none' }} />
        <Tab value="chat" label="Chat" sx={{ minHeight: 38, textTransform: 'none' }} />
        <Tab
          value="docs"
          label={`Docs${versions.length ? ` (${versions.length})` : ''}`}
          sx={{ minHeight: 38, textTransform: 'none' }}
        />
      </Tabs>

      {/* DETAILS */}
      {tab === 'details' && (
        <Box sx={{ flex: 1, overflow: 'auto', p: 2 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
            <Typography sx={{ fontSize: '0.8rem' }}>
              {turn.icon} {turn.label}
            </Typography>
            {card.tag && (
              <Chip
                label={card.tag}
                size="small"
                sx={{
                  height: 18,
                  fontSize: '0.62rem',
                  fontWeight: 700,
                  bgcolor: tagStyle(card.tag).bg,
                  color: tagStyle(card.tag).fg,
                }}
              />
            )}
          </Box>
          {sourceMeta && (
            <Link
              href={sourceMeta.url}
              target="_blank"
              rel="noopener noreferrer"
              underline="none"
              sx={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 0.75,
                mb: 2,
                px: 1,
                py: 0.5,
                borderRadius: 1.5,
                border: '1px solid rgba(148,163,184,0.35)',
                bgcolor: 'rgba(148,163,184,0.08)',
                color: 'var(--text-secondary)',
                fontSize: '0.72rem',
                fontWeight: 600,
                '&:hover': { borderColor: SCROLL_BRAND, color: SCROLL_BRAND },
              }}
            >
              {sourceMeta.icon}
              <span>From {sourceMeta.label}</span>
              <LaunchIcon sx={{ fontSize: 13, opacity: 0.7 }} />
            </Link>
          )}
          {isEmailSource(card.source) ? (
            <>
              <EmailDetailView card={card} attachmentsRefreshKey={attachmentsRefreshKey} />
              <Box sx={{ display: 'flex', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<DescriptionOutlinedIcon sx={{ fontSize: 16 }} />}
                  onClick={() => setEditorOpen(true)}
                  sx={{ textTransform: 'none', borderColor: SCROLL_BRAND, color: SCROLL_BRAND }}
                >
                  Prepare &amp; attach document
                </Button>
                <Button
                  size="small"
                  onClick={() => setTemplateMgrOpen(true)}
                  sx={{ textTransform: 'none', color: 'var(--text-secondary)' }}
                >
                  Manage templates
                </Button>
              </Box>
            </>
          ) : (
            card.summary && (
              <Typography
                sx={{
                  fontSize: '0.86rem',
                  color: 'var(--text-primary)',
                  mb: 2,
                  whiteSpace: 'pre-wrap',
                }}
              >
                {card.summary}
              </Typography>
            )
          )}

          {card.status === 'needs_review' && (
            <Typography sx={{ fontSize: '0.78rem', color: '#8b5cf6', mb: 2 }}>
              A draft is ready — review &amp; approve it under the <b>Docs</b> tab.
            </Typography>
          )}
          {card.status === 'done' && (
            <Button
              size="small"
              disabled={busy}
              startIcon={busy ? <CircularProgress size={14} /> : <ReplayIcon />}
              onClick={() => void reopen()}
              sx={{ mb: 2, textTransform: 'none', color: SCROLL_BRAND }}
            >
              Reopen → Pending
            </Button>
          )}

          {/* Tags — cross-cutting, faceted browse (<team>/tags/<tag>) */}
          <Box sx={{ mb: 2.5 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 0.75, mb: 1 }}>
              <TagOutlinedIcon sx={{ fontSize: 16, color: 'var(--text-secondary)' }} />
              {tags.length === 0 && (
                <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                  No tags yet
                </Typography>
              )}
              {tags.map((t) => (
                <Chip
                  key={t}
                  label={t}
                  size="small"
                  onDelete={teamLaui ? () => void removeTag(t) : undefined}
                  disabled={tagBusy}
                  sx={{
                    height: 22,
                    fontSize: '0.66rem',
                    fontWeight: 600,
                    bgcolor: tagStyle(t).bg,
                    color: tagStyle(t).fg,
                  }}
                />
              ))}
            </Box>
            {teamLaui ? (
              <Box sx={{ display: 'flex', gap: 1, maxWidth: 360 }}>
                <TextField
                  size="small"
                  fullWidth
                  placeholder="Add a tag…"
                  value={tagInput}
                  onChange={(e) => setTagInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void addTag();
                  }}
                />
                <Button
                  size="small"
                  variant="outlined"
                  disabled={tagBusy || !tagInput.trim()}
                  onClick={() => void addTag()}
                  sx={{ textTransform: 'none', borderColor: SCROLL_BRAND, color: SCROLL_BRAND }}
                >
                  Add
                </Button>
              </Box>
            ) : (
              <Typography sx={{ fontSize: '0.68rem', color: 'var(--text-secondary)' }}>
                Select a team (top-left) to tag this card.
              </Typography>
            )}
          </Box>

          {/* Execute with an agent (requests/deliverables) */}
          {card.kind !== 'knowledge' && (
            <Box
              sx={{
                mb: 2.5,
                p: 1.5,
                borderRadius: 2,
                border: '1px solid rgba(var(--color-text-base), 0.08)',
              }}
            >
              <Typography sx={{ fontSize: '0.78rem', fontWeight: 700, mb: 1 }}>
                Ask an agent
              </Typography>
              <TextField
                select
                size="small"
                fullWidth
                label="Agent"
                value={agentLaui}
                onChange={(e) => setAgentLaui(e.target.value)}
                sx={{ mb: 1 }}
              >
                {teamAgents.map((a) => (
                  <MenuItem key={a.laui} value={a.laui}>
                    {a.name}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                size="small"
                fullWidth
                multiline
                minRows={2}
                label="What should it do? (optional)"
                value={instruction}
                onChange={(e) => setInstruction(e.target.value)}
                sx={{ mb: 1 }}
              />
              <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                <Button
                  variant="contained"
                  size="small"
                  disabled={!agentLaui || running}
                  startIcon={running ? <CircularProgress size={14} /> : <PlayArrowIcon />}
                  onClick={() => void execute()}
                  sx={{ textTransform: 'none' }}
                >
                  Run
                </Button>
                {card.status === 'in_progress' && card.thread_laui && (
                  <Button
                    variant="outlined"
                    size="small"
                    disabled={stopping}
                    startIcon={
                      stopping ? <CircularProgress size={14} /> : <StopCircleOutlinedIcon />
                    }
                    onClick={() => void stopAgent()}
                    sx={{ textTransform: 'none', borderColor: '#d97706', color: '#d97706' }}
                  >
                    Stop agent
                  </Button>
                )}
              </Box>
            </Box>
          )}

          {/* Vector search (knowledge cards) */}
          {card.collection_name && (
            <Box
              sx={{
                p: 1.5,
                borderRadius: 2,
                border: '1px solid rgba(var(--color-text-base), 0.08)',
              }}
            >
              <Typography sx={{ fontSize: '0.78rem', fontWeight: 700, mb: 1 }}>
                Vector search
              </Typography>
              <Box sx={{ display: 'flex', gap: 1 }}>
                <TextField
                  size="small"
                  fullWidth
                  placeholder="Search this knowledge base…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void runSearch();
                  }}
                />
                <Button
                  variant="contained"
                  size="small"
                  onClick={() => void runSearch()}
                  disabled={searching || !query.trim()}
                  startIcon={searching ? <CircularProgress size={14} /> : <SearchIcon />}
                  sx={{ textTransform: 'none' }}
                >
                  Search
                </Button>
              </Box>
              {hits &&
                hits.map((h, i) => (
                  <Box
                    key={i}
                    sx={{
                      mt: 1,
                      p: 1,
                      borderRadius: 1.5,
                      bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.02))',
                      border: '1px solid rgba(var(--color-text-base), 0.06)',
                    }}
                  >
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                      <Chip label={h.key} size="small" sx={{ height: 18, fontSize: '0.6rem' }} />
                      <Box sx={{ flex: 1 }} />
                      <Typography
                        sx={{ fontSize: '0.66rem', fontWeight: 700, color: SCROLL_BRAND }}
                      >
                        {h.score.toFixed(3)}
                      </Typography>
                    </Box>
                    <Typography sx={{ fontSize: '0.78rem', mt: 0.5 }}>{h.text}</Typography>
                  </Box>
                ))}
            </Box>
          )}
        </Box>
      )}

      {/* CHAT — one sub-tab per agent engaged on this card */}
      {tab === 'chat' && (
        <Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
          {chatAgents.length === 0 ? (
            <Box
              sx={{
                flex: 1,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                p: 3,
              }}
            >
              <Typography
                sx={{ fontSize: '0.85rem', color: 'var(--text-secondary)', textAlign: 'center' }}
              >
                No conversation yet. Pick an agent under <b>Details</b> and hit Run to start.
              </Typography>
            </Box>
          ) : (
            <>
              {/* agent sub-tabs */}
              <Box
                sx={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 0.5,
                  px: 1,
                  py: 0.5,
                  borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
                  flexWrap: 'wrap',
                }}
              >
                {chatAgents.map((ca) => {
                  const on = (chatAgent || chatAgents[0]?.agent) === ca.agent;
                  return (
                    <Box
                      key={ca.agent}
                      onClick={() => {
                        setChatAgent(ca.agent);
                        setChatThread('');
                      }}
                      sx={{
                        px: 1.25,
                        py: 0.4,
                        borderRadius: 1,
                        cursor: 'pointer',
                        fontSize: '0.76rem',
                        fontWeight: on ? 700 : 500,
                        color: 'var(--text-primary)',
                        bgcolor: on
                          ? 'var(--accent-soft)'
                          : 'var(--bg-secondary, rgba(var(--color-text-base), 0.04))',
                      }}
                    >
                      {agentName(ca.agent)}
                    </Box>
                  );
                })}
                <Tooltip title="Ask another agent">
                  <IconButton size="small" onClick={() => setTab('details')}>
                    <AddIcon sx={{ fontSize: 16 }} />
                  </IconButton>
                </Tooltip>
              </Box>
              {/* the selected agent's conversation */}
              {(() => {
                const cur =
                  chatAgents.find((c) => c.agent === (chatAgent || chatAgents[0]?.agent)) ??
                  chatAgents[0];
                const thread = chatThread || cur.thread; // "View run" pins a step's own thread
                return (
                  <Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
                    <AgentChatSurface
                      key={thread}
                      agentTaskLaui={cur.agent}
                      agentName={agentName(cur.agent)}
                      initialThreadId={thread}
                    />
                  </Box>
                );
              })()}
            </>
          )}
        </Box>
      )}

      {/* DOCS — parent/child rail + reader */}
      {tab === 'docs' && (
        <Box sx={{ flex: 1, minHeight: 0, display: 'flex' }}>
          {/* left rail: the source + its versions (newest first) */}
          <Box
            sx={{
              width: 200,
              flexShrink: 0,
              overflow: 'auto',
              borderRight: '1px solid rgba(var(--color-text-base), 0.06)',
              py: 0.5,
            }}
          >
            {[
              {
                laui: String(card.laui),
                label: card.kind === 'request' ? '📧 Request' : '📄 Overview',
                sub: 'source',
              },
              ...versions.map((v) => ({
                laui: String(v.laui),
                label: `📄 ${v.revision ? `v${v.revision}` : v.name}`,
                sub: timeAgo(v.created_at),
              })),
            ].map((it) => {
              const active = docLaui === it.laui;
              return (
                <Box
                  key={it.laui}
                  onClick={() => setDocLaui(it.laui)}
                  sx={{
                    px: 1.25,
                    py: 0.9,
                    cursor: 'pointer',
                    borderLeft: active ? `3px solid ${SCROLL_BRAND}` : '3px solid transparent',
                    bgcolor: active
                      ? 'var(--bg-secondary, rgba(var(--color-text-base), 0.03))'
                      : 'transparent',
                    '&:hover': { bgcolor: 'var(--bg-hover, rgba(var(--color-text-base), 0.03))' },
                  }}
                >
                  <Typography
                    sx={{
                      fontSize: '0.78rem',
                      fontWeight: active ? 700 : 500,
                      color: 'var(--text-primary)',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {it.label}
                  </Typography>
                  {it.sub && (
                    <Typography sx={{ fontSize: '0.62rem', color: 'var(--text-secondary)' }}>
                      {it.sub}
                    </Typography>
                  )}
                </Box>
              );
            })}
          </Box>
          {/* right: the reader (with per-version review actions) */}
          <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
            <Box
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 1,
                px: 2,
                py: 1,
                borderBottom: '1px solid rgba(var(--color-text-base), 0.06)',
              }}
            >
              {selectedVersion ? (
                <>
                  <Typography
                    sx={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text-primary)' }}
                  >
                    v{selectedVersion.revision ?? '?'} · by {agentName(card.assigned_agent_laui)}
                  </Typography>
                  {selectedVersion.status && (
                    <Chip
                      label={
                        selectedVersion.status === 'needs_review'
                          ? '🔵 your review'
                          : selectedVersion.status
                      }
                      size="small"
                      sx={{
                        height: 18,
                        fontSize: '0.6rem',
                        bgcolor: statusColor(selectedVersion.status),
                        color: '#fff',
                      }}
                    />
                  )}
                </>
              ) : (
                <Typography
                  sx={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text-primary)' }}
                >
                  {card.kind === 'request' ? 'Request' : 'Overview'}
                </Typography>
              )}
              <Box sx={{ flex: 1 }} />
              {/* Download the drafted markdown as Word / PDF */}
              <Tooltip title="Download as Word or PDF">
                <span>
                  <Button
                    size="small"
                    disabled={!body.trim() || docLoading || dlBusy !== null}
                    startIcon={
                      dlBusy ? (
                        <CircularProgress size={14} />
                      ) : (
                        <DownloadOutlinedIcon sx={{ fontSize: 16 }} />
                      )
                    }
                    onClick={(e) => setDlAnchor(e.currentTarget)}
                    sx={{ textTransform: 'none', color: SCROLL_BRAND }}
                  >
                    Download
                  </Button>
                </span>
              </Tooltip>
              <Menu anchorEl={dlAnchor} open={Boolean(dlAnchor)} onClose={() => setDlAnchor(null)}>
                <MenuItem
                  onClick={() => void downloadAs('docx')}
                  sx={{ fontSize: '0.82rem', gap: 1 }}
                >
                  <DownloadOutlinedIcon sx={{ fontSize: 16 }} /> Word (.docx)
                </MenuItem>
                <MenuItem
                  onClick={() => void downloadAs('pdf')}
                  sx={{ fontSize: '0.82rem', gap: 1 }}
                >
                  <DownloadOutlinedIcon sx={{ fontSize: 16 }} /> PDF (.pdf)
                </MenuItem>
              </Menu>
              {selectedVersion && (
                <Tooltip title="Or highlight any text in the doc to request a change on that part">
                  <Button
                    size="small"
                    startIcon={<ChatBubbleOutlineIcon sx={{ fontSize: 16 }} />}
                    onClick={() => setTab('chat')}
                    sx={{ textTransform: 'none', color: SCROLL_BRAND }}
                  >
                    Open chat
                  </Button>
                </Tooltip>
              )}
              {selectedVersion && selectedVersion.status !== 'done' && (
                <Button
                  variant="contained"
                  size="small"
                  disabled={busy}
                  startIcon={busy ? <CircularProgress size={14} /> : <CheckCircleOutlineIcon />}
                  onClick={() => void approveVersion(String(selectedVersion.laui))}
                  sx={{
                    textTransform: 'none',
                    bgcolor: '#16a34a',
                    '&:hover': { bgcolor: '#15803d' },
                  }}
                >
                  Looks good
                </Button>
              )}
            </Box>
            <Box sx={{ flex: 1, overflow: 'auto', p: 2 }} onMouseUp={captureSelection}>
              {/* highlight → request a change on this span */}
              {selText && (
                <Box
                  sx={{
                    position: 'sticky',
                    top: 0,
                    zIndex: 2,
                    mb: 1.5,
                    p: 1.25,
                    borderRadius: 1.5,
                    bgcolor: 'var(--bg-secondary)',
                    border: `1px solid ${SCROLL_BRAND}`,
                    boxShadow: '0 1px 6px rgba(0,0,0,0.08)',
                  }}
                >
                  <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)', mb: 0.5 }}>
                    Change request on: “{selText.slice(0, 90)}
                    {selText.length > 90 ? '…' : ''}”
                  </Typography>
                  <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                    <TextField
                      size="small"
                      fullWidth
                      placeholder="What should change here?"
                      value={crInstruction}
                      onChange={(e) => setCrInstruction(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') void fileCR();
                      }}
                    />
                    <Button
                      variant="contained"
                      size="small"
                      disabled={crBusy || !crInstruction.trim()}
                      startIcon={
                        crBusy ? <CircularProgress size={14} /> : <RateReviewOutlinedIcon />
                      }
                      onClick={() => void fileCR()}
                      sx={{ textTransform: 'none' }}
                    >
                      Request
                    </Button>
                    <IconButton
                      size="small"
                      onClick={() => {
                        setSelText('');
                        setCrInstruction('');
                      }}
                    >
                      <CloseIcon sx={{ fontSize: 16 }} />
                    </IconButton>
                  </Box>
                </Box>
              )}

              {docLoading ? (
                <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
                  <CircularProgress size={22} />
                </Box>
              ) : (
                <Box sx={{ maxWidth: 820 }}>
                  {selectedVersion && steps.length > 0 ? (
                    <PlanDoc
                      body={body}
                      steps={steps}
                      canAct={isLatest}
                      note={isLatest ? undefined : 'open the latest version to approve'}
                      revising={new Set(openCrs.map((c) => normTitle(c.anchor)))}
                      onApprove={approveStep}
                      onReject={rejectStep}
                      onViewRun={openRun}
                      agentName={agentName}
                    />
                  ) : (
                    <MarkdownRenderer content={body} showToc={false} />
                  )}
                </Box>
              )}

              {/* change requests on this card */}
              {crs.length > 0 && (
                <Box sx={{ mt: 3, maxWidth: 820 }}>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                    <Typography
                      sx={{
                        fontSize: '0.72rem',
                        fontWeight: 700,
                        color: 'var(--text-secondary)',
                        textTransform: 'uppercase',
                        letterSpacing: '0.06em',
                      }}
                    >
                      Change requests ({crs.length}
                      {openCrs.length ? ` · ${openCrs.length} open` : ''})
                    </Typography>
                    <Box sx={{ flex: 1 }} />
                    {canAct && (
                      <Tooltip title="Send all open requests back to this doc's agent thread — it has the full drafting context and will produce a new version">
                        <Button
                          variant="contained"
                          size="small"
                          disabled={crBusy}
                          startIcon={
                            crBusy ? (
                              <CircularProgress size={14} />
                            ) : (
                              <PlayArrowIcon sx={{ fontSize: 16 }} />
                            )
                          }
                          onClick={() => void actOnRequests(openCrs)}
                          sx={{ textTransform: 'none' }}
                        >
                          Act on {openCrs.length} request{openCrs.length > 1 ? 's' : ''}
                        </Button>
                      </Tooltip>
                    )}
                  </Box>
                  {crs.map((cr) => {
                    const outdated =
                      !!cr.anchor && !!body && !body.includes(cr.anchor) && cr.status === 'open';
                    const resolved = cr.status === 'addressed' || cr.status === 'resolved';
                    const label = outdated ? 'outdated' : cr.status || 'open';
                    const color = resolved ? '#16a34a' : outdated ? '#94a3b8' : '#8b5cf6';
                    return (
                      <Box
                        key={cr.laui}
                        sx={{
                          mb: 1,
                          p: 1.25,
                          borderRadius: 1.5,
                          bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.02))',
                          border: '1px solid rgba(var(--color-text-base), 0.06)',
                        }}
                      >
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                          <Chip
                            label={label}
                            size="small"
                            sx={{ height: 18, fontSize: '0.6rem', bgcolor: color, color: '#fff' }}
                          />
                          {cr.resolved_in_revision && (
                            <Typography
                              sx={{ fontSize: '0.62rem', color: 'var(--text-secondary)' }}
                            >
                              → v{cr.resolved_in_revision}
                            </Typography>
                          )}
                        </Box>
                        {cr.anchor && (
                          <Typography
                            sx={{
                              fontSize: '0.7rem',
                              color: 'var(--text-secondary)',
                              mt: 0.5,
                              borderLeft: '2px solid rgba(var(--color-text-base), 0.12)',
                              pl: 1,
                            }}
                          >
                            “{cr.anchor.slice(0, 120)}
                            {cr.anchor.length > 120 ? '…' : ''}”
                          </Typography>
                        )}
                        <Typography
                          sx={{ fontSize: '0.8rem', mt: 0.5, color: 'var(--text-primary)' }}
                        >
                          {cr.instruction}
                        </Typography>
                      </Box>
                    );
                  })}
                </Box>
              )}
            </Box>
          </Box>
        </Box>
      )}

      {/* email cards: prepare a Word doc + attach it to a reply, and manage templates */}
      {isEmailSource(card.source) && (
        <DocEditorPanel
          open={editorOpen}
          onClose={() => setEditorOpen(false)}
          card={card}
          onSent={() => {
            setAttachmentsRefreshKey((k) => k + 1);
            onChanged();
          }}
        />
      )}
      <DocTemplateDialog open={templateMgrOpen} onClose={() => setTemplateMgrOpen(false)} />
    </Box>
  );
}
