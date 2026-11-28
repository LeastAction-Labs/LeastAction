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
  }),
});

function AgentsRouteComponent() {
  const { laui, thread, view, team, folder, card, tab } = Route.useSearch();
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
      attachments
      onSelect={(nextLaui, nextThread) =>
        void navigate({ search: (prev) => ({ ...prev, laui: nextLaui, thread: nextThread }) })
      }
      onPickAgent={(nextLaui, nextTeam) =>
        void navigate({
          search: (prev) => ({
            ...prev,
            laui: nextLaui,
            thread: undefined,
            team: nextTeam,
            card: undefined,
          }),
        })
      }
      onViewChange={(nextView) =>
        void navigate({ search: (prev) => ({ ...prev, view: nextView }) })
      }
      onScrollNav={(partial) => void navigate({ search: (prev) => ({ ...prev, ...partial }) })}
    />
  );
}
