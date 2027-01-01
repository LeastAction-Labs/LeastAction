# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.

from __future__ import annotations

from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

# USD per 1M tokens, (input, output). Anthropic rates are the first-party API
# prices — this is what ``ChatAnthropic`` connections are billed at.
_PRICE_PER_M_TOKENS: dict[str, tuple[float, float]] = {
    # Fable/Mythos are the only Claude ids above Opus rates — without a row
    # each they fall to the claude- family default and bill at half.
    "claude-fable-5-1": (10.00, 50.00),
    "claude-fable-5": (10.00, 50.00),
    "claude-mythos-5-1": (10.00, 50.00),
    "claude-mythos-5": (10.00, 50.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "qwen.qwen3-235b": (0.2266, 0.9064),
    "qwen.qwen3-next-80b": (0.15, 1.20),
    "qwen.qwen3-32b": (0.1545, 0.6180),
    "qwen.qwen3-coder": (0.1545, 0.6180),
    "qwen.": (0.1545, 0.6180),
    "qwen": (0.0, 0.0),
}
# An unrecognised Claude id must not fall through to the (much cheaper) qwen
# default — bill it at the top of the range so cost is never under-reported.
_FAMILY_DEFAULTS: dict[str, tuple[float, float]] = {
    "claude-": (5.00, 25.00),
}
_DEFAULT_PRICE = (0.1545, 0.6180)

_REGION_PREFIXES = ("eu.", "us.", "us-gov.", "apac.", "sa.", "amer.", "global.", "jp.", "au.")

_TIER_MULTIPLIERS = {"flex": 0.5, "batch": 0.5}


def _base_model(model: str) -> str:
    for prefix in _REGION_PREFIXES:
        if model.startswith(prefix):
            model = model[len(prefix) :]
            break
    if model.startswith("anthropic."):
        model = model[len("anthropic.") :]
    return model


def _price_for(model: str) -> tuple[float, float]:
    """Longest known prefix wins, so dated ids (``claude-haiku-4-5-20251001``)
    and Bedrock version suffixes (``qwen.qwen3-32b-v1:0``) price correctly."""
    model = _base_model(model)
    if model in _PRICE_PER_M_TOKENS:
        return _PRICE_PER_M_TOKENS[model]
    for known in sorted(_PRICE_PER_M_TOKENS, key=len, reverse=True):
        if model.startswith(known):
            return _PRICE_PER_M_TOKENS[known]
    for family, price in _FAMILY_DEFAULTS.items():
        if model.startswith(family):
            return price
    return _DEFAULT_PRICE


# Cache tokens bill at their own multiple of the model's input rate: a read is
# a tenth of full price, a 5-minute write a quarter more, a 1-hour write double.
# Leaving these out is not a rounding error — on a warm agent loop the prefix is
# almost entirely cache reads, so pricing them as fresh input over-reports the
# run by roughly 10x on its input side and trips cost_ceiling_thread_usd early.
# ponytail: one multiplier set for every Claude model. Fable 5.1 reads are
# $0.25/MTok (0.025x, not 0.1x) — split per-model if a Fable connection appears.
_CACHE_READ_MULT = 0.1
_CACHE_WRITE_5M_MULT = 1.25
_CACHE_WRITE_1H_MULT = 2.0


def usage_cost_usd(
    model: str,
    input_tokens: float,
    output_tokens: float,
    service_tier: str | None = None,
    cache_read: float = 0,
    cache_write_5m: float = 0,
    cache_write_1h: float = 0,
) -> float:
    """``input_tokens`` is langchain's total input, which already *includes* the
    cached tokens — they are taken back out here and rebilled at their own rate.
    Passing only (model, input, output) keeps the old full-price behaviour, which
    is correct for a connection with no caching."""
    inp, out = _price_for(model)
    multiplier = _TIER_MULTIPLIERS.get((service_tier or "").strip().lower(), 1.0)
    cached = float(cache_read or 0) + float(cache_write_5m or 0) + float(cache_write_1h or 0)
    uncached = max(0.0, float(input_tokens or 0) - cached)
    cost = (
        uncached * inp
        + float(cache_read or 0) * inp * _CACHE_READ_MULT
        + float(cache_write_5m or 0) * inp * _CACHE_WRITE_5M_MULT
        + float(cache_write_1h or 0) * inp * _CACHE_WRITE_1H_MULT
        + float(output_tokens or 0) * out
    )
    return cost * multiplier / 1_000_000


def _meters(usage: Any) -> tuple[int, int, int, int, int]:
    """``(input, output, cache_read, cache_write_5m, cache_write_1h)`` off a
    langchain ``usage_metadata`` dict, or a raw Anthropic ``usage`` payload."""
    if not isinstance(usage, dict) or not usage:
        return (0, 0, 0, 0, 0)
    details = usage.get("input_token_details") or {}
    if details:
        read = int(details.get("cache_read") or 0)
        # langchain zeroes ``cache_creation`` once it has the per-TTL split,
        # so read the split first and only fall back to the rolled-up figure.
        w5 = int(details.get("ephemeral_5m_input_tokens") or 0)
        w1h = int(details.get("ephemeral_1h_input_tokens") or 0)
        if not (w5 or w1h):
            w5 = int(details.get("cache_creation") or 0)
    else:  # raw Anthropic usage — no per-TTL split, treat writes as 5-minute
        read = int(usage.get("cache_read_input_tokens") or 0)
        w5 = int(usage.get("cache_creation_input_tokens") or 0)
        w1h = 0
    return (
        int(usage.get("input_tokens") or 0),
        int(usage.get("output_tokens") or 0),
        read,
        w5,
        w1h,
    )


def cost_of_usage(model: str, usage: Any, service_tier: str | None = None) -> float:
    """Cost of one model response from its usage dict, cache meters included."""
    inp, out, read, w5, w1h = _meters(usage)
    return usage_cost_usd(model, inp, out, service_tier, read, w5, w1h)


def cost_of_message(message: Any, model: str, service_tier: str | None = None) -> float:
    """Cost of one model response, cache meters included. The single entry point
    every caller uses, so a pricing change lands in one place."""
    return cost_of_usage(model, _usage_of(message), service_tier)


def _usage_of(message: Any) -> dict:
    usage = getattr(message, "usage_metadata", None)
    if isinstance(usage, dict) and usage:
        return usage
    return (getattr(message, "response_metadata", None) or {}).get("usage") or {}


def _extract_usage(message: Any) -> tuple[int, int, int, int, int]:
    return _meters(_usage_of(message))


class UsageAccumulator(BaseCallbackHandler):
    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.cache_read_tokens = 0
        self.cache_write_5m_tokens = 0
        self.cache_write_1h_tokens = 0

    def on_llm_end(self, response: Any, **_kwargs: Any) -> None:
        for generations in getattr(response, "generations", None) or []:
            for gen in generations or []:
                message = getattr(gen, "message", None)
                if message is None:
                    continue
                inp, out, read, w5, w1h = _extract_usage(message)
                self.input_tokens += inp
                self.output_tokens += out
                self.cache_read_tokens += read
                self.cache_write_5m_tokens += w5
                self.cache_write_1h_tokens += w1h

    def cost_usd(self, model: str, service_tier: str | None = None) -> float:
        return usage_cost_usd(
            model,
            self.input_tokens,
            self.output_tokens,
            service_tier,
            self.cache_read_tokens,
            self.cache_write_5m_tokens,
            self.cache_write_1h_tokens,
        )
