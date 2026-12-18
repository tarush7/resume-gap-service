"""Parse one complete JSON reply, accepting a single optional Markdown fence."""

import re
from typing import TypeVar

from pydantic import BaseModel


Reply = TypeVar("Reply", bound=BaseModel)


def parse_complete_response(raw: str, reason: str, schema: type[Reply]) -> Reply:
    if reason != "stop" or not isinstance(raw, str):
        raise ValueError("Incomplete or invalid model response")
    text = raw.strip()
    fence = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", text, re.S | re.I)
    if fence:
        text = fence[1]
    return schema.model_validate_json(text)
