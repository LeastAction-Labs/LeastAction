/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// Browser dictation, wrapped so callers never touch the raw recognizer.
//
// The Web Speech API is a draft spec with two vendor names, no pause, and an
// error channel that mixes "nothing was said" in with "the microphone is
// denied". The hard part is that `continuous` does not mean continuous: Chrome
// ends a session after a few seconds of quiet, after roughly a minute of speech,
// and on any transient network hiccup. A long dictation is therefore not one
// session but a chain of them, and everything below exists to make that chain
// invisible to someone who is just talking:
//
//   1. INTERIM RESULTS ARE FLUSHED, NOT DROPPED. When a session ends, whatever
//      it was still holding as an unfinalised guess is usually finalised first —
//      but not always. Clearing it on `end` silently eats the last few words of
//      roughly every other restart, which reads as "it missed a sentence".
//      Anything still pending at `end` is committed instead.
//   2. RESTARTS RETRY. `start()` throws InvalidStateError if the previous
//      session has not finished tearing down. Treating that as failure stops
//      dictation dead in the middle of a sentence; it is a "try again in a
//      moment", so that is what we do.
//   3. `listening` FOLLOWS INTENT, NOT THE SESSION. It is true from start() to
//      stop(), spanning every restart in between. Driving it from onstart/onend
//      makes the indicator flicker off many times a minute and makes a healthy
//      restart look like a stall.
//
// The one thing that cannot be fixed from here: the gap between a session
// ending and its replacement capturing audio. It is tens of milliseconds, but
// it is real, so a word spoken exactly across a restart can still be lost. The
// transcript stays editable for that reason.
import { useCallback, useEffect, useRef, useState } from 'react';

export type SpeechErrorKind =
  | 'unsupported'
  | 'not-allowed'
  | 'no-speech'
  | 'audio-capture'
  | 'network'
  | 'aborted'
  | 'unknown';

export interface SpeechError {
  kind: SpeechErrorKind;
  message: string;
  /** Fatal errors stop the session; the rest are hints the user can ignore. */
  fatal: boolean;
}

export interface UseSpeechRecognitionResult {
  /** False in Firefox, and on any insecure origin. */
  supported: boolean;
  listening: boolean;
  /** Committed text. Owned by the caller — bind an editable field to it. */
  transcript: string;
  /** The current unstable guess, not yet part of `transcript`. Safe to show
   *  joined onto it so a sentence reads as one line — but a field displaying it
   *  must be read-only, since this is rewritten several times a second and would
   *  swallow both a caret and an edit. */
  interim: string;
  error: SpeechError | null;
  start: () => void;
  stop: () => void;
  reset: () => void;
  setTranscript: React.Dispatch<React.SetStateAction<string>>;
}

/** How long to wait before rebuilding a session that just ended. Long enough for
 *  Chrome to release the previous one, short enough not to lose a word. */
const RESTART_DELAY_MS = 60;
/** `start()` throws while the old session is still closing. Retry a few times
 *  before believing it. */
const START_RETRY_MS = 150;
const START_RETRIES = 6;

/** Consecutive restarts that captured nothing at all. A silence timeout during a
 *  long dictation is normal and resets this; a denied or missing microphone
 *  produces an unbroken run of them, which is what we stop on. Deliberately
 *  generous — stopping someone mid-sentence is worse than a few wasted cycles. */
const EMPTY_RESTART_LIMIT = 15;

const MESSAGES: Record<SpeechErrorKind, string> = {
  unsupported: 'This browser cannot listen. Type or paste the details instead.',
  'not-allowed':
    'The microphone is blocked. Allow it in your browser’s address bar, then start again.',
  'no-speech': 'Still listening — say something when you are ready.',
  'audio-capture': 'No microphone found. Plug one in or pick another input, then start again.',
  network: 'Lost the speech service for a moment — still trying.',
  aborted: 'Dictation stopped.',
  unknown: 'Dictation hit a problem. Still trying — you can also type the rest.',
};

/** Only two errors mean "this will never work": permission and hardware. Every
 *  other one is survivable, and the empty-restart counter is what stops a
 *  genuinely broken session rather than a single unlucky event. Treating a
 *  transient `network` as fatal — as this once did — ends a long dictation on a
 *  blip the user never even noticed. */
const FATAL: ReadonlySet<SpeechErrorKind> = new Set<SpeechErrorKind>([
  'not-allowed',
  'audio-capture',
  'unsupported',
]);

function kindOf(raw: string): SpeechErrorKind {
  switch (raw) {
    case 'not-allowed':
    case 'service-not-allowed':
      return 'not-allowed';
    case 'no-speech':
      return 'no-speech';
    case 'audio-capture':
      return 'audio-capture';
    case 'network':
      return 'network';
    case 'aborted':
      return 'aborted';
    default:
      return 'unknown';
  }
}

/** Join a committed chunk onto what is already there without doubling spaces —
 *  the recogniser hands back bare words with no leading separator. */
function appendChunk(prev: string, chunk: string): string {
  const next = chunk.trim();
  if (!next) return prev;
  if (!prev) return next;
  return /\s$/.test(prev) ? prev + next : `${prev} ${next}`;
}

export function useSpeechRecognition(lang?: string): UseSpeechRecognitionResult {
  const [supported] = useState(
    () =>
      typeof window !== 'undefined' &&
      Boolean(window.SpeechRecognition ?? window.webkitSpeechRecognition) &&
      window.isSecureContext,
  );
  const [listening, setListening] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [interim, setInterim] = useState('');
  const [error, setError] = useState<SpeechError | null>(null);

  const recRef = useRef<SpeechRecognition | null>(null);
  /** What the user wants, as opposed to what the session is doing — `onend`
   *  consults this to decide between a silence gap and a real stop. */
  const wantRef = useRef(false);
  /** Mirrors `interim` for the flush on `end`, where state is a render behind. */
  const interimRef = useRef('');
  /** Did the session that is ending capture anything? Resets the empty counter. */
  const heardRef = useRef(false);
  const emptyRestartsRef = useRef(0);
  const timersRef = useRef<ReturnType<typeof setTimeout>[]>([]);

  const later = useCallback((fn: () => void, ms: number) => {
    const id = setTimeout(fn, ms);
    timersRef.current.push(id);
  }, []);

  const clearTimers = useCallback(() => {
    for (const id of timersRef.current) clearTimeout(id);
    timersRef.current = [];
  }, []);

  const setInterimBoth = useCallback((next: string) => {
    interimRef.current = next;
    setInterim(next);
  }, []);

  /** Move whatever the recogniser was still guessing into the transcript. Called
   *  on every session end, which is where words were being lost. */
  const flushInterim = useCallback(() => {
    const pending = interimRef.current.trim();
    interimRef.current = '';
    setInterim('');
    if (pending) setTranscript((prev) => appendChunk(prev, pending));
  }, []);

  const fail = useCallback((kind: SpeechErrorKind) => {
    const fatal = FATAL.has(kind);
    if (fatal) {
      wantRef.current = false;
      setListening(false);
    }
    setError({ kind, message: MESSAGES[kind], fatal });
  }, []);

  /** Start the recogniser, retrying while the previous session is still closing.
   *  InvalidStateError here means "not yet", never "no". */
  const tryStart = useCallback(
    (rec: SpeechRecognition, attempt = 0) => {
      if (!wantRef.current) return;
      try {
        rec.start();
      } catch {
        if (attempt < START_RETRIES) {
          later(() => tryStart(rec, attempt + 1), START_RETRY_MS);
        } else {
          // Six tries over most of a second: the session really is wedged.
          wantRef.current = false;
          setListening(false);
          fail('unknown');
        }
      }
    },
    [fail, later],
  );

  // Built lazily so the permission prompt appears when the user asks to talk,
  // not when the dialog opens.
  const ensure = useCallback((): SpeechRecognition | null => {
    if (recRef.current) return recRef.current;
    const Ctor = window.SpeechRecognition ?? window.webkitSpeechRecognition;
    if (!Ctor) return null;

    const rec = new Ctor();
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.lang = lang ?? navigator.language ?? 'en-US';

    rec.onstart = () => {
      heardRef.current = false;
      // A session that actually opened clears any hint from the last attempt.
      setError((prev) => (prev && !prev.fatal ? null : prev));
    };

    rec.onresult = (event) => {
      heardRef.current = true;
      emptyRestartsRef.current = 0;
      let committed = '';
      let pending = '';
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const text = result[0]?.transcript ?? '';
        if (result.isFinal) committed += text;
        else pending += text;
      }
      if (committed) {
        // Functional: the user may have edited the field since the last result.
        setTranscript((prev) => appendChunk(prev, committed));
      }
      setInterimBoth(pending.trim());
    };

    rec.onerror = (event) => fail(kindOf(event.error));

    rec.onend = () => {
      // Do this before anything can bail out — the pending guess is the part
      // that used to go missing.
      flushInterim();

      if (!wantRef.current) {
        setListening(false);
        return;
      }

      if (heardRef.current) emptyRestartsRef.current = 0;
      else emptyRestartsRef.current += 1;

      if (emptyRestartsRef.current >= EMPTY_RESTART_LIMIT) {
        wantRef.current = false;
        setListening(false);
        fail('unknown');
        return;
      }

      // `listening` deliberately stays true across this: from the speaker's
      // point of view nothing happened.
      later(() => tryStart(rec), RESTART_DELAY_MS);
    };

    recRef.current = rec;
    return rec;
  }, [fail, flushInterim, lang, later, setInterimBoth, tryStart]);

  const start = useCallback(() => {
    if (!supported) {
      fail('unsupported');
      return;
    }
    const rec = ensure();
    if (!rec) {
      fail('unsupported');
      return;
    }
    setError(null);
    wantRef.current = true;
    emptyRestartsRef.current = 0;
    setListening(true);
    tryStart(rec);
  }, [ensure, fail, supported, tryStart]);

  const stop = useCallback(() => {
    wantRef.current = false;
    clearTimers();
    // stop(), not abort() — it flushes the final result still in flight, and
    // onend flushes anything that did not make it.
    try {
      recRef.current?.stop();
    } catch {
      /* never started */
    }
    setListening(false);
  }, [clearTimers]);

  const reset = useCallback(() => {
    setTranscript('');
    setInterimBoth('');
    setError(null);
  }, [setInterimBoth]);

  // On unmount, abort rather than stop: a trailing result has nowhere to land.
  useEffect(
    () => () => {
      wantRef.current = false;
      for (const id of timersRef.current) clearTimeout(id);
      timersRef.current = [];
      try {
        recRef.current?.abort();
      } catch {
        /* never started */
      }
      recRef.current = null;
    },
    [],
  );

  return { supported, listening, transcript, interim, error, start, stop, reset, setTranscript };
}
