/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
declare global {
  interface Window {
    gapi?: {
      load: (api: string, callback: () => void) => void;
    };
  }
  // Ambient global namespace for the Google Picker JS API (script-injected, not an npm
  // package) — this is the standard way to type a third-party global, hence the disable.
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace google.picker {
    enum ViewId {
      DOCS = 'all',
      FOLDERS = 'folders',
    }
    enum Feature {
      MULTISELECT_ENABLED = 'multiselectEnabled',
    }
    enum Action {
      PICKED = 'picked',
      CANCEL = 'cancel',
    }
    interface PickerDocument {
      id: string;
      name: string;
    }
    interface PickerResponse {
      action: Action;
      docs?: PickerDocument[];
    }
    class DocsView {
      constructor(viewId: ViewId);
      setSelectFolderEnabled(enabled: boolean): DocsView;
      setIncludeFolders(include: boolean): DocsView;
      setMimeTypes(mimeTypes: string): DocsView;
    }
    class Picker {
      setVisible(visible: boolean): void;
    }
    class PickerBuilder {
      addView(view: DocsView): PickerBuilder;
      enableFeature(feature: Feature): PickerBuilder;
      setOAuthToken(token: string): PickerBuilder;
      setDeveloperKey(key: string): PickerBuilder;
      setCallback(callback: (data: PickerResponse) => void): PickerBuilder;
      build(): Picker;
    }
  }
}

const _SCRIPT_SRC = 'https://apis.google.com/js/api.js';

let _loadPromise: Promise<void> | null = null;

/** Load the Google API bootstrap script + the Picker module, once, and cache the promise
 *  so repeated "Choose folders" clicks don't re-inject the script. */
export function loadGooglePicker(): Promise<void> {
  if (_loadPromise) return _loadPromise;
  _loadPromise = new Promise<void>((resolve, reject) => {
    const boot = () => {
      if (!window.gapi) {
        reject(new Error('Google API script loaded but window.gapi is missing.'));
        return;
      }
      window.gapi.load('picker', () => resolve());
    };
    if (window.gapi) {
      boot();
      return;
    }
    const script = document.createElement('script');
    script.src = _SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.onload = boot;
    script.onerror = () => reject(new Error('Could not load the Google API script.'));
    document.head.appendChild(script);
  });
  return _loadPromise;
}

const _ZFIX_ID = 'google-picker-zfix';

/** Google Picker renders its scrim + dialog appended to <body> with a z-index (~1000)
 *  well below MUI's Dialog (1300) and its Backdrop — so the picker rendered underneath
 *  the still-open "Connect a tool" dialog, and every click actually landed on the MUI
 *  backdrop instead (closing the dialog). Push the picker's own layer above any
 *  MUI-scale z-index, once. */
export function ensurePickerAboveDialogs(): void {
  if (document.getElementById(_ZFIX_ID)) return;
  const style = document.createElement('style');
  style.id = _ZFIX_ID;
  style.textContent = `
    .picker-dialog-bg { z-index: 2147483001 !important; }
    .picker-dialog { z-index: 2147483002 !important; }
  `;
  document.head.appendChild(style);
}
