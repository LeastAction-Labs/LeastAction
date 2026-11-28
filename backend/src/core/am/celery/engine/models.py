# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Chat-model construction shared by the deep engine, its subagents, and the
post-turn checkpoint model — one place that turns a resolved ``connection`` dict
into a LangChain chat model, so the three call sites don't each hardcode
``ChatAnthropic`` and diverge on provider support.

A connection's ``content`` picks its provider via ``provider`` (default:
``cfg.default_provider``, itself defaulting to ``"anthropic"``). Three families:

* ``anthropic``  -> ``ChatAnthropic``.
* ``qwen`` / ``openai-compatible`` -> ``ChatOpenAI`` against a
  connection-supplied ``base_url``. Every self-hosted server we care about
  (vLLM, TGI, SGLang, Ollama) speaks the OpenAI wire protocol, so the model
  FAMILY does not change the client — only the endpoint does.
* ``bedrock``    -> ``ChatBedrockConverse``. Bedrock hosts many families
  (Qwen, Llama, ...) behind ONE Converse API, so it is a provider in its
  own right rather than a mode of ``qwen``: the model id carries the
  family (``qwen.qwen3-32b-v1:0``), and the client is identical either way.
  Models served only through a cross-region inference profile — Qwen among
  them — need the geography prefix too (``us.qwen.qwen3-32b-v1:0``).
  An optional ``service_tier`` picks the processing tier: ``flex`` is cheaper
  and slower, which suits bulk agent work.

Provider-specific imports are deliberately deferred into their branches:
``langchain_aws`` is only needed by installs that actually use Bedrock, and a
missing extra should fail on the connection that wants it, not at startup.
"""

from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel

from src.core.am.config import AMConfig

# Providers routed through ChatOpenAI (OpenAI wire-compatible, self-hosted),
# mapped to the AMConfig property holding that provider's default base_url.
_OPENAI_COMPATIBLE_PROVIDERS = {
    "qwen": "qwen_base_url",
    "openai-compatible": "openai_compatible_base_url",
}

# Bedrock processing tiers (Converse ``service_tier``). "flex" is cheaper but
# slower and not offered for every model/region; "priority" is the reverse.
_BEDROCK_SERVICE_TIERS = {"priority", "default", "flex", "reserved"}


def _clean(value: Any) -> str | None:
    """Connection content stores unset credentials as ``""`` (the onboarding
    forms write empty strings, not nulls). Boto's credential chain only falls
    back to the instance IAM role when the key is None, so an empty string must
    become None or a role-based connection authenticates as ""."""
    text = str(value or "").strip()
    return text or None


def model_id(connection: dict, cfg: AMConfig) -> str:
    """The model id a ``connection`` resolves to — the string pricing keys off.

    Callers must NOT read it back off the built chat model: the constructors
    disagree on where it lands (``ChatAnthropic``/``ChatOpenAI`` keep ``.model``,
    ``ChatBedrockConverse`` accepts ``model=`` but stores ``.model_id``), so
    ``model.model`` raises AttributeError on Bedrock. Resolve it from the
    connection instead, the same way :func:`build_chat_model` does.
    """
    return connection.get("model", cfg.default_model)


def service_tier(connection: dict) -> str | None:
    """The Bedrock processing tier a ``connection`` runs on, or None.

    Pricing needs it for the same reason it needs :func:`model_id`: AWS charges
    Flex at half the Standard rate, so a cost estimate that ignores the tier is
    double the real figure — and the seeded Qwen connection defaults to Flex.
    Resolved from the connection rather than the built client, so it stays
    correct for the non-Bedrock providers that have no such attribute.
    """
    return (str(connection.get("service_tier") or "").strip().lower()) or None


def build_chat_model(
    connection: dict,
    cfg: AMConfig,
    callbacks: list[BaseCallbackHandler] | None = None,
) -> BaseChatModel:
    """Build the chat model a resolved ``connection`` describes.

    ``connection`` is a connection item's ``content`` dict, passed through
    verbatim by the engine — so a new provider needs no catalog schema change,
    only new keys in that dict.
    """
    provider = (connection.get("provider") or cfg.default_provider or "anthropic").strip().lower()
    model = model_id(connection, cfg)
    max_tokens = connection.get("token_limit", 8192)
    api_key = connection.get("api_key", "")

    if provider in _OPENAI_COMPATIBLE_PROVIDERS:
        from langchain_openai import ChatOpenAI

        cfg_attr = _OPENAI_COMPATIBLE_PROVIDERS[provider]
        base_url = connection.get("base_url") or getattr(cfg, cfg_attr)
        if not base_url:
            raise ValueError(
                f"connection provider={provider!r} needs a base_url "
                f"(set it on the connection's content, or am.{cfg_attr} in system.yml)"
            )
        return ChatOpenAI(
            base_url=base_url,
            # Self-hosted servers usually accept any non-empty key; ChatOpenAI
            # refuses to construct without one.
            api_key=api_key or "not-needed",
            model=model,
            max_tokens=max_tokens,
            temperature=0.0,
            callbacks=callbacks,
        )

    if provider == "bedrock":
        from langchain_aws import ChatBedrockConverse

        region = _clean(connection.get("region")) or cfg.bedrock_region
        if not region:
            raise ValueError(
                "connection provider='bedrock' needs a region (set it on the "
                "connection's content, or am.bedrock_region in system.yml)"
            )
        # Processing tier: "flex" trades latency for a lower per-token rate,
        # which suits batch-shaped agent work (a long section-by-section
        # loop over one document) far better than interactive chat.
        # Passed through only when set, so the account default applies
        # otherwise — and an unsupported tier must fail on the connection that
        # asked for it, not silently downgrade to standard rates.
        service_tier = (_clean(connection.get("service_tier")) or "").lower() or None
        if service_tier and service_tier not in _BEDROCK_SERVICE_TIERS:
            raise ValueError(
                f"connection service_tier={service_tier!r} is not valid — "
                f"expected one of {', '.join(sorted(_BEDROCK_SERVICE_TIERS))}"
            )
        extra: dict[str, Any] = {"service_tier": service_tier} if service_tier else {}

        # Empty credentials => let boto3 resolve the instance/task IAM role.
        return ChatBedrockConverse(
            model=model,
            region_name=region,
            aws_access_key_id=_clean(connection.get("aws_access_key_id")),
            aws_secret_access_key=_clean(connection.get("aws_secret_access_key")),
            aws_session_token=_clean(connection.get("aws_session_token")),
            max_tokens=max_tokens,
            temperature=0.0,
            callbacks=callbacks,
            **extra,
        )

    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        api_key=api_key,
        model=model,
        max_tokens=max_tokens,
        temperature=0.0,
        callbacks=callbacks,
        # Top-level auto-caching: the direct Anthropic API accepts
        # ``cache_control`` as a request param and places the breakpoints
        # itself, so an agent's stable prefix (tools + system prompt) is a
        # cache read on every turn after the first instead of full-price
        # input. langchain passes model_kwargs straight into the payload;
        # only ``_llm_type == "anthropic-chat"`` gets the top-level form,
        # which is why this lives in the Anthropic branch and not in the
        # Bedrock one above.
        #
        # Caching changes what a turn costs, so pricing must read the cache
        # meters too — see engine/pricing.usage_cost_usd.
        model_kwargs={"cache_control": {"type": "ephemeral"}},
    )


# Bedrock geographies whose prefix turns a bare on-demand model id into a
# cross-region inference profile id.
_INFERENCE_PROFILE_PREFIXES = ("us.", "eu.", "apac.", "us-gov.")


def explain_failure(exc: Exception, connection: dict, cfg: AMConfig) -> str:
    """A run's failure, with the provider's terser messages made actionable.

    Providers report a misconfigured connection in terms of their own API, not
    the user's: Bedrock answers a model that exists but is only reachable
    through an inference profile with "The provided model identifier is
    invalid", naming neither the model nor the fix. The reason is stored on the
    thread and shown to whoever ran it, so it has to say what to change.

    Anything not recognised passes through verbatim — a wrong guess dressed up
    as a diagnosis is worse than the raw error.
    """
    text = str(exc)
    if not connection:  # failed before one was resolved — nothing to diagnose against
        return text
    model = model_id(connection, cfg)
    if "model identifier is invalid" in text and not model.startswith(_INFERENCE_PROFILE_PREFIXES):
        region = _clean(connection.get("region")) or cfg.bedrock_region or "?"
        geo = region.split("-")[0] or "us"
        return (
            f"{text} Bedrock rejected model={model!r} in region {region}. Models "
            "served only through a cross-region inference profile (Qwen among "
            f"them) need the geography prefix — try '{geo}.{model}'."
        )
    return text
