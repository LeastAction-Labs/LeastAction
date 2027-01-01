/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useMemo, useState } from 'react';

import AttachFileIcon from '@mui/icons-material/AttachFile';
import { Avatar, Box, Chip, CircularProgress, Divider, Typography } from '@mui/material';

import IframeContent from '@/components/ui/IframeContent';
import { listReplyAttachments, replyAttachmentDownloadUrl } from '@/services/am.service';
import { getCatalogItemById } from '@/services/catalog.service';

import { type DocWikiCard, stripReplyContext, tagStyle, timeAgo } from './scrollFeedShared';

/** Split "Jane Doe <jane@acme.com>" → { name: "Jane Doe", email: "jane@acme.com" }. */
function parseAddress(raw?: string): { name: string; email: string } {
  const s = (raw || '').trim();
  if (!s) return { name: '', email: '' };
  const m = s.match(/^\s*"?([^"<]*)"?\s*<([^>]+)>\s*$/);
  if (m) return { name: m[1].trim(), email: m[2].trim() };
  return s.includes('@') ? { name: '', email: s } : { name: s, email: '' };
}

/** Initials for the sender avatar. */
function initials(name: string, email: string): string {
  const base = (name || email || '?').trim();
  const parts = base.split(/[\s@.]+/).filter(Boolean);
  const first = parts[0]?.[0] ?? '?';
  const second = parts.length > 1 ? (parts[1]?.[0] ?? '') : '';
  return (first + second).toUpperCase();
}

/** Deterministic pleasant avatar color from a string. */
function avatarColor(seed: string): string {
  let h = 0;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) % 360;
  return `hsl(${h}, 55%, 45%)`;
}

/** Does the stored body look like HTML (vs. a plain-text body)? */
function looksLikeHtml(body?: string): boolean {
  return !!body && /<[a-z!/][\s\S]*>/i.test(body);
}

/** Wrap a raw email HTML fragment in a self-contained, readably-styled document. */
function wrapHtml(inner: string): string {
  return `<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<base target="_blank">
<style>
  :root { color-scheme: light; }
  html, body { margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 14px; line-height: 1.55; color: #1f2937;
    padding: 16px 18px; background: #ffffff; word-break: break-word;
  }
  img { max-width: 100%; height: auto; }
  table { max-width: 100%; }
  a { color: #2563eb; }
  blockquote { margin: 0.5em 0; padding-left: 12px; border-left: 3px solid #e5e7eb; color: #4b5563; }
  pre { white-space: pre-wrap; word-break: break-word; }
</style></head><body>${inner}</body></html>`;
}

/**
 * A synced email rendered like a real (or nicer) mail client: a Subject / From /
 * To / Date header with a sender avatar, then the message body — the rich HTML in
 * a sandboxed iframe when present, otherwise the plain-text body. Reads the rich
 * `body` off the full catalog item; falls back to the card's plain-text `summary`.
 */
export default function EmailDetailView({
  card,
  attachmentsRefreshKey,
}: {
  card: DocWikiCard;
  /** Bump to re-fetch attachments (e.g. after a reply is sent from the doc editor). */
  attachmentsRefreshKey?: number;
}) {
  const [html, setHtml] = useState<string | null>(card.body ?? null);
  const [loading, setLoading] = useState(!card.body);
  const [attachments, setAttachments] = useState<{ laui: string; filename: string }[]>([]);

  // generated Word attachments recorded on this card (shown as download chips)
  useEffect(() => {
    let alive = true;
    listReplyAttachments(String(card.laui))
      .then((a) => {
        if (alive) setAttachments(a);
      })
      .catch(() => {
        if (alive) setAttachments([]);
      });
    return () => {
      alive = false;
    };
  }, [card.laui, attachmentsRefreshKey]);

  // fetch the full item for the (large, non-projected) HTML body
  useEffect(() => {
    let alive = true;
    if (card.body) {
      setHtml(card.body);
      setLoading(false);
      return;
    }
    setLoading(true);
    void (async () => {
      try {
        const full = (await getCatalogItemById(String(card.laui))) as { body?: string };
        if (alive) setHtml(full?.body ?? '');
      } catch {
        if (alive) setHtml('');
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [card.laui, card.body]);

  const from = useMemo(() => parseAddress(card.email_from), [card.email_from]);
  const subject = card.email_subject || card.name || '(no subject)';
  const plain = useMemo(() => stripReplyContext(card.summary), [card.summary]);
  const isHtml = looksLikeHtml(html);

  const meta = (label: string, value?: string) =>
    value ? (
      <Box sx={{ display: 'flex', gap: 0.75, fontSize: '0.74rem', lineHeight: 1.5 }}>
        <Typography
          component="span"
          sx={{ fontSize: 'inherit', color: 'var(--text-secondary)', minWidth: 32 }}
        >
          {label}
        </Typography>
        <Typography
          component="span"
          sx={{ fontSize: 'inherit', color: 'var(--text-primary)', wordBreak: 'break-word' }}
        >
          {value}
        </Typography>
      </Box>
    ) : null;

  return (
    <Box
      sx={{
        mb: 2,
        border: '1px solid rgba(var(--color-text-base), 0.08)',
        borderRadius: 2,
        overflow: 'hidden',
        bgcolor: 'var(--bg-primary, #fff)',
      }}
    >
      {/* Header */}
      <Box sx={{ px: 2, pt: 1.75, pb: 1.25 }}>
        <Typography
          sx={{
            fontSize: '1.05rem',
            fontWeight: 700,
            color: 'var(--text-primary)',
            mb: 1.25,
            lineHeight: 1.3,
          }}
        >
          {subject}
        </Typography>
        <Box sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.25 }}>
          <Avatar
            sx={{
              width: 38,
              height: 38,
              fontSize: '0.85rem',
              fontWeight: 700,
              bgcolor: avatarColor(from.email || from.name || subject),
            }}
          >
            {initials(from.name, from.email)}
          </Avatar>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, flexWrap: 'wrap' }}>
              <Typography
                sx={{ fontSize: '0.86rem', fontWeight: 600, color: 'var(--text-primary)' }}
              >
                {from.name || from.email || 'Unknown sender'}
              </Typography>
              {from.name && from.email && (
                <Typography sx={{ fontSize: '0.74rem', color: 'var(--text-secondary)' }}>
                  &lt;{from.email}&gt;
                </Typography>
              )}
              <Box sx={{ flex: 1 }} />
              {card.email_date && (
                <Typography
                  sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}
                >
                  {card.email_date}
                  {card.created_at ? ` · ${timeAgo(card.created_at)}` : ''}
                </Typography>
              )}
            </Box>
            <Box sx={{ mt: 0.25 }}>
              {meta('To', card.email_to)}
              {meta('Cc', card.email_cc)}
            </Box>
            {card.tags && card.tags.length > 0 && (
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mt: 0.75 }}>
                {card.tags.map((t) => (
                  <Chip
                    key={t}
                    label={t}
                    size="small"
                    sx={{
                      height: 18,
                      fontSize: '0.6rem',
                      fontWeight: 600,
                      bgcolor: tagStyle(t).bg,
                      color: tagStyle(t).fg,
                    }}
                  />
                ))}
              </Box>
            )}
          </Box>
        </Box>
      </Box>

      <Divider />

      {/* Body */}
      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
          <CircularProgress size={20} />
        </Box>
      ) : isHtml && html ? (
        <IframeContent content={wrapHtml(html)} />
      ) : (
        <Typography
          sx={{
            px: 2,
            py: 1.75,
            fontSize: '0.86rem',
            lineHeight: 1.6,
            color: 'var(--text-primary)',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
          }}
        >
          {plain || '(no content)'}
        </Typography>
      )}

      {/* Generated Word attachments sent with a reply — downloadable */}
      {attachments.length > 0 && (
        <>
          <Divider />
          <Box
            sx={{
              px: 2,
              py: 1.25,
              display: 'flex',
              flexWrap: 'wrap',
              gap: 0.75,
              alignItems: 'center',
            }}
          >
            <Typography sx={{ fontSize: '0.7rem', color: 'var(--text-secondary)', mr: 0.5 }}>
              Attachments
            </Typography>
            {attachments.map((a) => (
              <Chip
                key={a.laui}
                component="a"
                href={replyAttachmentDownloadUrl(a.laui)}
                clickable
                icon={<AttachFileIcon sx={{ fontSize: 14 }} />}
                label={a.filename}
                size="small"
                sx={{ height: 22, fontSize: '0.7rem', fontWeight: 600 }}
              />
            ))}
          </Box>
        </>
      )}
    </Box>
  );
}
