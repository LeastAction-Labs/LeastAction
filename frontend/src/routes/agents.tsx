/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { createFileRoute } from '@tanstack/react-router';

import AgentExplorer from '@/screens/AgentExplorer';

export const Route = createFileRoute('/agents')({
  component: AgentsRouteComponent,
  validateSearch: (search: Record<string, unknown>) => ({
    laui: typeof search.laui === 'string' ? search.laui : undefined,
    thread: typeof search.thread === 'string' ? search.thread : undefined,
    // `mailbox` is the unified surface; inbox/scroll/library are aliases for old links.
    view:
      search.view === 'config'
        ? ('config' as const)
        : search.view === 'actions'
          ? ('actions' as const)
          : search.view === 'mailbox' ||
              search.view === 'inbox' ||
              search.view === 'scroll' ||
              search.view === 'library'
            ? ('mailbox' as const)
            : ('config' as const),
    // Mailbox deep-link: team / folder / card / detail tab. `tag` kept as an alias
    // that maps to the tag: folder key for old links.
    team: typeof search.team === 'string' ? search.team : undefined,
    folder:
      typeof search.folder === 'string'
        ? search.folder
        : typeof search.tag === 'string'
          ? `tag:${search.tag}`
          : undefined,
    card: typeof search.card === 'string' ? search.card : undefined,
    tab: typeof search.tab === 'string' ? search.tab : undefined,
    // One agent action. On its own (`/agents?action=<laui>`) it is resolved to the
    // inbox item or chat where it is reviewed.
    action: typeof search.action === 'string' ? search.action : undefined,
  }),
});

function AgentsRouteComponent() {
  const { laui, thread, view, team, folder, card, tab, action } = Route.useSearch();
  const navigate = Route.useNavigate();

  return (
    <AgentExplorer
      agentTaskLaui={laui}
      threadId={thread}
      view={view}
      team={team}
      folder={folder}
      card={card}
      docTab={tab}
      actionLaui={action}
      attachments
      onSelect={(nextLaui, nextThread) =>
        void navigate({ search: (prev) => ({ ...prev, laui: nextLaui, thread: nextThread, action: undefined }) })
      }
      onPickAgent={(nextLaui, nextTeam) =>
        void navigate({
          search: (prev) => ({
            ...prev,
            laui: nextLaui,
            thread: undefined,
            team: nextTeam,
            card: undefined,
            action: undefined,
          }),
        })
      }
      onViewChange={(nextView) =>
        void navigate({ search: (prev) => ({ ...prev, view: nextView, action: undefined }) })
      }
      onScrollNav={(partial) =>
        void navigate({
          search: (prev) => ({
            ...prev,
            ...partial,
            // the highlighted action belongs to the open card; switching its tabs keeps it
            action: 'card' in partial || 'folder' in partial ? undefined : prev.action,
          }),
        })
      }
      onOpenTarget={(target, replace) =>
        void navigate({
          replace,
          search: (prev) => ({
            ...prev,
            folder: undefined,
            card: undefined,
            tab: undefined,
            thread: undefined,
            ...target,
          }),
        })
      }
    />
  );
}
