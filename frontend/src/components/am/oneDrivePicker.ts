/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */

/**
 * OneDrive File Picker v8 client — a hosted page (`/_layouts/15/FilePicker.aspx`) opened in a
 * popup, driven entirely over `postMessage`/`MessageChannel` rather than an SDK. See
 * https://learn.microsoft.com/en-us/onedrive/developer/controls/file-pickers/
 *
 * Unlike Google's Picker (one JS widget, one token), this control authenticates against a
 * SharePoint-audience token (not Graph) and drives an explicit command protocol: it sends an
 * `initialize` message carrying the MessagePort, then issues `authenticate`/`pick`/`close`
 * commands over that port which the host (this file) must acknowledge and answer.
 */

export interface OneDrivePickedItem {
  id: string;
  name?: string;
  driveId: string;
}

interface FilePickerOptions {
  sdk: string;
  entry: { oneDrive: Record<string, never> };
  authentication: Record<string, never>;
  messaging: { origin: string; channelId: string };
  selection: { mode: string };
  typesAndSources: { mode: string; pivots: { oneDrive: boolean; recent: boolean } };
}

export interface GetAccessTokenArgs {
  /** the resource the picker wants a token for — a SharePoint/OneDrive site origin.
   *  Ignored when `personal` is set. */
  resource: string;
  /** true for personal (consumer) Microsoft accounts — their picker page isn't a
   *  SharePoint site and needs a differently-scoped token instead of `resource`. */
  personal?: boolean;
}

export interface OpenOneDrivePickerArgs {
  /** live Microsoft Graph access token (Files.Read.All scope) from the connected account,
   *  used only to resolve the account's OneDrive site (the picker's `baseUrl`) */
  graphAccessToken: string;
  /** mint a fresh access token for a given resource — the picker calls this repeatedly
   *  (once up front, then again via its `authenticate` command) */
  getAccessToken: (args: GetAccessTokenArgs) => Promise<string>;
}

const _POPUP_FEATURES = 'width=1080,height=680';
// Fixed picker origin for personal (consumer) Microsoft accounts — unlike work/school
// accounts, it isn't a per-tenant SharePoint site, so there's nothing to discover.
const _CONSUMER_BASE_URL = 'https://onedrive.live.com/picker';

/** Discover the signed-in account's picker `baseUrl`, and whether it's a personal (consumer)
 *  Microsoft account or a work/school one — they need entirely different auth (see
 *  MicrosoftTokenRequest.personal on the backend). Graph's `driveType` is the one reliable
 *  signal; "business"/"documentLibrary" both mean work/school. */
async function _resolveDriveInfo(
  graphAccessToken: string,
): Promise<{ baseUrl: string; isPersonal: boolean }> {
  const resp = await fetch('https://graph.microsoft.com/v1.0/me/drive?$select=webUrl,driveType', {
    headers: { Authorization: `Bearer ${graphAccessToken}` },
  });
  if (!resp.ok)
    throw new Error('Could not resolve your OneDrive account (Graph /me/drive failed).');
  const data = (await resp.json()) as { webUrl?: string; driveType?: string };
  if (data.driveType === 'personal') return { baseUrl: _CONSUMER_BASE_URL, isPersonal: true };
  if (!data.webUrl) throw new Error('Your OneDrive account has no webUrl to open the picker with.');
  return { baseUrl: new URL(data.webUrl).origin, isPersonal: false };
}

/** Open the OneDrive File Picker v8 in a popup and resolve with the items the user picks (or
 *  reject on error / popup blocked / user cancel — cancel rejects with message "cancelled"). */
export async function openOneDrivePicker(
  args: OpenOneDrivePickerArgs,
): Promise<OneDrivePickedItem[]> {
  const { graphAccessToken, getAccessToken } = args;
  const { baseUrl, isPersonal } = await _resolveDriveInfo(graphAccessToken);
  const channelId = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

  const win = window.open('', 'onedrive-picker', _POPUP_FEATURES);
  if (!win) throw new Error('Popup blocked — allow popups for this site and try again.');

  const options: FilePickerOptions = {
    sdk: '8.0',
    entry: { oneDrive: {} },
    authentication: {},
    messaging: { origin: window.location.origin, channelId },
    selection: { mode: 'multiple' },
    typesAndSources: { mode: 'files', pivots: { oneDrive: true, recent: false } },
  };

  const accessToken = await getAccessToken({ resource: baseUrl, personal: isPersonal });
  const queryString = new URLSearchParams({
    filePicker: JSON.stringify(options),
    locale: 'en-us',
  }).toString();
  // `baseUrl` means different things per account type: for work/school it's a SharePoint
  // *site* root, and the picker page lives under `/_layouts/15/FilePicker.aspx` on that
  // site; for personal accounts `https://onedrive.live.com/picker` IS the picker page
  // already — appending the SharePoint path there 404s ("This item might not exist").
  const url = isPersonal
    ? `${baseUrl}?${queryString}`
    : `${baseUrl}/_layouts/15/FilePicker.aspx?${queryString}`;

  const form = win.document.createElement('form');
  form.setAttribute('action', url);
  form.setAttribute('method', 'POST');
  const tokenInput = win.document.createElement('input');
  tokenInput.setAttribute('type', 'hidden');
  tokenInput.setAttribute('name', 'access_token');
  tokenInput.setAttribute('value', accessToken);
  form.appendChild(tokenInput);
  win.document.body.appendChild(form);
  form.submit();

  return new Promise<OneDrivePickedItem[]>((resolve, reject) => {
    let port: MessagePort | undefined;
    let settled = false;
    let closeWatcher = 0;

    const finish = (fn: () => void) => {
      if (settled) return;
      settled = true;
      window.clearInterval(closeWatcher);
      window.removeEventListener('message', onWindowMessage);
      port?.removeEventListener('message', onPortMessage);
      try {
        win.close();
      } catch {
        /* already closed */
      }
      fn();
    };

    const onPortMessage = (ev: MessageEvent) => {
      void (async () => {
        const payload = ev.data as { type?: string; id?: string; data?: Record<string, unknown> };
        if (payload.type !== 'command' || !port) return;

        port.postMessage({ type: 'acknowledge', id: payload.id });
        const command = (payload.data || {}) as {
          command?: string;
          resource?: string;
          items?: Array<{ id: string; name?: string; parentReference?: { driveId?: string } }>;
        };
        try {
          if (command.command === 'authenticate') {
            // For personal accounts the backend ignores `resource` anyway (see
            // MicrosoftTokenRequest.personal) — pass it through in case a future picker
            // revision starts caring, but `isPersonal` is what actually selects the flow.
            const token = await getAccessToken({
              resource: command.resource || baseUrl,
              personal: isPersonal,
            });
            port.postMessage({ type: 'result', id: payload.id, data: { result: 'token', token } });
          } else if (command.command === 'pick') {
            const items: OneDrivePickedItem[] = (command.items || [])
              .filter((i) => i.parentReference?.driveId)
              .map((i) => ({ id: i.id, name: i.name, driveId: i.parentReference!.driveId! }));
            port.postMessage({ type: 'result', id: payload.id, data: { result: 'success' } });
            finish(() => resolve(items));
          } else if (command.command === 'close') {
            finish(() => reject(new Error('cancelled')));
          } else {
            port.postMessage({
              type: 'result',
              id: payload.id,
              data: {
                result: 'error',
                error: { code: 'unsupportedCommand', message: String(command.command) },
              },
            });
          }
        } catch (e) {
          port.postMessage({
            type: 'result',
            id: payload.id,
            data: {
              result: 'error',
              error: {
                code: 'unableToObtainToken',
                message: e instanceof Error ? e.message : String(e),
              },
            },
          });
        }
      })();
    };

    const onWindowMessage = (ev: MessageEvent) => {
      if (ev.source !== win) return;
      const message = ev.data as { type?: string; channelId?: string };
      if (message.type === 'initialize' && message.channelId === channelId) {
        port = ev.ports[0];
        port.addEventListener('message', onPortMessage);
        port.start();
        port.postMessage({ type: 'activate' });
      }
    };

    window.addEventListener('message', onWindowMessage);

    // the picker has no "cancel" notification for a manually-closed popup — poll for it so
    // the caller doesn't hang forever if the user just closes the window
    closeWatcher = window.setInterval(() => {
      if (win.closed) finish(() => reject(new Error('cancelled')));
    }, 500);
  });
}
