/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';

import ArticleOutlinedIcon from '@mui/icons-material/ArticleOutlined';
import AssignmentOutlinedIcon from '@mui/icons-material/AssignmentOutlined';
import AttachFileOutlinedIcon from '@mui/icons-material/AttachFileOutlined';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import MicNoneOutlinedIcon from '@mui/icons-material/MicNoneOutlined';
import PlayCircleOutlineIcon from '@mui/icons-material/PlayCircleOutline';
import SendIcon from '@mui/icons-material/Send';
import SettingsOutlinedIcon from '@mui/icons-material/SettingsOutlined';
import SmartToyOutlinedIcon from '@mui/icons-material/SmartToyOutlined';
import StopCircleOutlinedIcon from '@mui/icons-material/StopCircleOutlined';
import UploadFileOutlinedIcon from '@mui/icons-material/UploadFileOutlined';
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Collapse,
  IconButton,
  InputAdornment,
  Menu,
  MenuItem,
  Tab,
  Tabs,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import { MarkdownPre } from '@/components/browse/MarkdownRenderer';
import { useSpeechRecognition } from '@/hooks/useSpeechRecognition';
import {
  type ThreadState,
  type ThreadView,
  type TranscriptTurn,
  approveWikiStep,
  cancelThread,
  createCR,
  createWikiRequest,
  getThread,
  pushToThread,
  resolveCostLimit,
  resolveLimit,
  runAgentTask,
} from '@/services/am.service';
import { getCatalogItemById } from '@/services/catalog.service';

import { PendingActionCard, useThreadPendingActions } from './AgentActions';
import AgentFlowStrip, { buildFlow } from './AgentFlowStrip';
import ApprovalPrompt from './ApprovalPrompt';
import ClarifyQuestionsCard from './ClarifyQuestionsCard';
import {
  ChatPlanCard,
  PlanStepsRail,
  type StepActions,
  StepRunView,
  approvedTitles,
  isApprovalPrompt,
  normTitle,
  revisePrompt,
  tagRunMessage,
  taggedRun,
  untagRun,
  usePlanSteps,
} from './PlanDoc';
import ReferencePicker, { type Reference } from './ReferencePicker';
import SubagentActivityBlock from './SubagentActivityBlock';
import SubagentDetail from './SubagentDetail';
import ToolPermissionsDialog from './ToolPermissionsDialog';
import UploadFilesDialog from './UploadFilesDialog';

/** One button on a fresh chat's starter panel. */
export interface ChatStarterAction {
  label: string;
  kind: 'upload' | 'reference';
  primary?: boolean;
}

/** Icon per starter kind. A map rather than a ternary chain so adding a way to
 *  attach a document is one entry here, not a rewrite of the render. */
const STARTER_ICON: Record<ChatStarterAction['kind'], ReactNode> = {
  upload: <UploadFileOutlinedIcon sx={{ fontSize: 16 }} />,
  reference: <ArticleOutlinedIcon sx={{ fontSize: 16 }} />,
};

/** What a fresh chat needs before it can do anything useful — shown instead of
 *  the bare "send a message" placeholder. A scoped surface supplies
 *  the content; the mechanics (upload / reference dialogs, attaching to the
 *  prompt) are generic here. */
export interface ChatStarter {
  title: string;
  body: string;
  actions: ChatStarterAction[];
}

/** Groups a thread's turns for rendering: a run of consecutive role="tool"
 *  turns sharing the same meta.subagent collapses into one drill-down block
 *  (click the main agent's activity to see what a delegated subagent did),
 *  everything else renders turn-by-turn as before. */
type RenderItem =
  | { kind: 'turn'; turn: TranscriptTurn }
  | { kind: 'subagent'; name: string; turns: TranscriptTurn[] };

function groupTurns(turns: TranscriptTurn[]): RenderItem[] {
  const items: RenderItem[] = [];
  let i = 0;
  while (i < turns.length) {
    const t = turns[i];
    const subagent = t.role === 'tool' ? t.meta?.subagent : null;
    if (subagent) {
      const group: TranscriptTurn[] = [];
      while (i < turns.length && turns[i].role === 'tool' && turns[i].meta?.subagent === subagent) {
        group.push(turns[i]);
        i++;
      }
      items.push({ kind: 'subagent', name: subagent, turns: group });
    } else {
      items.push({ kind: 'turn', turn: t });
      i++;
    }
  }
  return items;
}

/** A compact collapsible row for content that belongs in the transcript but is
 *  not the answer — click to reveal it. Two kinds share this shell:
 *
 *  - `tool_result`: what a lead tool returned, shown under its call.
 *  - `reasoning`:   a reasoning model's thinking trace (Qwen 3 on Bedrock,
 *                   Claude extended thinking), shown above what it did next.
 *
 *  A tool_result is collapsed by default (it is bulky context under its call);
 *  a reasoning trace starts EXPANDED so the model's thinking is visible without
 *  a click — both stay toggleable. */
function ToolResultLine({ turn }: { turn: TranscriptTurn }) {
  const isReasoning = turn.meta?.kind === 'reasoning';
  const [open, setOpen] = useState(isReasoning);
  const text = (isReasoning ? turn.meta?.text : turn.meta?.result) ?? '';
  const tool = turn.meta?.tool;
  const label = isReasoning ? 'thinking' : `result${tool ? ` · ${tool}` : ''}`;
  return (
    <Box sx={{ display: 'flex', justifyContent: 'flex-start', mb: 0.5 }}>
      <Box sx={{ maxWidth: '92%', width: '100%' }}>
        <Box
          onClick={() => setOpen((o) => !o)}
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: 0.5,
            cursor: 'pointer',
            fontFamily: 'var(--font-mono)',
            fontSize: '0.7rem',
            color: 'var(--text-secondary)',
            bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.05))',
            borderRadius: 1,
            px: 1,
            py: 0.4,
          }}
        >
          <span>{label}</span>
          <Box sx={{ flex: 1 }} />
          <ExpandMoreIcon
            sx={{
              fontSize: 15,
              transform: open ? 'rotate(180deg)' : 'none',
              transition: 'transform 0.15s',
            }}
          />
        </Box>
        <Collapse in={open}>
          <Box
            sx={{
              mt: 0.4,
              ml: 1.5,
              p: 0.75,
              borderLeft: '2px solid var(--accent, #7c3aed)',
              fontFamily: 'var(--font-mono)',
              fontSize: '0.68rem',
              color: 'var(--text-secondary)',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
              maxHeight: 320,
              overflow: 'auto',
            }}
          >
            {text || (isReasoning ? '(no reasoning captured)' : '(empty result)')}
          </Box>
        </Collapse>
      </Box>
    </Box>
  );
}

/** Format a running USD cost. Agent turns are often fractions of a cent, so
 * two decimals would show every cheap run as "$0.00" — widen the precision for
 * small non-zero totals so the number is actually visible. */
function formatCost(usd: number): string {
  if (!usd) return '$0.00';
  if (usd < 0.01) return `$${usd.toFixed(4)}`;
  if (usd < 1) return `$${usd.toFixed(3)}`;
  return `$${usd.toFixed(2)}`;
}

const TERMINAL = new Set<ThreadState>([
  'success',
  'error',
  'cancelled',
  'idle',
  'cost_halted',
  'limit_halted',
  'awaiting_handover',
]);

export const STATE_COLOR: Record<string, string> = {
  running: '#2563eb',
  scheduled: '#2563eb',
  suspended: '#2563eb',
  success: '#16a34a',
  idle: '#16a34a',
  cancelled: '#d97706',
  awaiting_handover: '#d97706',
  limit_halted: '#d97706',
  cost_halted: '#dc2626',
  error: '#dc2626',
};

/** The readable measure the whole transcript is centred on. */
const COLUMN = 760;

// ---- Plan mode (like Claude Code's): the agent drafts a plan — nothing runs — saved
// as a doc_wiki card with gated steps; the chat renders it inline (markdown + mermaid)
// with per-step Approve / Reject, and approved steps execute in this same thread.
const PLAN_MARK = 'PLAN MODE — ';
const planPrompt = (ask: string, wikiLaui: string) =>
  `${PLAN_MARK}do not execute anything and do not create or change anything except this plan. ` +
  `You may investigate read-only (search_catalog, get_catalog_item, inspect_data) to ground it.\n\n` +
  `Write the plan as markdown: "## Context" (what and why), "## Flow" with a \`\`\`mermaid flowchart, then one ` +
  `"## Step N: <title>" section per executable step — exactly what will be created/run (SQL, tasks, items) and ` +
  `how it will be verified. If this document already has a plan, revise it and keep the titles of unchanged steps.\n` +
  `Save it with update_wiki(wiki_laui="${wikiLaui}", status="needs_review", child_content=<the plan>, ` +
  `child_summary=<one line>, steps=[<the step titles in order, exactly as their headings>]).\n` +
  `Then reply with ONE short line — the reviewer sees the plan rendered with approve buttons, so do not repeat it. ` +
  `A step runs only after the reviewer approves it.\n\nRequest: ${ask}`;

/** The agent's latest successful plan save in this transcript (update_wiki with steps). */
function latestPlan(
  turns: TranscriptTurn[],
): { turn: TranscriptTurn; wiki: string; body: string } | null {
  for (let i = turns.length - 1; i >= 0; i--) {
    const m = turns[i].meta;
    const a = m?.args as
      | { steps?: unknown; child_content?: unknown; wiki_laui?: unknown }
      | undefined;
    if (m?.kind !== 'tool_call' || m.tool !== 'update_wiki' || !Array.isArray(a?.steps)) continue;
    if (typeof a?.child_content !== 'string' || typeof a?.wiki_laui !== 'string') continue;
    const res = turns
      .slice(i + 1, i + 4)
      .find((t) => t.meta?.kind === 'tool_result' && t.meta.tool === 'update_wiki');
    if (res?.meta?.result?.includes('"status": "error"')) continue;
    return { turn: turns[i], wiki: a.wiki_laui, body: a.child_content };
  }
  return null;
}

/** Plan-mode plumbing prompts read as what the person did, not the instructions sent. */
function userLabel(content: string): { tag: string; text: string } | null {
  if (content.startsWith(PLAN_MARK))
    return { tag: 'Plan mode', text: content.split('\n\nRequest: ').pop() ?? content };
  if (content.startsWith('You are executing ')) {
    return { tag: 'Approved', text: `Run ${approvedTitles(content).join(' → ')}` };
  }
  const fb = content.match(
    /^The reviewer left \d+ change request\(s\)[\s\S]*?\n1\. On "([^"]*)": ([\s\S]*?) \[cr_laui=/,
  );
  if (fb) return { tag: 'Changes requested', text: `${fb[1]}: ${fb[2]}` };
  return null;
}

// Markdown prose styling for assistant replies. Deliberately NOT a bubble: the
// agent's answer is the page, the way Claude renders it — full width of the
// column, generous line-height, no tinted background competing with the text.
// One type scale with the design documents (MarkdownRenderer): 14px body,
// headings 15 / 17 / 20px, code in the app's mono font a step smaller.
const proseSx = {
  fontSize: '0.875rem',
  lineHeight: 1.65,
  color: 'var(--text-primary)',
  '& p': { m: 0, mb: 1.25 },
  '& p:last-child': { mb: 0 },
  '& ul, & ol': { pl: 3, mt: 0, mb: 1.25 },
  '& li': { mb: 0.5 },
  '& li > p': { mb: 0.5 },
  '& h1, & h2, & h3, & h4': { mt: 2, mb: 0.75, fontWeight: 600, lineHeight: 1.3 },
  '& h1': { fontSize: '1.25rem' },
  '& h2': { fontSize: '1.0625rem' },
  '& h3, & h4': { fontSize: '0.9375rem' },
  '& > :first-of-type': { mt: 0 },
  '& code': {
    fontFamily: 'var(--font-mono)',
    fontSize: '0.86em',
    bgcolor: 'var(--bg-tertiary)',
    borderRadius: '4px',
    px: 0.6,
    py: 0.15,
  },
  '& pre': {
    bgcolor: 'var(--bg-tertiary)',
    border: '1px solid var(--border-color)',
    borderRadius: 1.5,
    p: 1.5,
    mb: 1.25,
    overflow: 'auto',
    fontSize: '0.8rem',
    lineHeight: 1.6,
    '& code': { bgcolor: 'transparent', px: 0, fontSize: 'inherit' },
  },
  '& blockquote': {
    borderLeft: '2px solid var(--border-color, rgba(var(--color-text-base), 0.15))',
    ml: 0,
    pl: 2,
    color: 'var(--text-secondary)',
  },
  '& table': { borderCollapse: 'collapse', width: '100%', mb: 1.25, fontSize: '0.85rem' },
  '& th, & td': {
    border: '1px solid var(--border-color, rgba(var(--color-text-base), 0.1))',
    px: 1,
    py: 0.6,
    textAlign: 'left',
  },
  '& th': { bgcolor: 'var(--bg-tertiary)', fontWeight: 650 },
  '& a': { color: 'var(--accent, #7c3aed)' },
  '& hr': {
    border: 'none',
    borderTop: '1px solid var(--border-color, rgba(var(--color-text-base), 0.1))',
    my: 2,
  },
};

/** Breathing dot shown while the agent is mid-turn. */
function PulsingDot() {
  return (
    <Box
      sx={{
        width: 7,
        height: 7,
        borderRadius: '50%',
        bgcolor: 'var(--accent, #7c3aed)',
        animation: 'la-pulse 1.4s ease-in-out infinite',
        '@keyframes la-pulse': {
          '0%, 100%': { opacity: 0.25, transform: 'scale(0.85)' },
          '50%': { opacity: 1, transform: 'scale(1)' },
        },
      }}
    />
  );
}

// The user's own message: a quiet bubble, not a loud accent block — it's context
// for the reply, not the thing you came to read.
const userBubbleSx = {
  maxWidth: '85%',
  px: 1.75,
  py: 1.1,
  borderRadius: 2.5,
  bgcolor: 'var(--bg-tertiary)',
  border: '1px solid var(--border-color)',
  color: 'var(--text-primary)',
  whiteSpace: 'pre-wrap' as const,
  fontSize: '0.875rem',
  lineHeight: 1.6,
};

/** A user message; plan-mode plumbing (plan ask / approval / feedback) shows as a tagged one-liner. */
function UserBubble({ content, onOpen }: { content: string; onOpen?: () => void }) {
  const l = userLabel(content);
  if (!l) return <Box sx={userBubbleSx}>{untagRun(content)}</Box>;
  return (
    <Box sx={userBubbleSx}>
      <Chip
        label={l.tag}
        size="small"
        sx={{
          height: 18,
          fontSize: '0.6rem',
          mr: 1,
          bgcolor: 'var(--accent, #7c3aed)',
          color: '#fff',
          verticalAlign: 'middle',
        }}
      />
      {l.text}
      {onOpen && (
        <Box
          component="span"
          onClick={onOpen}
          sx={{
            ml: 1,
            fontSize: '0.75rem',
            color: 'var(--accent, #7c3aed)',
            cursor: 'pointer',
            '&:hover': { textDecoration: 'underline' },
          }}
        >
          open run tab →
        </Box>
      )}
    </Box>
  );
}

interface Props {
  agentTaskLaui: string;
  agentName?: string;
  initialThreadId?: string;
  /** Called when this conversation gets (or resumes) a thread; firstPrompt labels a new tab. */
  onThread?: (threadId: string, firstPrompt?: string) => void;
  /** Called whenever the thread state changes (drives the tab's status dot). */
  onState?: (state: ThreadState | undefined) => void;
  /** Shown instead of the bare placeholder on a fresh (threadless) chat. */
  starter?: ChatStarter;
  /** Offer the composer's upload / reference-document affordance. */
  attachments?: boolean;
  /** Required when `attachments` is set — which team's storage a new upload writes into. */
  teamLaui?: string;
}

/**
 * A single conversation: start/resume one thread, poll its transcript, push
 * mid-run, cancel. Multi-conversation (tabs, new chat, history) is owned by the
 * AgentChatTabs wrapper — this component is one matter only.
 */
export default function AgentChatSurface({
  agentTaskLaui,
  agentName,
  initialThreadId,
  onThread,
  onState,
  starter,
  attachments,
  teamLaui,
}: Props) {
  const [threadId, setThreadId] = useState<string | undefined>(initialThreadId);
  const [thread, setThread] = useState<ThreadView | null>(null);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [optimistic, setOptimistic] = useState<string[]>([]);
  const streamRef = useRef<HTMLDivElement | null>(null);
  const [pollKey, setPollKey] = useState(0); // bump to (re)start polling a thread
  const { pending: pendingActions, refresh: refreshPendingActions } =
    useThreadPendingActions(threadId);
  const [permissionsOpen, setPermissionsOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<string>('__main'); // '__main' or a subagent name
  // Files/documents attached to the NEXT message — cleared once it's sent.
  const [attached, setAttached] = useState<Reference[]>([]);
  const [attachAnchor, setAttachAnchor] = useState<HTMLElement | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [referenceOpen, setReferenceOpen] = useState(false);
  // Plan mode: the next messages ask for a plan (no execution) on this chat's plan card.
  const [planMode, setPlanMode] = useState(false);
  const [planCard, setPlanCard] = useState(''); // created this mount, before the agent first saves to it
  /** Which dialog a starter button opens — paired with STARTER_ICON above. */
  const openFor: Record<ChatStarterAction['kind'], (v: boolean) => void> = {
    upload: setUploadOpen,
    reference: setReferenceOpen,
  };

  // Dictation straight into the message box. The recogniser is built lazily
  // inside start(), so mounting the hook on every chat costs nothing until
  // someone clicks the mic.
  const speech = useSpeechRecognition();
  /** What was already typed when the mic was switched on — spoken words are
   *  appended to it rather than replacing it, so you can type half a message,
   *  dictate the rest, and type again. */
  const typedBefore = useRef('');
  const micOn = speech.listening;

  // Interim results included, not just committed ones: the words appear in the
  // box as they are spoken and firm up in place, which is the only way the box
  // reads as live. They arrive already re-guessed, so each render replaces the
  // tail rather than appending to it.
  useEffect(() => {
    if (!micOn) return;
    const spoken = [speech.transcript, speech.interim].filter(Boolean).join(' ').trim();
    if (!spoken) return;
    const base = typedBefore.current;
    setInput(base && !/\s$/.test(base) ? `${base} ${spoken}` : base + spoken);
  }, [micOn, speech.interim, speech.transcript]);

  const toggleMic = useCallback(() => {
    if (speech.listening) {
      speech.stop();
      return;
    }
    typedBefore.current = input;
    speech.setTranscript('');
    speech.start();
  }, [input, speech]);

  // Single source of truth for showing a conversation: load + poll the active
  // thread until it reaches a terminal state. Re-runs when the thread changes
  // (fresh mount / new chat) or when a send bumps pollKey (resume/push on an
  // already-finished thread). The parent keys this surface per tab/agent, so each
  // instance owns one thread's lifecycle and **a fresh mount always fetches** —
  // no manual page refresh needed. A self-cancelling setTimeout loop (not
  // setInterval) means an in-flight request from a previous run can never write
  // stale data after the effect re-runs or unmounts.
  useEffect(() => {
    if (!threadId) {
      setThread(null);
      return;
    }
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const tick = async () => {
      try {
        const view = await getThread(threadId);
        if (cancelled) return;
        setThread(view);
        setOptimistic((prev) => {
          if (!prev.length) return prev;
          const remaining = [...prev];
          for (const t of view.turns) {
            if (t.role === 'user') {
              const idx = remaining.indexOf(t.content);
              if (idx >= 0) remaining.splice(idx, 1);
            }
          }
          return remaining.length === prev.length ? prev : remaining;
        });
        if (TERMINAL.has(view.state)) {
          setBusy(false);
          return; // reached a terminal state — stop polling
        }
      } catch {
        /* transient — keep polling */
      }
      if (!cancelled) timer = setTimeout(() => void tick(), 1200);
    };
    void tick(); // immediate fetch on mount / thread change
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [threadId, pollKey]);

  // Report state up for the tab status dot.
  useEffect(() => {
    onState?.(thread?.state);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [thread?.state]);

  useEffect(() => {
    if (streamRef.current) streamRef.current.scrollTop = streamRef.current.scrollHeight;
  }, [thread, optimistic, busy]);

  // Truthful run status derived from the polled thread state — the local `busy`
  // flag only covers a send in THIS mount, so a refreshed/reopened running
  // thread would otherwise hide the cancel button and live indicators.
  const isRunning = !!thread && !TERMINAL.has(thread.state);
  const pending = busy || isRunning;

  // Send one prompt into this conversation — new thread, resume, or mid-run push.
  const dispatch = useCallback(
    async (prompt: string, sourceLauis: string[] = []) => {
      setBusy(true);
      setOptimistic((prev) => [...prev, prompt]);
      try {
        if (threadId && isRunning) {
          // Mid-run push. The state we read here can be up to a poll stale, so the
          // run may have just finished — the push endpoint detects that and starts
          // a turn itself rather than letting the message sit in the queue.
          await pushToThread(threadId, prompt);
        } else if (threadId) {
          // resume a finished thread
          await runAgentTask(agentTaskLaui, {
            prompt,
            thread_laui: threadId,
            source_wiki_lauis: sourceLauis.length ? sourceLauis : undefined,
          });
        } else {
          const res = await runAgentTask(agentTaskLaui, {
            prompt,
            source_wiki_lauis: sourceLauis.length ? sourceLauis : undefined,
          }); // brand-new thread
          setThreadId(res.thread_laui);
          onThread?.(res.thread_laui, userLabel(prompt)?.text ?? prompt);
        }
        setPollKey((k) => k + 1); // (re)start the poll loop for this thread
      } catch {
        setBusy(false);
      }
    },
    [agentTaskLaui, isRunning, onThread, threadId],
  );

  const plan = useMemo(() => latestPlan(thread?.turns ?? []), [thread?.turns]);
  const planWiki = plan?.wiki || planCard;

  // The doc a plan is saved on: this chat's existing plan card, else a new request
  // card in the agent's team (so it also shows in the Inbox with versions/comments).
  const ensurePlanCard = useCallback(
    async (ask: string) => {
      if (planWiki) return planWiki;
      const team =
        teamLaui ||
        String(
          ((await getCatalogItemById(agentTaskLaui)) as { parent_laui?: string })?.parent_laui ??
            '',
        );
      const ref = Date.now().toString(36);
      const res = await createWikiRequest({
        team_laui: team,
        source: 'chat',
        source_ref: `plan-${ref}`,
        name: `Plan: ${ask.slice(0, 60)} · ${ref}`,
        summary: ask,
      });
      if (!res.wiki_laui) throw new Error('could not create the plan document');
      setPlanCard(res.wiki_laui);
      return res.wiki_laui;
    },
    [planWiki, teamLaui, agentTaskLaui],
  );

  // Plan mode: each plan step's run gets its own tab — grouped by step, so a retry
  // (a later approval of the same step) and messages typed in that tab (tagged with
  // the run) land in the same tab; untagged user messages go back to the main tab.
  const { runs, activeRunKey, promptRun } = useMemo(() => {
    const out: { key: string; titles: string[]; turns: TranscriptTurn[] }[] = [];
    const prompts = new Map<number, string>();
    let cur: (typeof out)[number] | null = null;
    let last: string | undefined;
    for (const t of thread?.turns ?? []) {
      if (t.meta?.subagent) continue; // subagent activity keeps its own tabs
      if (t.role === 'user') {
        if (isApprovalPrompt(t.content)) {
          const titles = approvedTitles(t.content);
          cur =
            out.find((r) => r.titles.some((x) => normTitle(x) === normTitle(titles[0]))) ?? null;
          if (!cur) {
            cur = { key: `run:${t.turn_index}`, titles: [...titles], turns: [] };
            out.push(cur);
          } else {
            for (const x of titles)
              if (!cur.titles.some((y) => normTitle(y) === normTitle(x))) cur.titles.push(x);
          }
          prompts.set(t.turn_index, cur.key);
        } else {
          const k = taggedRun(t.content);
          cur = (k && out.find((r) => r.key === k)) || null;
        }
        if (cur) cur.turns.push(t);
        last = cur?.key;
      } else if (cur) cur.turns.push(t);
    }
    return { runs: out, activeRunKey: last, promptRun: prompts };
  }, [thread?.turns]);

  const send = useCallback(async () => {
    const typed = input.trim();
    if (!typed && !attached.length) return;
    // The message is about to leave and the box is about to be cleared; a mic
    // still running would start refilling it with the tail of the last sentence.
    if (speech.listening) speech.stop();
    // Reference lauis go to the agent as an explicit appendix, not folded into
    // the prose — a laui the model can call get_catalog_item on beats a name
    // it has to resolve on its own.
    const refLines = attached.map((r) => `- "${r.name}" (laui: ${r.laui})`);
    let prompt = refLines.length
      ? [typed, '', `Attached document${refLines.length === 1 ? '' : 's'}:`, ...refLines]
          .filter(Boolean)
          .join('\n')
      : typed;
    const sourceLauis = attached.map((r) => r.laui);
    const run = runs.find((r) => r.key === activeTab);
    if (run) {
      prompt = tagRunMessage(run.key, run.titles, prompt); // stays in this run's tab
    } else if (planMode) {
      try {
        const wiki = await ensurePlanCard(typed);
        prompt = planPrompt(prompt, wiki);
        sourceLauis.push(wiki);
      } catch {
        return; // toasted; keep what was typed
      }
    }
    setInput('');
    setAttached([]);
    await dispatch(prompt, sourceLauis);
  }, [input, attached, speech, planMode, ensurePlanCard, dispatch, runs, activeTab]);

  const onCancel = useCallback(async () => {
    if (!threadId) return;
    setCancelling(true);
    setCancelError(null);
    try {
      await cancelThread(threadId);
      setPollKey((k) => k + 1); // re-poll immediately instead of waiting a tick
    } catch {
      setCancelling(false);
      setCancelError('Cancel failed — try again.');
    }
  }, [threadId]);

  const state = thread?.state;
  // Cancel resolved (or the thread ended some other way) — reset the button.
  useEffect(() => {
    if (state && TERMINAL.has(state)) setCancelling(false);
  }, [state]);

  // Continue/stop decision for a thread halted on its cost ceiling.
  const [costDeciding, setCostDeciding] = useState(false);
  const onCostDecision = useCallback(
    async (decision: 'continue' | 'stop') => {
      if (!threadId) return;
      setCostDeciding(true);
      try {
        await resolveCostLimit(agentTaskLaui, threadId, decision);
        setPollKey((k) => k + 1); // resume polling (continue re-dispatches the run)
      } catch {
        /* leave the prompt up — the user can retry */
      } finally {
        setCostDeciding(false);
      }
    },
    [agentTaskLaui, threadId],
  );

  // The final answer was cut short by a tool-call/step limit — badge it.
  const limitReached = useMemo(() => {
    const turns = thread?.turns ?? [];
    for (let i = turns.length - 1; i >= 0; i--) {
      if (turns[i].role === 'assistant') return !!turns[i].meta?.limit_reached;
    }
    return false;
  }, [thread?.turns]);
  const costPrompt = useMemo(
    () => [...(thread?.turns ?? [])].reverse().find((t) => t.meta?.kind === 'cost_limit_prompt'),
    [thread?.turns],
  );

  // Out of turns / tool calls: the run is parked mid-graph, not finished — the
  // user decides whether to grant more budget and resume it.
  const [limitDeciding, setLimitDeciding] = useState(false);
  const limitPrompt = useMemo(
    () => [...(thread?.turns ?? [])].reverse().find((t) => t.meta?.kind === 'limit_prompt'),
    [thread?.turns],
  );
  const onLimitDecision = useCallback(
    async (decision: 'continue' | 'stop') => {
      if (!threadId) return;
      setLimitDeciding(true);
      try {
        const extra = Number(limitPrompt?.meta?.suggested_extra) || 10;
        await resolveLimit(
          agentTaskLaui,
          threadId,
          decision,
          limitPrompt?.meta?.reason === 'tool_calls'
            ? { extra_tool_calls: extra }
            : { extra_turns: extra },
        );
        setPollKey((k) => k + 1);
      } catch {
        /* leave the prompt up so the user can retry */
      } finally {
        setLimitDeciding(false);
      }
    },
    [agentTaskLaui, threadId, limitPrompt],
  );

  // the main tab keeps the approval lines (with "open run tab"); a run's activity
  // and the messages typed in its tab live only in that tab
  const renderItems = useMemo(() => {
    const inRun = new Set(
      runs.flatMap((r) =>
        r.turns.filter((t) => !promptRun.has(t.turn_index)).map((t) => t.turn_index),
      ),
    );
    return groupTurns((thread?.turns ?? []).filter((t) => !inRun.has(t.turn_index)));
  }, [thread?.turns, runs, promptRun]);

  const {
    steps: planSteps,
    setSteps: setPlanSteps,
    revising: planRevising,
    setRevising: setPlanRevising,
  } = usePlanSteps(plan?.wiki, thread?.turns.length ?? 0);

  // After an approval, follow the step into its tab — at once for a retry (the tab
  // exists), or as soon as the first approval's prompt lands.
  const followStep = useRef('');
  useEffect(() => {
    if (!followStep.current) return;
    const r = runs.find((x) => x.titles.some((t) => normTitle(t) === followStep.current));
    if (r) {
      setActiveTab(r.key);
      followStep.current = '';
    }
  }, [runs]);

  const planActions: StepActions = {
    steps: planSteps,
    canAct: !pending && !!threadId,
    revising: planRevising,
    onApprove: async (s, all) => {
      if (!plan) return;
      const res = await approveWikiStep(plan.wiki, s.id, { thread_laui: threadId, all });
      setPlanSteps(res.steps);
      setPlanMode(false); // approving = leaving plan mode, as in Claude Code
      followStep.current = normTitle(s.title);
      const existing = runs.find((x) => x.titles.some((t) => normTitle(t) === followStep.current));
      if (existing) {
        setActiveTab(existing.key);
        followStep.current = '';
      }
      setBusy(true);
      setPollKey((k) => k + 1);
    },
    onReject: async (s, feedback) => {
      if (!plan) return;
      const res = await createCR(plan.wiki, { anchor: s.title, instruction: feedback });
      if (!res.cr_laui) return;
      setPlanRevising((prev) => new Set(prev).add(normTitle(s.title)));
      setActiveTab('__main');
      await dispatch(
        revisePrompt(
          plan.wiki,
          [{ laui: res.cr_laui, anchor: s.title, instruction: feedback }],
          true,
        ),
      );
    },
    onViewRun: (s) => {
      const r = [...runs]
        .reverse()
        .find((x) => x.titles.some((t) => normTitle(t) === normTitle(s.title)));
      if (r) setActiveTab(r.key);
    },
  };
  const runDone = (r: (typeof runs)[number]) => {
    const st = r.titles.map(
      (t) => planSteps.find((s) => normTitle(s.title) === normTitle(t))?.status,
    );
    return st.some((x) => x === 'failed')
      ? 'failed'
      : st.every((x) => x === 'done')
        ? 'done'
        : 'live';
  };
  const flowNodes = useMemo(
    () => buildFlow(thread?.turns ?? [], state, pending, agentName ?? 'Lead'),
    [thread?.turns, state, pending, agentName],
  );

  // Each delegated subagent gets its own tab (in first-delegation order); its
  // full activity lives there so the main tab stays the lead's conversation.
  const subagentNames = useMemo(() => {
    const seen: string[] = [];
    for (const t of thread?.turns ?? []) {
      const s = t.meta?.subagent;
      if (s && !seen.includes(s)) seen.push(s);
    }
    return seen;
  }, [thread?.turns]);
  const subagentTurns = useMemo(() => {
    const map: Record<string, TranscriptTurn[]> = {};
    for (const t of thread?.turns ?? []) {
      const s = t.meta?.subagent;
      if (s) (map[s] ??= []).push(t);
    }
    return map;
  }, [thread?.turns]);
  // If the active tab's subagent disappears (new thread), fall back to main.
  useEffect(() => {
    if (
      activeTab !== '__main' &&
      !subagentNames.includes(activeTab) &&
      !runs.some((r) => r.key === activeTab)
    ) {
      setActiveTab('__main');
    }
  }, [activeTab, subagentNames, runs]);
  // Done reflects the LATEST delegation, not the first: a subagent delegated to
  // repeatedly (one pass per section, several rounds each) is "done" only when
  // its most recent delegation has ended — i.e. a subagent_end appears after the
  // last subagent_start. `.some()` here would flip the badge green the moment the
  // first of many delegations finished and never move again.
  const subagentDone = (name: string) => {
    const ts = subagentTurns[name] ?? [];
    let lastStart = -1;
    let lastEnd = -1;
    for (let i = 0; i < ts.length; i++) {
      const k = ts[i].meta?.kind;
      if (k === 'subagent_start') lastStart = i;
      else if (k === 'subagent_end') lastEnd = i;
    }
    return lastEnd > lastStart;
  };

  return (
    <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      {/* Header */}
      <Box
        sx={{
          px: 2.5,
          py: 1,
          borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
          display: 'flex',
          alignItems: 'center',
          gap: 1.5,
        }}
      >
        <Typography sx={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-primary)' }}>
          {agentName ?? 'Agent'}
        </Typography>
        {state && (
          <Chip
            label={state}
            size="small"
            sx={{
              height: 20,
              fontSize: '0.68rem',
              fontWeight: 600,
              color: '#fff',
              bgcolor: STATE_COLOR[state] ?? '#6b7280',
            }}
          />
        )}
        {thread && (
          <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
            {formatCost(thread.total_cost_usd)}
          </Typography>
        )}
        {/* A run that dies before its first reply leaves an empty transcript, so
            the chip is the ONLY thing on screen — without the reason beside it
            the user's next move is to ask an engineer to grep the logs. */}
        {state === 'error' && thread?.error && (
          <Tooltip title={thread.error}>
            <Typography
              noWrap
              sx={{ fontSize: '0.72rem', color: '#dc2626', maxWidth: 460, cursor: 'default' }}
            >
              {thread.error}
            </Typography>
          </Tooltip>
        )}
        <Box sx={{ flex: 1 }} />
        {cancelError && (
          <Typography sx={{ fontSize: '0.7rem', color: '#dc2626' }}>{cancelError}</Typography>
        )}
        {(isRunning || busy) &&
          (cancelling ? (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, color: '#d97706' }}>
              <CircularProgress size={14} thickness={6} sx={{ color: '#d97706' }} />
              <Typography sx={{ fontSize: '0.72rem' }}>Cancelling…</Typography>
            </Box>
          ) : (
            <Tooltip title="Cancel run">
              <IconButton size="small" onClick={() => void onCancel()} sx={{ color: '#d97706' }}>
                <StopCircleOutlinedIcon sx={{ fontSize: 20 }} />
              </IconButton>
            </Tooltip>
          ))}
        <Tooltip title="Tool permissions & subagents">
          <IconButton
            size="small"
            onClick={() => setPermissionsOpen(true)}
            sx={{ color: 'var(--text-secondary)' }}
          >
            <SettingsOutlinedIcon sx={{ fontSize: 18 }} />
          </IconButton>
        </Tooltip>
      </Box>
      {permissionsOpen && (
        <ToolPermissionsDialog
          agentTaskLaui={agentTaskLaui}
          agentName={agentName}
          open={permissionsOpen}
          onClose={() => setPermissionsOpen(false)}
        />
      )}
      <AgentFlowStrip nodes={flowNodes} />

      {/* Tabs: main conversation + one per approved plan run + one per delegated subagent */}
      {(subagentNames.length > 0 || runs.length > 0) && (
        <Tabs
          value={activeTab}
          onChange={(_e, v) => setActiveTab(v)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{
            minHeight: 36,
            borderBottom: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
            '& .MuiTab-root': { minHeight: 36, textTransform: 'none', fontSize: '0.78rem', py: 0 },
          }}
        >
          <Tab value="__main" label={agentName ?? 'Main agent'} />
          {runs.map((r) => {
            const st = runDone(r);
            return (
              <Tab
                key={r.key}
                value={r.key}
                iconPosition="start"
                icon={<PlayCircleOutlineIcon sx={{ fontSize: 15 }} />}
                label={
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, maxWidth: 220 }}>
                    <Box
                      component="span"
                      sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                    >
                      {r.titles.length > 1
                        ? `${r.titles[0]} +${r.titles.length - 1}`
                        : (r.titles[0] ?? 'Approved run')}
                    </Box>
                    <Box
                      component="span"
                      sx={{
                        fontSize: '0.6rem',
                        color: st === 'done' ? '#16a34a' : st === 'failed' ? '#dc2626' : '#2563eb',
                      }}
                    >
                      {st === 'done' ? '✓' : st === 'failed' ? '✕' : '•'}
                    </Box>
                  </Box>
                }
              />
            );
          })}
          {subagentNames.map((n) => (
            <Tab
              key={n}
              value={n}
              iconPosition="start"
              icon={<SmartToyOutlinedIcon sx={{ fontSize: 15 }} />}
              label={
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                  {n}
                  {subagentDone(n) ? (
                    <Box component="span" sx={{ fontSize: '0.6rem', color: '#16a34a' }}>
                      ✓
                    </Box>
                  ) : pending ? (
                    <Box component="span" sx={{ fontSize: '0.6rem', color: '#2563eb' }}>
                      •
                    </Box>
                  ) : null}
                </Box>
              }
            />
          ))}
        </Tabs>
      )}

      {/* Stream — centred on a readable measure, like a document. */}
      <Box sx={{ flex: 1, minHeight: 0, display: 'flex' }}>
        <Box
          ref={streamRef}
          sx={{
            flex: 1,
            minWidth: 0,
            overflow: 'auto',
            px: 3,
            py: 3,
            '& > *': { maxWidth: COLUMN, mx: 'auto' },
          }}
        >
          {activeTab.startsWith('run:') ? (
            (() => {
              const r = runs.find((x) => x.key === activeTab);
              return r ? (
                <StepRunView
                  titles={r.titles}
                  turns={r.turns}
                  steps={planSteps}
                  running={pending && r.key === activeRunKey}
                  queued={optimistic.filter((c) => taggedRun(c) === r.key)}
                />
              ) : null;
            })()
          ) : activeTab !== '__main' ? (
            <SubagentDetail
              name={activeTab}
              turns={subagentTurns[activeTab] ?? []}
              running={pending}
            />
          ) : !thread?.turns?.length && !optimistic.length ? (
            starter ? (
              <Box sx={{ mt: 2 }}>
                <Typography
                  sx={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text-primary)', mb: 0.75 }}
                >
                  {starter.title}
                </Typography>
                <Typography
                  sx={{
                    fontSize: '0.85rem',
                    color: 'var(--text-secondary)',
                    mb: 2,
                    lineHeight: 1.6,
                  }}
                >
                  {starter.body}
                </Typography>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                  {starter.actions.map((a, i) => (
                    <Button
                      key={i}
                      variant={a.primary ? 'contained' : 'outlined'}
                      size="small"
                      startIcon={STARTER_ICON[a.kind]}
                      onClick={() => openFor[a.kind](true)}
                      sx={{
                        textTransform: 'none',
                        ...(a.primary
                          ? { bgcolor: 'var(--accent, #7c3aed)' }
                          : { borderColor: 'var(--border-color)', color: 'var(--text-primary)' }),
                      }}
                    >
                      {a.label}
                    </Button>
                  ))}
                </Box>
              </Box>
            ) : (
              <Typography sx={{ color: 'var(--text-secondary)', fontSize: '0.85rem', mt: 2 }}>
                Send a message to start the conversation.
              </Typography>
            )
          ) : (
            <>
              {renderItems.map((item, idx) => {
                if (item.kind === 'subagent') {
                  // Inline, expand-in-place activity block — click its header to see
                  // every tool call and the result without leaving the main thread.
                  // "Open tab" still switches to the subagent's own dedicated tab
                  // (SubagentDetail) for the full-width view.
                  const done = item.turns.some((t) => t.meta?.kind === 'subagent_end');
                  const live = !done && pending;
                  return (
                    <Box
                      key={`sub-${item.turns[0]?.thread_laui}-${item.turns[0]?.turn_index}-${idx}`}
                    >
                      <SubagentActivityBlock
                        subagentName={item.name}
                        turns={item.turns}
                        running={live}
                      />
                      <Box
                        onClick={() => setActiveTab(item.name)}
                        sx={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 0.25,
                          mt: 0.25,
                          cursor: 'pointer',
                          '&:hover': { textDecoration: 'underline' },
                        }}
                      >
                        <Typography sx={{ fontSize: '0.68rem', color: 'var(--accent, #7c3aed)' }}>
                          open tab
                        </Typography>
                        <ChevronRightIcon sx={{ fontSize: 14, color: 'var(--accent, #7c3aed)' }} />
                      </Box>
                    </Box>
                  );
                }
                const t = item.turn;
                if (plan && t === plan.turn) {
                  // plan mode: the plan the agent just saved, rendered with step approvals
                  return (
                    <ChatPlanCard
                      key={`plan-${t.thread_laui}-${t.turn_index}`}
                      body={plan.body}
                      note={pending ? 'the agent is working' : undefined}
                      {...planActions}
                    />
                  );
                }
                if (t.role === 'tool') {
                  if (t.meta?.kind === 'tool_result' || t.meta?.kind === 'reasoning') {
                    // a lead tool's result (collapsed under its call), or a
                    // reasoning model's thinking trace (collapsed above what it
                    // did next) — same collapsible row, different label/body
                    return <ToolResultLine key={`${t.thread_laui}-${t.turn_index}`} turn={t} />;
                  }
                  if (t.meta?.kind === 'clarify' && t.meta.questions?.length) {
                    // The agent wasn't confident enough to decide on its own —
                    // hand the reviewer a one-click-or-type-your-own card. Answers
                    // go back as a normal chat message (pushToThread), never
                    // applied directly from here.
                    return (
                      <Box
                        key={`${t.thread_laui}-${t.turn_index}`}
                        sx={{ maxWidth: '92%', mb: 0.75 }}
                      >
                        <ClarifyQuestionsCard
                          questions={t.meta.questions}
                          threadLaui={t.thread_laui}
                          title={t.meta.title}
                        />
                      </Box>
                    );
                  }
                  if (t.meta?.kind === 'todos' && t.meta.todos?.length) {
                    // the deep engine's plan — a compact checklist, always showing
                    // the latest state of the todo list at that point in the run
                    return (
                      <Box
                        key={`${t.thread_laui}-${t.turn_index}`}
                        sx={{
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 0.25,
                          mb: 0.75,
                          maxWidth: '92%',
                          bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.04))',
                          borderRadius: 1,
                          px: 1.25,
                          py: 0.75,
                        }}
                      >
                        <Typography
                          sx={{
                            fontSize: '0.68rem',
                            fontWeight: 700,
                            color: 'var(--text-secondary)',
                          }}
                        >
                          PLAN
                        </Typography>
                        {t.meta.todos.map((td, i) => (
                          <Typography
                            key={i}
                            sx={{
                              fontSize: '0.75rem',
                              color:
                                td.status === 'completed'
                                  ? 'var(--text-secondary)'
                                  : 'var(--text-primary)',
                              textDecoration: td.status === 'completed' ? 'line-through' : 'none',
                            }}
                          >
                            {td.status === 'completed'
                              ? '[x]'
                              : td.status === 'in_progress'
                                ? '[~]'
                                : '[ ]'}{' '}
                            {td.content}
                          </Typography>
                        ))}
                      </Box>
                    );
                  }
                  // live activity: what the agent is doing (an MCP tool call)
                  return (
                    <Box
                      key={`${t.thread_laui}-${t.turn_index}`}
                      sx={{ display: 'flex', justifyContent: 'flex-start', mb: 0.5 }}
                    >
                      <Box
                        sx={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '0.7rem',
                          color: 'var(--text-secondary)',
                          bgcolor: 'var(--bg-secondary, rgba(var(--color-text-base), 0.05))',
                          borderRadius: 1,
                          px: 1,
                          py: 0.4,
                          maxWidth: '92%',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                        }}
                        title={t.content}
                      >
                        {t.content}
                      </Box>
                    </Box>
                  );
                }
                if (t.role === 'system') {
                  // A note from the platform, not the agent — must never render as
                  // an agent bubble (e.g. "the worker stopped responding").
                  return (
                    <Box
                      key={`${t.thread_laui}-${t.turn_index}`}
                      sx={{ display: 'flex', justifyContent: 'center', mb: 1.5 }}
                    >
                      <Typography
                        sx={{
                          fontSize: '0.72rem',
                          color: '#d97706',
                          bgcolor: 'rgba(217,119,6,0.08)',
                          border: '1px solid rgba(217,119,6,0.3)',
                          borderRadius: 1,
                          px: 1.25,
                          py: 0.5,
                          maxWidth: '92%',
                        }}
                      >
                        {t.content}
                      </Typography>
                    </Box>
                  );
                }
                const mine = t.role === 'user';
                // User → quiet right-aligned bubble. Assistant → full-column prose
                // under a small byline, so long answers read like a document.
                return mine ? (
                  <Box
                    key={`${t.thread_laui}-${t.turn_index}`}
                    sx={{ display: 'flex', justifyContent: 'flex-end', mb: 3 }}
                  >
                    <UserBubble
                      content={t.content}
                      onOpen={
                        promptRun.has(t.turn_index)
                          ? () => setActiveTab(promptRun.get(t.turn_index)!)
                          : undefined
                      }
                    />
                  </Box>
                ) : (
                  <Box key={`${t.thread_laui}-${t.turn_index}`} sx={{ mb: 3 }}>
                    <Typography
                      sx={{
                        fontSize: '0.7rem',
                        fontWeight: 600,
                        color: 'var(--text-secondary)',
                        letterSpacing: '0.02em',
                        mb: 0.75,
                      }}
                    >
                      {agentName ?? 'Assistant'}
                    </Typography>
                    <Box sx={proseSx}>
                      <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ pre: MarkdownPre }}>
                        {t.content}
                      </ReactMarkdown>
                    </Box>
                  </Box>
                );
              })}
              {optimistic
                .filter((c) => !taggedRun(c))
                .map((c, i) => (
                  <Box
                    key={`opt-${i}`}
                    sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', mb: 3 }}
                  >
                    <Box sx={{ opacity: 0.6 }}>
                      <UserBubble content={c} />
                    </Box>
                    {isRunning && (
                      <Typography
                        sx={{ fontSize: '0.65rem', color: 'var(--text-secondary)', mt: 0.5 }}
                      >
                        sent to running agent
                      </Typography>
                    )}
                  </Box>
                ))}
              {pending && (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 3 }}>
                  <PulsingDot />
                  <Typography sx={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
                    {agentName ?? 'Assistant'} is working…
                  </Typography>
                </Box>
              )}
            </>
          )}
          {activeTab === '__main' && state === 'cancelled' && (
            <Typography sx={{ fontSize: '0.72rem', color: '#d97706', mt: 0.5 }}>
              Run cancelled — partial reply saved above.
            </Typography>
          )}
          {activeTab === '__main' && state === 'success' && limitReached && (
            <Typography sx={{ fontSize: '0.72rem', color: '#d97706', mt: 0.5 }}>
              Finished early — run limit reached. Raise the limit in settings to let it run longer.
            </Typography>
          )}
          {activeTab === '__main' && state === 'limit_halted' && threadId && (
            <Box
              sx={{
                mt: 1,
                p: 1.25,
                borderRadius: 1.5,
                border: '1px solid rgba(217,119,6,0.35)',
                bgcolor: 'rgba(217,119,6,0.06)',
                display: 'flex',
                alignItems: 'center',
                gap: 1,
                flexWrap: 'wrap',
              }}
            >
              <Typography
                sx={{ fontSize: '0.78rem', color: 'var(--text-primary)', flex: 1, minWidth: 220 }}
              >
                {limitPrompt?.meta?.reason === 'tool_calls'
                  ? `Tool-call budget reached (${limitPrompt?.meta?.limit ?? '?'} calls).`
                  : `Step limit reached (${limitPrompt?.meta?.limit ?? '?'} turns).`}{' '}
                The agent is paused mid-task — give it more and carry on?
              </Typography>
              <Button
                size="small"
                variant="contained"
                disabled={limitDeciding}
                onClick={() => void onLimitDecision('continue')}
                sx={{ textTransform: 'none', bgcolor: 'var(--accent, #7c3aed)' }}
              >
                Continue (+{Number(limitPrompt?.meta?.suggested_extra) || 10}{' '}
                {limitPrompt?.meta?.reason === 'tool_calls' ? 'calls' : 'turns'})
              </Button>
              <Button
                size="small"
                variant="outlined"
                color="inherit"
                disabled={limitDeciding}
                onClick={() => void onLimitDecision('stop')}
                sx={{ textTransform: 'none' }}
              >
                Stop here
              </Button>
            </Box>
          )}
          {activeTab === '__main' && state === 'cost_halted' && threadId && (
            <Box
              sx={{
                mt: 1,
                p: 1.25,
                borderRadius: 1.5,
                border: '1px solid rgba(220,38,38,0.35)',
                bgcolor: 'rgba(220,38,38,0.06)',
                display: 'flex',
                alignItems: 'center',
                gap: 1,
                flexWrap: 'wrap',
              }}
            >
              <Typography
                sx={{ fontSize: '0.78rem', color: 'var(--text-primary)', flex: 1, minWidth: 200 }}
              >
                Cost limit reached
                {costPrompt?.meta?.spent != null && costPrompt?.meta?.ceiling != null
                  ? ` — $${Number(costPrompt.meta.spent).toFixed(2)} spent of the $${Number(
                      costPrompt.meta.ceiling,
                    ).toFixed(2)} ceiling`
                  : ''}
                . Continue anyway?
              </Typography>
              <Button
                size="small"
                variant="contained"
                disabled={costDeciding}
                onClick={() => void onCostDecision('continue')}
                sx={{ textTransform: 'none', bgcolor: 'var(--accent, #7c3aed)' }}
              >
                Continue (ignore limit)
              </Button>
              <Button
                size="small"
                variant="outlined"
                color="inherit"
                disabled={costDeciding}
                onClick={() => void onCostDecision('stop')}
                sx={{ textTransform: 'none' }}
              >
                Stop here
              </Button>
            </Box>
          )}
          {activeTab === '__main' &&
            state === 'awaiting_handover' &&
            threadId &&
            !!thread?.pending_approvals?.length && (
              <ApprovalPrompt
                agentTaskLaui={agentTaskLaui}
                threadId={threadId}
                actions={thread.pending_approvals}
                onResolved={() => setPollKey((k) => k + 1)}
              />
            )}
          {activeTab === '__main' && pendingActions.length > 0 && (
            <Box sx={{ my: 1, maxWidth: '92%' }}>
              <Typography
                sx={{
                  fontSize: '0.72rem',
                  fontWeight: 700,
                  color: '#ea580c',
                  mb: 0.5,
                }}
              >
                {pendingActions.length} action{pendingActions.length > 1 ? 's' : ''} need your
                decision — nothing runs until you approve.
              </Typography>
              {pendingActions.map((a) => (
                <PendingActionCard
                  key={a.laui}
                  action={a}
                  onResolved={() => refreshPendingActions()}
                />
              ))}
            </Box>
          )}
        </Box>
        {/* Plan mode: the plan's steps beside the conversation — approve from here too */}
        {plan && (
          <Box
            sx={{
              width: 320,
              flexShrink: 0,
              overflow: 'auto',
              borderLeft: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
            }}
          >
            <PlanStepsRail
              {...planActions}
              wikiLaui={plan.wiki}
              turns={thread?.turns ?? []}
              onShowPlan={() => setActiveTab('__main')}
            />
          </Box>
        )}
      </Box>

      {/* Input */}
      <Box
        sx={{
          borderTop: '1px solid var(--border-color, rgba(var(--color-text-base), 0.08))',
          px: 3,
          '& > *': { maxWidth: COLUMN, mx: 'auto' },
        }}
      >
        {attachments && attached.length > 0 && (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, pt: 1.25 }}>
            {attached.map((r) => (
              <Chip
                key={r.laui}
                size="small"
                icon={<ArticleOutlinedIcon sx={{ fontSize: 14 }} />}
                label={r.name}
                onDelete={() => setAttached((prev) => prev.filter((x) => x.laui !== r.laui))}
              />
            ))}
          </Box>
        )}
        <Box
          sx={{
            py: 1.5,
            display: 'flex',
            gap: 0.5,
            alignItems: 'flex-end',
          }}
        >
          {attachments && (
            <>
              <Tooltip title="Attach a document">
                <IconButton
                  size="small"
                  onClick={(e) => setAttachAnchor(e.currentTarget)}
                  sx={{ mb: 0.25, color: 'var(--text-secondary)' }}
                >
                  <AttachFileOutlinedIcon sx={{ fontSize: 19 }} />
                </IconButton>
              </Tooltip>
              <Menu
                anchorEl={attachAnchor}
                open={Boolean(attachAnchor)}
                onClose={() => setAttachAnchor(null)}
              >
                <MenuItem
                  onClick={() => {
                    setAttachAnchor(null);
                    setUploadOpen(true);
                  }}
                  sx={{ fontSize: '0.85rem' }}
                >
                  Upload a document
                </MenuItem>
                <MenuItem
                  onClick={() => {
                    setAttachAnchor(null);
                    setReferenceOpen(true);
                  }}
                  sx={{ fontSize: '0.85rem' }}
                >
                  Reference an existing document
                </MenuItem>
              </Menu>
            </>
          )}
          <Tooltip
            title={
              planMode
                ? 'Plan mode is on: the agent writes a plan with a diagram for you to approve step by step — nothing runs until you approve'
                : 'Plan mode: plan first, approve each step before it runs'
            }
          >
            <IconButton
              size="small"
              onClick={() => setPlanMode((v) => !v)}
              sx={{
                mb: 0.25,
                borderRadius: 2,
                px: 1,
                gap: 0.5,
                fontSize: '0.75rem',
                fontWeight: 600,
                color: planMode ? '#fff' : 'var(--text-secondary)',
                bgcolor: planMode ? 'var(--accent, #7c3aed)' : 'transparent',
                '&:hover': { bgcolor: planMode ? 'var(--accent, #7c3aed)' : 'var(--bg-tertiary)' },
              }}
            >
              <AssignmentOutlinedIcon sx={{ fontSize: 17 }} />
              Plan
            </IconButton>
          </Tooltip>
          <TextField
            multiline
            minRows={1}
            maxRows={6}
            fullWidth
            size="small"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              activeTab.startsWith('run:')
                ? 'Message about this step — the reply stays in this tab…'
                : planMode
                  ? 'Describe what to plan — you approve each step before it runs…'
                  : pending
                    ? 'Message the agent while it works…'
                    : 'Type a message…'
            }
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void send();
              }
            }}
            sx={{
              flex: 1,
              '& .MuiInputBase-input': { fontSize: '0.9rem', lineHeight: 1.6 },
              '& .MuiOutlinedInput-root': {
                borderRadius: 3,
                bgcolor: 'var(--bg-tertiary)',
                '& fieldset': { borderColor: 'var(--border-color)' },
                // The multiline input is a column; the adornment would otherwise
                // stretch and centre itself against however many lines are typed.
                alignItems: 'flex-end',
                pr: 0.5,
              },
            }}
            slotProps={{
              input: {
                // Dictation is not an attachment — it is a way of typing, so it
                // lives inside the box it fills rather than behind the paperclip's
                // "attach a document" menu. What it produces is a message; turning
                // a dictation into a document is an agent's job.
                endAdornment: speech.supported ? (
                  <InputAdornment position="end" sx={{ alignSelf: 'flex-end', mb: 0.25 }}>
                    <Tooltip title={micOn ? 'Stop dictating' : 'Dictate your message'}>
                      <IconButton
                        size="small"
                        onClick={toggleMic}
                        sx={{ color: micOn ? '#ef4444' : 'var(--text-secondary)' }}
                      >
                        {micOn ? (
                          <StopCircleOutlinedIcon
                            sx={{
                              fontSize: 19,
                              animation: 'la-mic-pulse 1.4s ease-in-out infinite',
                              '@keyframes la-mic-pulse': {
                                '0%, 100%': { opacity: 1 },
                                '50%': { opacity: 0.3 },
                              },
                            }}
                          />
                        ) : (
                          <MicNoneOutlinedIcon sx={{ fontSize: 19 }} />
                        )}
                      </IconButton>
                    </Tooltip>
                  </InputAdornment>
                ) : undefined,
              },
            }}
          />
          <Button
            variant="contained"
            onClick={() => void send()}
            disabled={!input.trim() && !attached.length}
            sx={{
              minWidth: 0,
              width: 38,
              height: 38,
              p: 0,
              borderRadius: '50%',
              mb: 0.25,
              bgcolor: 'var(--accent, #7c3aed)',
              '&.Mui-disabled': { bgcolor: 'var(--border-color)', color: 'var(--text-disabled)' },
            }}
          >
            <SendIcon sx={{ fontSize: 17 }} />
          </Button>
        </Box>
        {/* Only when something went wrong. That the mic is on is already said by
            the pulsing stop icon in the box, and the words land in the box
            itself — a running commentary under it says nothing you cannot see. */}
        {speech.error && (
          <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)', pb: 1 }}>
            {speech.error.message}
          </Typography>
        )}
      </Box>

      {attachments && uploadOpen && teamLaui && (
        <UploadFilesDialog
          teamLaui={teamLaui}
          threadLaui={threadId}
          onClose={() => setUploadOpen(false)}
          onUploaded={(files) => {
            setAttached((prev) => [...prev, ...files.map((f) => ({ laui: f.laui, name: f.name }))]);
            setUploadOpen(false);
          }}
        />
      )}
      {attachments && (
        <ReferencePicker
          open={referenceOpen}
          onClose={() => setReferenceOpen(false)}
          already={attached.map((r) => r.laui)}
          onPick={(refs) => setAttached((prev) => [...prev, ...refs])}
        />
      )}
    </Box>
  );
}
