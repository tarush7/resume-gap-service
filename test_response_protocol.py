import pytest
from pydantic import BaseModel

from career_intelligence.response_protocol import parse_complete_response


class Reply(BaseModel):
    items: list[str]


@pytest.mark.parametrize("raw", ['{"items":[]}', '```json\n{"items":[]}\n```',
                                 '```\r\n{"items":[]}\r\n```'])
def test_complete(raw):
    assert parse_complete_response(raw, "stop", Reply).items == []


@pytest.mark.parametrize("raw,reason", [('{"items":[]}', "length"),
                                        ('prefix\n```json\n{"items":[]}\n```', "stop"),
                                        ('{"items":', "stop"), ('{"items":123}', "stop")])
def test_incomplete(raw, reason):
    with pytest.raises(ValueError):
        parse_complete_response(raw, reason, Reply)
