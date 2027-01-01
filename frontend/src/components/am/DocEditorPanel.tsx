/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

import FormatBoldIcon from '@mui/icons-material/FormatBold';
import FormatItalicIcon from '@mui/icons-material/FormatItalic';
import FormatListBulletedIcon from '@mui/icons-material/FormatListBulleted';
import SendIcon from '@mui/icons-material/Send';
import TitleIcon from '@mui/icons-material/Title';
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  IconButton,
  MenuItem,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';

import { type DocTemplate, listDocTemplates, recordReplyAttachments } from '@/services/am.service';
import { runAction, searchCatalogItems } from '@/services/catalog.service';

import { type DocWikiCard, SCROLL_BRAND, parseReplyContext } from './scrollFeedShared';

interface Props {
  open: boolean;
  onClose: () => void;
  /** The Gmail card being replied to (source of thread/recipient/subject). */
  card: DocWikiCard;
  /** Fired after a draft/send so the caller can refresh the attachment chip. */
  onSent?: () => void;
}

const unwrap = (raw: any) => raw?.item ?? raw;

/**
 * A basic Word-like editor to prepare a document, then attach it (as a generated .docx)
 * to a Gmail reply. contentEditable + a small toolbar emit the HTML subset the backend
 * renders to Word. "Save as draft" uses GmailCreateDraft (safe); "Attach & send" uses
 * GmailSendReply. Resolves the Gmail action + connection by name via search_catalog.
 */
export default function DocEditorPanel({ open, onClose, card, onSent }: Props) {
  const editorRef = useRef<HTMLDivElement | null>(null);

  const ctx = parseReplyContext(card.summary);
  const defaultSubject = `Re: ${card.email_subject || card.name || ''}`.trim();

  const [filename, setFilename] = useState('document.docx');
  const [title, setTitle] = useState('');
  const [emailBody, setEmailBody] = useState('Please find the attached document.');
  const [subject, setSubject] = useState(defaultSubject);
  const [templateLaui, setTemplateLaui] = useState('');
  const [templates, setTemplates] = useState<DocTemplate[]>([]);
  const [busy, setBusy] = useState<'' | 'draft' | 'send'>('');
  const [error, setError] = useState('');
  const [done, setDone] = useState('');

  useEffect(() => {
    if (!open) return;
    setFilename('document.docx');
    setTitle(card.email_subject ? `Re: ${card.email_subject}` : '');
    setEmailBody('Please find the attached document.');
    setSubject(defaultSubject);
    setTemplateLaui('');
    setError('');
    setDone('');
    if (editorRef.current) editorRef.current.innerHTML = '<p>Dear&nbsp;</p><p><br></p>';
    listDocTemplates()
      .then(setTemplates)
      .catch(() => setTemplates([]));
    // defaultSubject/card derived from card — reset only when the dialog (re)opens.
  }, [open, card.laui]);

  const exec = (cmd: string, value?: string) => {
    editorRef.current?.focus();
    document.execCommand(cmd, false, value);
  };

  /** Resolve the Gmail action (by name) + a connection.gmail, then run it. */
  const send = useCallback(
    async (mode: 'draft' | 'send') => {
      setError('');
      setDone('');
      const content = (editorRef.current?.innerHTML || '').trim();
      if (!content) return setError('Write the document first.');
      const to = ctx.from || card.email_from;
      if (!to) return setError('Could not determine the recipient from this email.');

      setBusy(mode);
      try {
        const actionName = mode === 'send' ? 'GmailSendReply' : 'GmailCreateDraft';
        const [actRes, connRes] = await Promise.all([
          searchCatalogItems('action', false, { perPage: 200, projection: ['name'] }),
          searchCatalogItems('connection', false, {
            perPage: 200,
            projection: ['name', 'item_type'],
          }),
        ]);
        const action = (actRes?.items ?? [])
          .map(unwrap)
          .find((a: any) => String(a.name || '').includes(actionName));
        const conn =
          (connRes?.items ?? [])
            .map(unwrap)
            .find((c: any) => String(c.item_type || '').includes('gmail')) ??
          (connRes?.items ?? []).map(unwrap).find((c: any) =>
            String(c.name || '')
              .toLowerCase()
              .includes('gmail'),
          );
        if (!action?.laui)
          throw new Error(`Could not find the ${actionName} action in the catalog.`);
        if (!conn?.laui) throw new Error('Could not find a Gmail connection in the catalog.');

        const documents = [
          {
            filename,
            title: title || undefined,
            content,
            template_laui: templateLaui || undefined,
          },
        ];
        await runAction({
          item_laui: action.laui,
          connection_laui: conn.laui,
          action_variables: {
            thread_laui: ctx.thread_laui || '',
            to,
            subject,
            body: emailBody,
            documents,
          },
        });
        // persist the attachment on the card so the email view can show a chip
        await recordReplyAttachments(String(card.laui), [
          {
            filename,
            title: title || undefined,
            content,
            template_laui: templateLaui || undefined,
          },
        ]).catch(() => undefined);

        setDone(
          mode === 'send' ? 'Reply sent with the attached document.' : 'Draft saved in Gmail.',
        );
        onSent?.();
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Failed.');
      } finally {
        setBusy('');
      }
    },
    [ctx, card, filename, title, emailBody, subject, templateLaui, onSent],
  );

  const running = busy !== '';

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        <TitleIcon sx={{ fontSize: 20, color: SCROLL_BRAND }} />
        Prepare a document to attach
      </DialogTitle>
      <DialogContent>
        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mb: 1.5 }}>
          <TextField
            label="File name"
            size="small"
            value={filename}
            onChange={(e) => setFilename(e.target.value)}
            sx={{ flex: '1 1 180px' }}
          />
          <TextField
            label="Document title (optional)"
            size="small"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            sx={{ flex: '1 1 180px' }}
          />
          <TextField
            select
            label="Format"
            size="small"
            value={templateLaui}
            onChange={(e) => setTemplateLaui(e.target.value)}
            sx={{ flex: '1 1 180px' }}
            helperText={templates.length ? undefined : 'No saved templates'}
          >
            <MenuItem value="">Plain formatted</MenuItem>
            {templates.map((t) => (
              <MenuItem key={t.laui} value={t.laui}>
                {t.name}
              </MenuItem>
            ))}
          </TextField>
        </Box>

        {/* toolbar */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25, mb: 0.5 }}>
          <Tooltip title="Bold">
            <IconButton size="small" onClick={() => exec('bold')}>
              <FormatBoldIcon sx={{ fontSize: 18 }} />
            </IconButton>
          </Tooltip>
          <Tooltip title="Italic">
            <IconButton size="small" onClick={() => exec('italic')}>
              <FormatItalicIcon sx={{ fontSize: 18 }} />
            </IconButton>
          </Tooltip>
          <Tooltip title="Heading">
            <IconButton size="small" onClick={() => exec('formatBlock', 'H1')}>
              <Typography sx={{ fontSize: 13, fontWeight: 800 }}>H1</Typography>
            </IconButton>
          </Tooltip>
          <Tooltip title="Subheading">
            <IconButton size="small" onClick={() => exec('formatBlock', 'H2')}>
              <Typography sx={{ fontSize: 13, fontWeight: 800 }}>H2</Typography>
            </IconButton>
          </Tooltip>
          <Tooltip title="Bulleted list">
            <IconButton size="small" onClick={() => exec('insertUnorderedList')}>
              <FormatListBulletedIcon sx={{ fontSize: 18 }} />
            </IconButton>
          </Tooltip>
        </Box>

        {/* the editable document surface */}
        <Box
          ref={editorRef}
          contentEditable
          suppressContentEditableWarning
          onFocus={() => document.execCommand('defaultParagraphSeparator', false, 'p')}
          sx={{
            minHeight: 220,
            maxHeight: 340,
            overflow: 'auto',
            border: '1px solid rgba(var(--color-text-base), 0.15)',
            borderRadius: 1,
            p: 1.5,
            fontSize: '0.9rem',
            lineHeight: 1.5,
            bgcolor: 'var(--bg-secondary)',
            color: 'var(--text-primary)',
            '&:focus': { outline: `2px solid ${SCROLL_BRAND}`, outlineOffset: -1 },
            '& h1': { fontSize: '1.3rem', fontWeight: 700, m: '0.4em 0' },
            '& h2': { fontSize: '1.1rem', fontWeight: 700, m: '0.4em 0' },
            '& p': { m: '0.3em 0' },
            '& ul': { pl: 3, m: '0.3em 0' },
          }}
        />

        <Divider sx={{ my: 1.5 }} />

        <TextField
          label="Subject"
          size="small"
          fullWidth
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
          sx={{ mb: 1.5 }}
        />
        <TextField
          label="Email message (the reply body)"
          size="small"
          fullWidth
          multiline
          minRows={2}
          value={emailBody}
          onChange={(e) => setEmailBody(e.target.value)}
        />
        <Typography sx={{ fontSize: '0.72rem', color: 'var(--text-secondary)', mt: 1 }}>
          Reply to <b>{ctx.from || card.email_from || 'unknown'}</b>
          {ctx.thread_laui ? ' · in the original thread' : ''}. The document is attached as a Word
          (.docx) file.
        </Typography>

        {error && (
          <Typography sx={{ fontSize: '0.8rem', color: '#dc2626', mt: 1.5 }}>{error}</Typography>
        )}
        {done && (
          <Typography sx={{ fontSize: '0.8rem', color: '#16a34a', mt: 1.5 }}>{done}</Typography>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} sx={{ textTransform: 'none' }}>
          {done ? 'Close' : 'Cancel'}
        </Button>
        <Button
          variant="outlined"
          disabled={running}
          onClick={() => void send('draft')}
          startIcon={busy === 'draft' ? <CircularProgress size={14} /> : undefined}
          sx={{ textTransform: 'none' }}
        >
          Save as draft
        </Button>
        <Button
          variant="contained"
          disabled={running}
          onClick={() => void send('send')}
          startIcon={busy === 'send' ? <CircularProgress size={14} /> : <SendIcon />}
          sx={{ textTransform: 'none' }}
        >
          Attach &amp; send
        </Button>
      </DialogActions>
    </Dialog>
  );
}
