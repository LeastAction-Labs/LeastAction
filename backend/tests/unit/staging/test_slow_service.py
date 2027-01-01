# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""A service that does not answer must not take the rest of the page with it."""

from unittest.mock import MagicMock

import pytest
import requests

from src.core.staging.catalog import CatalogClient, CatalogError
from src.core.staging.step_check import CHECK_SECONDS
from src.core.staging.validations import SERVICE_SECONDS
from src.core.task.action.sync_action_service import SYNC_ACTION_TIMEOUT_SECONDS


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        (requests.ReadTimeout(), "No answer after 8 seconds"),
        (requests.ConnectionError("http://backend:8000 refused"), "API could not be reached"),
    ],
)
def test_the_page_gets_a_reason_it_can_show(problem, message):
    client = CatalogClient("token", MagicMock(request=MagicMock(side_effect=problem)))
    with pytest.raises(CatalogError, match=message) as raised:
        client.run_sync_action({"item_laui": "a"}, SERVICE_SECONDS)
    assert "backend" not in str(raised.value)


def test_runs_and_jobs_together_end_before_the_page_call_does():
    assert 2 * SERVICE_SECONDS < SYNC_ACTION_TIMEOUT_SECONDS


def test_the_wait_check_gives_up_soon():
    http = MagicMock(request=MagicMock(side_effect=requests.ReadTimeout()))
    with pytest.raises(CatalogError, match=f"No answer after {CHECK_SECONDS} seconds"):
        CatalogClient("token", http, timeout=CHECK_SECONDS).get("a")
    assert http.request.call_args.kwargs["timeout"] == CHECK_SECONDS
