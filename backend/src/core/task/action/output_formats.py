# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Formats a sync action can promise to return (`output_format` on the action).

A page reads a sync action's result directly, so the API checks it here first. Core only knows
the format: the action holds everything about the service it asks (Dataform, dbt, Airflow, ...).
"""

from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.common.exceptions import UnprocessableEntityError
from src.core.staging.schedule import ScheduleError, next_run

State = Literal["pending", "running", "succeeded", "failed", "skipped", "cancelled"]


FINAL_STATES = {"succeeded", "failed", "skipped", "cancelled"}
# A web address, or a page of LeastAction itself.
LINK = r"^(https?://|/([^/\\]|$))"


class _Format(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Run(_Format):
    id: str
    # None when the service does not know it. The page then goes by the run's start time.
    commit: str | None = Field(default=None, pattern="^[0-9a-f]{40}$")
    state: State
    # False for a run that a person started.
    scheduled: bool = True
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None
    url: str | None = Field(default=None, pattern=LINK)


class RunSchedule(_Format):
    cron: str
    time_zone: str = "UTC"
    # Worked out from cron when the service does not give it.
    next_run: AwareDatetime | None = None

    @model_validator(mode="after")
    def fill_next_run(self):
        try:
            self.next_run = self.next_run or next_run(self.cron, self.time_zone)
        except ScheduleError as e:
            raise ValueError(str(e)) from e
        return self


class RunStatus(_Format):
    """The latest runs of one stage's pipeline, without their jobs (see RunDetails)."""

    runs: list[Run]
    schedule: RunSchedule | None = None
    # The commit the next run will use, when the service knows it.
    released_commit: str | None = Field(default=None, pattern="^[0-9a-f]{40}$")

    @model_validator(mode="after")
    def newest_first(self):
        self.runs.sort(key=lambda run: run.start.timestamp() if run.start else 0, reverse=True)
        return self


class Job(_Format):
    """A part of a run that a validation can wait for: a table, a dbt model, an Airflow task."""

    name: str
    state: State
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None
    error: str | None = None
    url: str | None = Field(default=None, pattern=LINK)


class RunDetails(_Format):
    """One page of the jobs of one run. The API asks for page after page and keeps a copy."""

    # Of the run, not of this page.
    state: State
    # False if a finished run can still change, for example because a job can be repeated.
    final: bool | None = None
    items: list[Job]
    next_page_token: str | None = None

    @model_validator(mode="after")
    def fill_final(self):
        if self.final is None:
            self.final = self.state in FINAL_STATES
        return self


OUTPUT_FORMATS: dict[str, type[BaseModel]] = {"run_status": RunStatus, "run_details": RunDetails}


def check_output(output_format: str, result: Any, action_name: str) -> dict[str, Any]:
    model = OUTPUT_FORMATS.get(output_format)
    if model is None:
        raise UnprocessableEntityError(
            message=f"Action '{action_name}' names an unknown output format '{output_format}'"
        )
    try:
        return model.model_validate(result).model_dump(mode="json")
    except ValidationError as e:
        problems = [
            f"{'.'.join(str(part) for part in error['loc']) or 'result'}: {error['msg']}"
            for error in e.errors()[:5]
        ]
        raise UnprocessableEntityError(
            message=f"Action '{action_name}' did not return the {output_format} format",
            detail="; ".join(problems),
        ) from e
