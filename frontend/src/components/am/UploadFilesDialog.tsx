/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// Upload one or more files (via POST /storage/upload) and create a
// doc_wiki(kind=template_source) row for each, so an agent can find and read
// it. Generic — any agent surface that wants "upload a reference document"
// reuses this.
//
// The server decides where the bytes go: the team's connected Drive/OneDrive if
// it has one, otherwise the item itself — so an upload works with no connector
// configured, and the agent reads it the same way either way.
import { useState } from 'react';

import UploadFileIcon from '@mui/icons-material/UploadFile';
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  LinearProgress,
  List,
  ListItem,
  ListItemText,
  Typography,
} from '@mui/material';

import { isStorageNotConnected, uploadReferenceFile } from '@/services/am.service';

interface UploadedFile {
  name: string;
  laui?: string;
  state: 'uploading' | 'done' | 'error';
  error?: string;
}

export default function UploadFilesDialog({
  teamLaui,
  parentLaui,
  threadLaui,
  onClose,
  onUploaded,
  title = 'Upload documents',
}: {
  teamLaui: string;
  parentLaui?: string;
  /** The conversation the upload belongs to. Stamped on the row so a chat's
   *  side rail can list the sources THIS session was given, rather than every
   *  document in the workspace. Absent outside a chat (the library surfaces),
   *  where the upload genuinely belongs to no conversation. */
  threadLaui?: string;
  onClose: () => void;
  onUploaded: (files: { laui: string; name: string }[]) => void | Promise<void>;
  title?: string;
}) {
  const [files, setFiles] = useState<UploadedFile[]>([]);
  const [busy, setBusy] = useState(false);
  // An upload that landed but with a caveat: it could not be indexed for search,
  // or it was kept as text only because there was nowhere to put the whole file.
  // Not an error — the document is usable — but saying nothing here just moves
  // the confusion downstream.
  const [warning, setWarning] = useState<string | null>(null);
  // Nothing could be stored at all. Distinct from `warning`, which means
  // "uploaded, just not in full / not searchable".
  const [blocked, setBlocked] = useState<string | null>(null);

  const handle = async (list: FileList | null) => {
    if (!list || list.length === 0) return;
    setBusy(true);
    setWarning(null);
    setBlocked(null);
    const arr = Array.from(list);
    setFiles(arr.map((f) => ({ name: f.name, state: 'uploading' as const })));
    const done: { laui: string; name: string }[] = [];
    // Concurrently: each file is its own round trip to storage + ingest, and
    // awaiting them one at a time made three small files take three times as
    // long as one for no reason.
    const results = await Promise.allSettled(
      arr.map(async (f, i) => {
        const laui = await uploadReferenceFile(
          f,
          teamLaui,
          parentLaui,
          setWarning,
          undefined,
          threadLaui ? { created_by_thread_laui: threadLaui } : undefined,
        );
        done.push({ laui, name: f.name });
        setFiles((prev) => prev.map((p, idx) => (idx === i ? { ...p, state: 'done', laui } : p)));
      }),
    );
    // A storage connection that exists but cannot be used is not a per-file
    // problem and no retry will fix it — say it once, at the top, with what to
    // do about it, rather than repeating it on every file. (Having NO connection
    // at all no longer lands here: the upload falls back to keeping the file on
    // the document itself.)
    const reasons = results.map((r) => (r.status === 'rejected' ? r.reason : null));
    if (reasons.some((e) => e && isStorageNotConnected(e))) {
      setBlocked(
        "This team's storage connection could not be used, so there is nowhere to put " +
          'the file. Check it in Settings → Connectors, then upload again.',
      );
      setFiles([]);
    } else {
      setFiles((prev) =>
        prev.map((p, idx) => {
          const e = reasons[idx];
          if (!e) return p;
          return { ...p, state: 'error', error: e instanceof Error ? e.message : String(e) };
        }),
      );
    }
    setBusy(false);
    if (done.length) void onUploaded(done);
  };

  return (
    <Dialog open onClose={busy ? undefined : onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="var(--text-secondary)" sx={{ mb: 2 }}>
          Upload .docx, .pdf, .md or .txt files — stored in your team's connected Drive/OneDrive
          when there is one (otherwise kept with the document itself) and indexed so an agent can
          read and search them.
        </Typography>
        {blocked && (
          <Alert severity="error" sx={{ mb: 2, fontSize: '0.8rem' }}>
            {blocked}
          </Alert>
        )}
        {warning && (
          <Alert severity="warning" sx={{ mb: 2, fontSize: '0.8rem' }}>
            {warning}
          </Alert>
        )}
        <Button component="label" variant="outlined" startIcon={<UploadFileIcon />} disabled={busy}>
          Choose files
          <input
            hidden
            multiple
            type="file"
            accept=".docx,.doc,.pdf,.md,.txt,.rtf"
            onChange={(e) => void handle(e.target.files)}
          />
        </Button>
        {busy && <LinearProgress sx={{ mt: 2 }} />}
        <List dense>
          {files.map((f, i) => (
            <ListItem key={i}>
              <ListItemText
                primary={f.name}
                secondary={f.state === 'error' ? f.error : f.state}
                secondaryTypographyProps={{
                  color: f.state === 'error' ? 'error' : 'var(--text-secondary)',
                }}
              />
            </ListItem>
          ))}
        </List>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={busy}>
          {files.some((f) => f.state === 'done') ? 'Done' : 'Cancel'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
