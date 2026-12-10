import json

import pytest
from conftest import COOKIES, call_tool, oauth_login
from fake_mfp import FakeMfp

from mfp_mcp.mfp import Mfp, MfpError, kg_to_lb, lb_to_kg, parse_cookie_header
from mfp_mcp.store import Store


def test_kg_lb_conversion():
    assert kg_to_lb(93.5) == 206.1
    assert kg_to_lb(100.0) == 220.5
    assert lb_to_kg(206.1) == 93.5
    assert lb_to_kg(220.5) == 100.0


async def test_log_then_get_weight_roundtrip(tmp_path):
    fake = FakeMfp()
    mfp = Mfp(Store(tmp_path / "x.db", "k"), fake.transport())
    mfp.set_cookies(parse_cookie_header(COOKIES))
    logged = await mfp.log_weight(93.5, "2026-11-27")
    assert logged["date"] == "2026-11-27"
    assert logged["weight_kg"] == 93.5
    assert logged["weight_lb"] == 206.1
    entries = await mfp.measurements()
    assert any(e["date"] == "2026-11-27" and e["weight_kg"] == 93.5 for e in entries)
    assert entries == sorted(entries, key=lambda e: e["date"])


async def test_get_weight_filtering_by_date_range(tmp_path):
    fake = FakeMfp()
    mfp = Mfp(Store(tmp_path / "x.db", "k"), fake.transport())
    mfp.set_cookies(parse_cookie_header(COOKIES))
    await mfp.log_weight(95.0, "2026-11-06")
    await mfp.log_weight(94.0, "2026-11-20")
    await mfp.log_weight(93.5, "2026-11-27")
    entries = await mfp.measurements(start_date="2026-11-20", end_date="2026-11-27")
    assert [e["date"] for e in entries] == ["2026-11-20", "2026-11-27"]
    assert [e["weight_kg"] for e in entries] == [94.0, 93.5]


async def test_log_weight_validation(tmp_path):
    fake = FakeMfp()
    mfp = Mfp(Store(tmp_path / "x.db", "k"), fake.transport())
    mfp.set_cookies(parse_cookie_header(COOKIES))
    for bad in (10.0, 29.9, 300.1, 400.0):
        with pytest.raises(MfpError):
            await mfp.log_weight(bad, "2026-12-10")


def _tool_data(result):
    """Return the structured result of a tools/call, whether structured or text JSON."""
    if "structuredContent" in result:
        return result["structuredContent"]
    text = result["content"][0]["text"]
    return json.loads(text)


def test_mcp_get_and_log_weight(env):
    client, mfp, _ = env
    mfp.set_cookies(parse_cookie_header(COOKIES))
    tok, _ = oauth_login(client)
    data = _tool_data(call_tool(client, tok["access_token"], "get_weight"))
    assert data["latest"]["date"] == "2026-11-27"
    assert data["latest"]["weight_kg"] == 93.5
    data = _tool_data(call_tool(client, tok["access_token"], "log_weight", {"weight_kg": 93.0, "date": "2026-12-04"}))
    assert data["logged"]["date"] == "2026-12-04"
    assert data["logged"]["weight_kg"] == 93.0
    assert data["latest"]["weight_kg"] == 93.0
    data = _tool_data(call_tool(client, tok["access_token"], "get_weight", {"start_date": "2026-12-01"}))
    assert [e["date"] for e in data["entries"]] == ["2026-12-04"]
    assert data["change_kg"] is None


def test_mcp_log_weight_validation_is_tool_error(env):
    client, mfp, _ = env
    mfp.set_cookies(parse_cookie_header(COOKIES))
    tok, _ = oauth_login(client)
    result = call_tool(client, tok["access_token"], "log_weight", {"weight_kg": 10.0, "date": "2026-12-10"})
    assert result.get("isError") is True
    assert "30" in str(result) and "300" in str(result)
