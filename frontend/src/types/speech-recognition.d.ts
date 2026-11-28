/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
// Web Speech API — the half of it TypeScript's lib.dom.d.ts does not ship.
//
// lib.dom already declares SpeechRecognitionResult, SpeechRecognitionResultList
// and SpeechRecognitionAlternative (they are shared with the synthesis side), but
// not the recognizer itself or its events — recognition is still an unshipped
// draft spec that only Chromium and WebKit implement, behind a vendor prefix.
// So we declare only what is missing and reuse the lib.dom types that exist.

declare global {
  interface SpeechRecognitionEventMap {
    audiostart: Event;
    audioend: Event;
    end: Event;
    error: SpeechRecognitionErrorEvent;
    nomatch: SpeechRecognitionEvent;
    result: SpeechRecognitionEvent;
    soundstart: Event;
    soundend: Event;
    speechstart: Event;
    speechend: Event;
    start: Event;
  }

  interface SpeechRecognitionEvent extends Event {
    /** Index of the first result changed by this event — everything before it was
     *  already delivered, so handlers loop from here rather than from zero. */
    readonly resultIndex: number;
    readonly results: SpeechRecognitionResultList;
  }

  /** `error` is a fixed vocabulary in the spec, but browsers do emit values
   *  outside it, so it stays a string and callers map it defensively. */
  interface SpeechRecognitionErrorEvent extends Event {
    readonly error: string;
    readonly message: string;
  }

  interface SpeechRecognition extends EventTarget {
    continuous: boolean;
    interimResults: boolean;
    lang: string;
    maxAlternatives: number;

    onaudiostart: ((this: SpeechRecognition, ev: Event) => unknown) | null;
    onaudioend: ((this: SpeechRecognition, ev: Event) => unknown) | null;
    onend: ((this: SpeechRecognition, ev: Event) => unknown) | null;
    onerror: ((this: SpeechRecognition, ev: SpeechRecognitionErrorEvent) => unknown) | null;
    onnomatch: ((this: SpeechRecognition, ev: SpeechRecognitionEvent) => unknown) | null;
    onresult: ((this: SpeechRecognition, ev: SpeechRecognitionEvent) => unknown) | null;
    onsoundstart: ((this: SpeechRecognition, ev: Event) => unknown) | null;
    onsoundend: ((this: SpeechRecognition, ev: Event) => unknown) | null;
    onspeechstart: ((this: SpeechRecognition, ev: Event) => unknown) | null;
    onspeechend: ((this: SpeechRecognition, ev: Event) => unknown) | null;
    onstart: ((this: SpeechRecognition, ev: Event) => unknown) | null;

    /** Ends the session and delivers any pending final result. */
    stop(): void;
    /** Ends the session and discards pending results — the unmount path. */
    abort(): void;
    start(): void;

    addEventListener<K extends keyof SpeechRecognitionEventMap>(
      type: K,
      listener: (this: SpeechRecognition, ev: SpeechRecognitionEventMap[K]) => unknown,
      options?: boolean | AddEventListenerOptions,
    ): void;
    removeEventListener<K extends keyof SpeechRecognitionEventMap>(
      type: K,
      listener: (this: SpeechRecognition, ev: SpeechRecognitionEventMap[K]) => unknown,
      options?: boolean | EventListenerOptions,
    ): void;
  }

  type SpeechRecognitionConstructor = new () => SpeechRecognition;

  interface Window {
    /** Unprefixed in newer Chromium; absent in Firefox. */
    SpeechRecognition?: SpeechRecognitionConstructor;
    /** The prefixed name Chrome and Safari still ship. */
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  }
}

export {};
