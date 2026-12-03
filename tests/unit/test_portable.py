"""Regression checks for the portable statistics and chart tools."""

import json
from types import SimpleNamespace

import pytest

from dbchat.config import Settings
from dbchat.domain.query import QueryResult
from dbchat.tools import build_registry
from dbchat.tools.portable import Calculation, Chart, calculate, draw
from dbchat.tools.registry import ToolContext


@pytest.fixture
def context(tmp_path):
    rows = [
        {"地区": "甲", "季度": "二季度", "通过": 8, "应训": 10},
        {"地区": "乙", "季度": "二季度", "通过": 5, "应训": 10},
        {"地区": "甲", "季度": "三季度", "通过": 0, "应训": 0},
    ]
    query = QueryResult(sql="", columns=list(rows[0]), rows=rows, row_count=len(rows))
    return ToolContext(
        ctx=SimpleNamespace(query_results=[query]), settings=Settings(var_dir=tmp_path)
    )


@pytest.mark.asyncio
async def test_statistics_and_zero_denominator(context):
    result = await calculate(Calculation(query=1, operation="median", column="通过"), context)
    assert json.loads(result.content)["结果"]["结果"] == 5
    result = await calculate(
        Calculation(query=1, operation="ratio", column="通过", other="应训"), context
    )
    assert json.loads(result.content)["结果"] == [[1, 0.8], [2, 0.5], [3, None]]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["bar", "line", "pie"])
async def test_render_png(context, kind):
    if kind == "pie":
        context.ctx.query_results[0].rows.pop()
    params = Chart(
        query=1,
        kind=kind,
        chart_title="分区对比",
        category="地区",
        values=["通过"],
        series=None if kind == "pie" else "季度",
    )
    outcome = await draw(params, context)
    assert outcome.ok, outcome.content
    name = outcome.artifacts[0].url.split("/")[-1]
    assert (context.settings.artifacts_dir / name).read_bytes().startswith(b"\x89PNG")


@pytest.mark.asyncio
async def test_incomplete_or_ambiguous_data_is_rejected(context):
    params = Chart(query=1, kind="bar", chart_title="对比", category="地区", values=["通过"])
    assert not (await draw(params, context)).ok
    context.ctx.query_results[0].truncated = True
    assert not (await calculate(Calculation(query=1, operation="sum", column="通过"), context)).ok


def test_portable_registry(monkeypatch):
    monkeypatch.setattr("dbchat.tools.shutil.which", lambda name: None)
    registry = build_registry(Settings())
    assert registry.for_agent("compute") == ("calculate",)
    assert registry.for_agent("visualize") == ("draw_chart",)
    assert (
        "chart_title" in registry.require("draw_chart").definition()["input_schema"]["properties"]
    )
