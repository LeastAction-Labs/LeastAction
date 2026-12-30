/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */

/** The parts of an agent_action that say where it is reviewed. */
export interface ActionRef {
  laui: string;
  agent_task_laui?: string;
  source_wiki_laui?: string;
  thread_laui?: string;
}

/** The parts of an inbox card needed to open it. */
export interface CardRef {
  laui: string;
  kind?: string;
  team_laui?: string;
  is_deleted?: boolean;
}

/** `/agents` search params that show one action in context. */
export interface ActionTarget {
  view: 'mailbox' | 'config' | 'actions';
  action: string;
  team?: string;
  folder?: string;
  card?: string;
  tab?: string;
  laui?: string;
  thread?: string;
}

export interface TargetLookups {
  /** The card, or null when it does not exist or cannot be opened. */
  getCard: (laui: string) => Promise<CardRef | null>;
  /** The card a conversation is linked to, for actions that carry no card. */
  findCardByThread: (threadLaui: string) => Promise<CardRef | null>;
  /** The team an agent belongs to. */
  teamOf: (agentLaui?: string) => string | undefined;
}

/**
 * Where to review an action: its inbox item, else the conversation that queued it,
 * else the Agent actions queue.
 */
export async function resolveActionTarget(
  action: ActionRef,
  { getCard, findCardByThread, teamOf }: TargetLookups,
): Promise<ActionTarget> {
  const agentTeam = teamOf(action.agent_task_laui);
  let card = action.source_wiki_laui ? await getCard(action.source_wiki_laui) : null;
  if ((!card || card.is_deleted) && action.thread_laui) {
    card = await findCardByThread(action.thread_laui);
  }
  if (card && !card.is_deleted) {
    return {
      view: 'mailbox',
      action: action.laui,
      team: card.team_laui || agentTeam,
      folder: card.kind === 'knowledge' ? 'documents' : 'inbox',
      card: card.laui,
      tab: 'details',
    };
  }
  if (action.thread_laui && action.agent_task_laui) {
    return {
      view: 'config',
      action: action.laui,
      team: agentTeam,
      laui: action.agent_task_laui,
      thread: action.thread_laui,
    };
  }
  return { view: 'actions', action: action.laui, team: agentTeam };
}

/** Pretty-print an action's captured arguments; falls back to the raw text. */
export function formatCallArgs(callArgs?: string): string {
  if (!callArgs) return '';
  try {
    return JSON.stringify(JSON.parse(callArgs), null, 2);
  } catch {
    return callArgs;
  }
}
