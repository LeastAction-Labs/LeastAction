/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useState } from 'react';

import { getChildCatalogNodesByType, searchCatalogItems } from '@/services/catalog.service';

import { type DocWikiCard, cardKind } from './scrollFeedShared';

/** One `<team>/tags/<tag>` label folder + the cards soft-linked under it. */
export interface TagGroup {
  laui: string;
  name: string;
  cards: DocWikiCard[];
}

export interface MailboxData {
  /** kind !== knowledge — the Inbox (request cards). */
  requests: DocWikiCard[];
  /** kind === knowledge (full + metadata) — the Documents folder. */
  knowledge: DocWikiCard[];
  /** the team's labels (`tags/*`), each with its member cards. */
  tagGroups: TagGroup[];
  loading: boolean;
  tagsLoading: boolean;
  reload: () => void;
}

// Union of the ScrollFeed + KnowledgeLibrary projections — one read serves both.
const PROJECTION = [
  'name',
  'description',
  'summary',
  'kind',
  'status',
  'tag',
  'tags',
  'source',
  'source_ref',
  'source_url',
  'source_kind',
  'content_mode',
  'collection_name',
  'doc_count',
  'chunk_count',
  'email_subject',
  'email_from',
  'email_to',
  'email_cc',
  'email_date',
  'thread_laui',
  'assigned_agent_laui',
  'latest_version_laui',
  'source_wiki_laui',
  'parent_laui',
  'created_at',
];

const nodesToCards = (r: { items?: { item: unknown }[] }): DocWikiCard[] =>
  (r.items ?? []).map((n) => n.item as DocWikiCard);

const byNewest = (a: DocWikiCard, b: DocWikiCard) =>
  String(b.created_at ?? '').localeCompare(String(a.created_at ?? ''));

/**
 * Loads one team's Mailbox contents — the `folder.ai` children's `doc_wiki` cards,
 * split into Inbox (requests) vs Documents (knowledge), plus the `tags/*` label
 * groups. Replaces the copy-pasted `load` / `loadTags` in ScrollFeed + KnowledgeLibrary.
 * `reloadSignal` (or the returned `reload()`) forces a refetch.
 */
export function useMailboxData(teamLaui: string | undefined, reloadSignal = 0): MailboxData {
  const [requests, setRequests] = useState<DocWikiCard[]>([]);
  const [knowledge, setKnowledge] = useState<DocWikiCard[]>([]);
  const [tagGroups, setTagGroups] = useState<TagGroup[]>([]);
  const [loading, setLoading] = useState(true);
  const [tagsLoading, setTagsLoading] = useState(false);
  const [nonce, setNonce] = useState(0);
  const reload = useCallback(() => setNonce((n) => n + 1), []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      if (teamLaui) {
        const doc_wikis: any = await searchCatalogItems('doc_wiki', false, {
          filters: { team_laui: teamLaui },
          perPage: 100,
          projection: ['*'],
        });
        const req: DocWikiCard[] = [];
        const know: DocWikiCard[] = [];
        for (const doc_wiki of doc_wikis.items) {
          if (doc_wiki.kind === 'request') {
            req.push(doc_wiki);
          } else if (doc_wiki.kind === 'knowledge') {
            know.push(doc_wiki);
          }
        }
        const sortedReq = req.sort(byNewest);
        setRequests(sortedReq);
        setKnowledge(know.sort(byNewest));
      } else {
        // "All teams": no per-team folder tree exists — best-effort split by kind.
        // (The Mailbox shell shows a "pick a team" placeholder in this mode.)
        const res = await searchCatalogItems('doc_wiki', false, {
          perPage: 200,
          projection: PROJECTION,
        });
        const all = ((res?.items ?? []) as DocWikiCard[])
          .filter((c) => !c.source_wiki_laui)
          .sort(byNewest);
        setRequests(all.filter((c) => cardKind(c) === 'request'));
        setKnowledge(all.filter((c) => cardKind(c) !== 'request'));
      }
    } catch {
      setRequests([]);
      setKnowledge([]);
    } finally {
      setLoading(false);
    }
  }, [teamLaui]);

  const loadTags = useCallback(async () => {
    if (!teamLaui) {
      setTagGroups([]);
      return;
    }
    setTagsLoading(true);
    try {
      const folders = await getChildCatalogNodesByType(
        teamLaui,
        'folder.ai',
        'view',
        false,
        1,
        100,
      );
      const tagsRoot = nodesToCards(folders).find((f) => f.name === 'tags');
      if (!tagsRoot) {
        setTagGroups([]);
        return;
      }
      const tagFolders = await getChildCatalogNodesByType(
        String(tagsRoot.laui),
        'folder.ai',
        'view',
        false,
        1,
        300,
      );
      const subs = nodesToCards(tagFolders);
      const groups = await Promise.all(
        subs.map(async (f) => {
          const docs = await getChildCatalogNodesByType(
            String(f.laui),
            'doc_wiki',
            'view',
            false,
            1,
            200,
          );
          const cards = nodesToCards(docs).filter((c) => !c.source_wiki_laui);
          return { laui: String(f.laui), name: String(f.name), cards };
        }),
      );
      groups.sort((a, b) => a.name.localeCompare(b.name));
      setTagGroups(groups);
    } catch {
      setTagGroups([]);
    } finally {
      setTagsLoading(false);
    }
  }, [teamLaui]);

  useEffect(() => {
    void load();
    void loadTags();
  }, [load, loadTags, reloadSignal, nonce]);

  return { requests, knowledge, tagGroups, loading, tagsLoading, reload };
}
