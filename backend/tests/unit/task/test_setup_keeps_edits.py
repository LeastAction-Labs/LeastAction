# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Setup runs again on every upgrade. A skill people edit keeps its text, and a
LeastAction-owned skill is still refreshed from the repo."""

import asyncio
from unittest.mock import AsyncMock, patch

from bson import ObjectId

import setup


def _skill(learning_mode=None):
    body = {
        "item_type": "skill",
        "name": "Domain and Measures.md",
        "parent_laui": str(ObjectId()),
        "description": "Installer context",
        "content": "- Fiscal calendar: UNFILLED.",
    }
    if learning_mode:
        body["learning_mode"] = learning_mode
    return body


def _run(body, existing_laui):
    with patch.object(setup, "find_item", AsyncMock(return_value=existing_laui)) as find:
        return asyncio.run(setup._keep_existing_skill_content(None, body)), find


def test_edited_skill_keeps_its_text_on_a_rerun():
    body, _ = _run(_skill("suggest"), str(ObjectId()))
    assert "content" not in body and "learning_mode" not in body
    assert body["description"] == "Installer context" and body["name"] == "Domain and Measures.md"


def test_new_skill_takes_the_template():
    template = _skill("suggest")
    body, _ = _run(dict(template), None)
    assert body == template


def test_locked_and_plain_skills_are_refreshed_from_the_repo():
    for template in (_skill("locked"), _skill()):
        body, find = _run(dict(template), str(ObjectId()))
        assert body == template
        find.assert_not_called()
