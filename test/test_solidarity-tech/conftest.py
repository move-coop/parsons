"""Test fixtures for the SolidarityTech client."""

from __future__ import annotations

import datetime as dt
import os
from typing import TYPE_CHECKING

import pytest

from parsons.solidarity_tech import SolidarityTech

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.fixture
def st() -> SolidarityTech:
    """Create a SolidarityTech instance with a placeholder api key."""
    api_key = (
        os.environ.get("SOLIDARITY_TECH_BEARER_KEY")
        if "SOLIDARITY_TECH_BEARER_KEY" in os.environ
        else "SOME_BEARER_KEY"
    )
    return SolidarityTech(api_token=api_key)


@pytest.fixture
def format_ts() -> Callable[[int, int], str]:
    """Fixturize format_ts function to format a string in SolidarityTech's timestamp format."""

    def format_ts(ts: int, tz_offset: int) -> str:
        """Format a timestamp as a string in the format 'YYYY-MM-DDTHH:MM:SS.000Z'."""
        timestamp_timezone = dt.timezone(dt.timedelta(hours=tz_offset))
        timestamp_datetime = dt.datetime.fromtimestamp(ts, dt.UTC).astimezone(timestamp_timezone)
        timestamp_string = timestamp_datetime.strftime("%Y-%m-%dT%H:%M:%S.000%z")
        return f"{timestamp_string[:-2]}:{timestamp_string[-2:]}"

    return format_ts
