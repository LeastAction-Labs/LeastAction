# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""AM configuration.

Reuses core's broker/result-backend/api-base-url (via CeleryConfig) and the
core MONGO_URI secret, so AM shares Redis + Mongo with MW without its own
infra. AM-specific knobs live under an optional ``am:`` section in system.yml;
all have safe defaults so the section is not required.
"""

import os
from typing import Any

from src.common.env import ENV, get_env
from src.common.secrets import get_secret
from src.common.utils import load_system_config
from src.core.celery.config import CeleryConfig

# AM-owned Celery queue (separate from la_tasks / la_actions / la_crons).
AGENT_QUEUE = "la_agents"

# AM-owned Mongo collections (live in the same database as the catalog).
COLL_THREADS = "am_threads"
COLL_CHECKPOINTS = "am_checkpoints"
COLL_TRANSCRIPTS = "am_transcripts"

# Redis pub/sub + stream key prefixes (push transport + cancel signal).
PUSH_STREAM_PREFIX = "am:push:"
CANCEL_CHANNEL_PREFIX = "am:cancel:"


class AMConfig:
    def __init__(self) -> None:
        self._celery = CeleryConfig()
        cfg = load_system_config()
        self._am: dict[str, Any] = cfg.get("am", {}) or {}

    # ---- shared infra (reused from core) ----
    @property
    def broker_url(self) -> str:
        return self._celery.broker_url

    @property
    def result_backend(self) -> str:
        return self._celery.result_backend

    @property
    def api_client_base_url(self) -> str:
        return self._celery.api_client_base_url

    @property
    def mongo_uri(self) -> str:
        key = "MONGO_TEST_URI" if get_env() == ENV.TEST else "MONGO_URI"
        uri = get_secret(key)
        if not uri:
            raise ValueError(f"{key} is not set")
        return uri

    @property
    def db_name(self) -> str:
        return "LeastActionTest" if get_env() == ENV.TEST else "LeastAction"

    # ---- AM-specific knobs (defaults if `am:` section absent) ----
    @property
    def agent_queue(self) -> str:
        return self._am.get("agent_queue", AGENT_QUEUE)

    @property
    def soft_time_limit(self) -> int:
        # Per-resume budget ceiling at the Celery level (a hair above
        # max_wall_seconds default so the cooperative yield fires first).
        return int(self._am.get("soft_time_limit", 2000))

    @property
    def hard_time_limit(self) -> int:
        return int(self._am.get("hard_time_limit", 2100))

    @property
    def default_provider(self) -> str:
        return self._am.get("default_provider", "anthropic")

    @property
    def default_model(self) -> str:
        return self._am.get("default_model", "claude-sonnet-4-6")

    @property
    def qwen_base_url(self) -> str:
        """Default OpenAI-compatible endpoint (vLLM/TGI/SGLang/Ollama) for
        connections with ``provider: qwen`` that don't set their own
        ``base_url``. A connection-level ``base_url`` always wins."""
        return self._am.get("qwen_base_url") or os.getenv("QWEN_BASE_URL") or ""

    @property
    def openai_compatible_base_url(self) -> str:
        """Same as ``qwen_base_url`` but for the generic ``provider:
        openai-compatible`` escape hatch (any other self-hosted model served
        behind an OpenAI-compatible API)."""
        return (
            self._am.get("openai_compatible_base_url")
            or os.getenv("OPENAI_COMPATIBLE_BASE_URL")
            or ""
        )

    @property
    def bedrock_region(self) -> str:
        """Default AWS region for ``provider: bedrock`` connections that don't
        set their own ``region``. A connection-level ``region`` always wins.
        Falls back to the same env vars boto3 itself honours, so an instance
        already configured for AWS needs nothing here."""
        return (
            self._am.get("bedrock_region")
            or os.getenv("BEDROCK_REGION")
            or os.getenv("AWS_REGION")
            or os.getenv("AWS_DEFAULT_REGION")
            or ""
        )

    @property
    def checkpoint_window_turns(self) -> int:
        return int(self._am.get("checkpoint_window_turns", 12))

    @property
    def max_tool_rounds(self) -> int:
        """Max model↔tool round-trips in one turn (MCP-first dispatch), to bound
        a runaway tool-calling loop."""
        return int(self._am.get("max_tool_rounds", 20))

    @property
    def max_subagent_depth(self) -> int:
        """How many levels of ``subagents`` delegation the deep engine will
        compile (parent -> subagent -> subagent -> ...). Bounds recursion
        alongside the cycle check in ``src.core.am.celery.engine.subagents``."""
        return int(self._am.get("max_subagent_depth", 2))

    @property
    def lg_checkpoint_collection(self) -> str:
        return self._am.get("lg_checkpoint_collection", "am_lg_checkpoints")

    @property
    def lg_checkpoint_writes_collection(self) -> str:
        return self._am.get("lg_checkpoint_writes_collection", "am_lg_checkpoint_writes")

    @property
    def tool_timeout_seconds(self) -> int:
        """Install-wide per-tool-call wall timeout (an agent_task's own
        tool_timeout_seconds wins). A timed-out tool returns an error result to
        the model instead of stalling the run."""
        return int(self._am.get("tool_timeout_seconds", 120))

    @property
    def default_subagent_max_tool_calls(self) -> int:
        """Tool-call budget for a subagent whose item/overrides don't set one."""
        return int(self._am.get("default_subagent_max_tool_calls", 30))

    @property
    def stale_running_after_seconds(self) -> int:
        """A thread stuck in running/scheduled with no worker heartbeat for this
        long is reconciled to ERROR on the next read (worker died/SIGKILLed)."""
        return int(self._am.get("stale_running_after_seconds", 180))

    @property
    def cancel_poll_interval(self) -> float:
        """Mongo cancel-flag poll cadence (fallback to the Redis cancel channel).
        The streaming shell checks the resulting cancel_event between chunks, so
        effective cancel latency is ~one chunk."""
        return float(self._am.get("cancel_poll_interval", 0.5))

    # ---- web_search builtin tool ----
    # Provider is install-configured (`am.web_search_provider`); the matching
    # API key falls back to a secret so the `am:` section stays optional. Empty
    # provider ("") leaves the builtin returning its "not configured" message.
    @property
    def web_search_provider(self) -> str:
        return (self._am.get("web_search_provider") or "").strip().lower()

    @property
    def web_search_api_key(self) -> str:
        """API key for the configured provider. Explicit `am.web_search_api_key`
        wins; otherwise the provider's conventional secret (TAVILY_API_KEY /
        SERPER_API_KEY) is used."""
        explicit = self._am.get("web_search_api_key")
        if explicit:
            return str(explicit)
        secret_key = {"tavily": "TAVILY_API_KEY", "serper": "SERPER_API_KEY"}.get(
            self.web_search_provider
        )
        if secret_key:
            return get_secret(secret_key, "") or ""
        return ""

    @property
    def operators_dir(self) -> str:
        """Scratch dir where agent_task codeblocks are materialised before
        execution (kept separate from core's operators_dir)."""
        return self._am.get("operators_dir", "/tmp/la/am")

    @property
    def worker_config(self) -> dict[str, Any]:
        return self._celery.worker_config

    # ---- Google OAuth (one shared install-level app; used by the Gmail/Drive
    # connectors). client_secret is read from the secret store and never leaves
    # the backend / reaches the browser or a connection item. All three fall back
    # to env vars, so the `am:` section is optional. ----
    @property
    def google_oauth_client_id(self) -> str:
        return (
            self._am.get("google_oauth_client_id") or get_secret("GOOGLE_OAUTH_CLIENT_ID", "") or ""
        )

    @property
    def google_oauth_client_secret(self) -> str:
        return (
            self._am.get("google_oauth_client_secret")
            or get_secret("GOOGLE_OAUTH_CLIENT_SECRET", "")
            or ""
        )

    @property
    def google_oauth_redirect_uri(self) -> str:
        return (
            self._am.get("google_oauth_redirect_uri")
            or get_secret("GOOGLE_OAUTH_REDIRECT_URI", "")
            or ""
        )

    @property
    def google_picker_api_key(self) -> str:
        """GCP "API key" (Picker API enabled), distinct from the OAuth client id/secret
        above. Not a secret in the same sense (it's used client-side, referrer-restricted
        in the GCP console), but kept install-configured for consistency."""
        return (
            self._am.get("google_picker_api_key") or get_secret("GOOGLE_PICKER_API_KEY", "") or ""
        )

    # ---- Microsoft OAuth (one shared install-level Azure AD app; used by the OneDrive
    # storage connector, the OneDrive knowledge connector, and the OneDrive File Picker
    # v8 — see backend/src/am/connectors/oauth_providers.py). client_secret is read from
    # the secret store and never leaves the backend / reaches the browser or a connection
    # item. ----
    @property
    def microsoft_oauth_client_id(self) -> str:
        return (
            self._am.get("microsoft_oauth_client_id")
            or get_secret("MICROSOFT_OAUTH_CLIENT_ID", "")
            or ""
        )

    @property
    def microsoft_oauth_client_secret(self) -> str:
        return (
            self._am.get("microsoft_oauth_client_secret")
            or get_secret("MICROSOFT_OAUTH_CLIENT_SECRET", "")
            or ""
        )

    @property
    def microsoft_oauth_redirect_uri(self) -> str:
        return (
            self._am.get("microsoft_oauth_redirect_uri")
            or get_secret("MICROSOFT_OAUTH_REDIRECT_URI", "")
            or ""
        )


def get_redis_url(am_config: "AMConfig | None" = None) -> str:
    """Redis URL for push transport / cancel pub-sub. Reuses the broker db,
    honouring REDIS_HOST in Docker like CeleryConfig does."""
    cfg = am_config or AMConfig()
    url = cfg.broker_url
    redis_host = os.getenv("REDIS_HOST")
    if redis_host:
        url = url.replace("localhost", redis_host)
    return url
