"""Typed calculations and charts over the current query results."""

from __future__ import annotations

import json
import math
import statistics
import threading
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Literal

import anyio
from pydantic import BaseModel, ConfigDict, Field

from dbchat.domain.query import Artifact, QueryResult
from dbchat.tools.registry import ToolContext, ToolOutcome
from dbchat.tools.sandbox import ARTIFACT_ROUTE_PREFIX, cleanup_artifacts

_RENDER_LOCK = threading.Lock()
_COLORS = ("#087F83", "#E28743", "#456DAA", "#9063AC", "#749347", "#BB546A")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: int = Field(ge=1, description="查询结果编号，从 1 开始")


class Calculation(Selection):
    operation: Literal["sum", "mean", "median", "min", "max", "stdev", "ratio", "difference"]
    column: str
    other: str | None = Field(None, description="比值的分母列或差值的减数列")
    label: str | None = Field(None, description="逐行计算时保留的分类列")


class Chart(Selection):
    kind: Literal["bar", "line", "pie"]
    chart_title: str = Field(min_length=1, max_length=80)
    category: str = Field(description="横轴或饼图分类列")
    values: list[str] = Field(min_length=1, max_length=6, description="数值列名列表")
    series: str | None = Field(None, description="长表分组列，如季度。宽表留空")
    unit: str = Field("", max_length=12, description="显示单位，如人次、%、元")
    fraction: bool = Field(False, description="仅当原值为0到1的比率且要转成百分数时为真")


def select(results: list[QueryResult], index: int, columns: list[str | None]) -> QueryResult:
    if index > len(results):
        raise ValueError("查询编号不存在")
    result = results[index - 1]
    if not result.rows or result.truncated:
        raise ValueError("需要完整且非空的查询结果，请先按目标维度汇总")
    if any(c is not None and c not in result.columns for c in columns):
        raise ValueError(f"列名不匹配，可用列为 {result.columns}")
    return result


def number(value: object) -> float:
    raw = str(value).strip().replace(",", "").removesuffix("%")
    try:
        n = float(raw)
    except ValueError as exc:
        raise ValueError("所选列含空值或非数值，请调整查询") from exc
    if not math.isfinite(n):
        raise ValueError("数值必须有限")
    return n


async def calculate(params: Calculation, ctx: ToolContext) -> ToolOutcome:
    try:
        data = select(
            ctx.ctx.query_results, params.query, [params.column, params.other, params.label]
        )
        op = params.operation
        if op in ("ratio", "difference"):
            if not params.other:
                raise ValueError("请指定第二个数值列")
            if len(data.rows) > 200:
                raise ValueError("请先汇总到 200 行以内")
            output = []
            for i, row in enumerate(data.rows, 1):
                a, b = number(row[params.column]), number(row[params.other])
                value = a - b if op == "difference" else (a / b if b else None)
                output.append([row[params.label] if params.label else i, value])
        else:
            values = [number(r[params.column]) for r in data.rows if r[params.column] is not None]
            if not values:
                raise ValueError("没有可统计的数值")
            functions = dict(
                sum=math.fsum,
                mean=statistics.mean,
                median=statistics.median,
                min=min,
                max=max,
                stdev=statistics.stdev,
            )
            output = {"有效样本数": len(values), "结果": functions[op](values)}
        content = json.dumps(
            {"操作": params.model_dump(), "结果": output},
            ensure_ascii=False,
            allow_nan=False,
            default=str,
        )
        return ToolOutcome(ok=True, summary="统计完成", content=content)
    except (ValueError, OverflowError) as exc:
        return ToolOutcome.failure(str(exc))


def chart_data(params: Chart, result: QueryResult):
    if params.series and len(params.values) != 1:
        raise ValueError("长表请指定一个数值列和一个分组列")
    labels = []
    groups = defaultdict(dict)
    for row in result.rows:
        label = str(row[params.category])
        if label not in labels:
            labels.append(label)
        for col in params.values:
            group = str(row[params.series]) if params.series else col
            if label in groups[group]:
                raise ValueError("分类重复，请指定分组列或先按分类汇总")
            raw = row[col]
            if params.fraction and str(raw).strip().endswith("%"):
                raise ValueError("原值已是百分数，请关闭比率转换")
            groups[group][label] = number(raw) * (100 if params.fraction else 1)
    if len(labels) > 40 or len(groups) > 6:
        raise ValueError("图表最多展示40个分类和6个系列，请缩小范围")
    return labels, groups


def render(params: Chart, result: QueryResult, directory: Path) -> Artifact:
    labels, groups = chart_data(params, result)
    unit = "%" if params.fraction else params.unit
    with _RENDER_LOCK:
        import matplotlib as mpl
        from matplotlib import font_manager
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        fonts = {f.name for f in font_manager.fontManager.ttflist}
        choices = [
            "Microsoft YaHei",
            "PingFang SC",
            "Hiragino Sans GB",
            "Heiti SC",
            "SimHei",
            "Noto Sans CJK SC",
            "Sarasa Gothic SC",
            "SimSun",
        ]
        family = [name for name in choices if name in fonts] + ["DejaVu Sans"]
        style = {
            "font.family": family,
            "axes.unicode_minus": False,
            "text.parse_math": False,
            "text.usetex": False,
            "text.color": "#223449",
            "axes.labelcolor": "#40556B",
        }
        with mpl.rc_context(style):
            fig = Figure(figsize=(10, 5.6), dpi=150, layout="constrained")
            FigureCanvasAgg(fig)
            ax = fig.subplots()
            ax.set_title(params.chart_title, loc="left", fontsize=17, pad=19)
            if params.kind == "pie":
                values = list(next(iter(groups.values())).values())
                if len(groups) != 1 or len(labels) > 10 or min(values) < 0 or sum(values) <= 0:
                    raise ValueError("饼图需要一个非负系列、正合计和至多10个分类")
                ax.pie(
                    values,
                    labels=labels,
                    colors=_COLORS,
                    autopct="%.1f%%",
                    wedgeprops={"edgecolor": "white", "linewidth": 2},
                )
            else:
                width = 0.76 / len(groups)
                for i, (name, points) in enumerate(groups.items()):
                    ys = [points.get(label, math.nan) for label in labels]
                    if params.kind == "line":
                        ax.plot(
                            range(len(labels)), ys, marker="o", lw=2.4, color=_COLORS[i], label=name
                        )
                    else:
                        xs = [j + (i - (len(groups) - 1) / 2) * width for j in range(len(labels))]
                        bars = ax.bar(xs, ys, width * 0.94, color=_COLORS[i], label=name)
                        if len(labels) * len(groups) <= 18:
                            ax.bar_label(
                                bars,
                                labels=[
                                    f"{v:.2f}".rstrip("0").rstrip(".")
                                    + ("%" if unit == "%" else "")
                                    if math.isfinite(v)
                                    else ""
                                    for v in ys
                                ],
                                padding=4,
                                fontsize=9,
                            )
                ax.set_xticks(range(len(labels)), labels, rotation=35 if len(labels) > 8 else 0)
                ax.set_ylabel(unit or (params.values[0] if len(params.values) == 1 else ""))
                ax.set_axisbelow(True)
                ax.grid(axis="y", color="#E1E7ED")
                ax.spines[["top", "right", "left"]].set_visible(False)
                ax.margins(y=0.16)
                if len(groups) > 1:
                    ax.legend(
                        frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncols=3
                    )
            directory.mkdir(parents=True, exist_ok=True)
            ident = "chart_" + uuid.uuid4().hex
            target = directory / (ident + ".png")
            temp = target.with_suffix(".tmp")
            try:
                fig.savefig(temp, format="png", facecolor="white")
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
                fig.clear()
            cleanup_artifacts(directory)
    return Artifact(
        artifact_id=ident,
        kind="chart",
        url=f"{ARTIFACT_ROUTE_PREFIX}/{target.name}",
        title=params.chart_title,
    )


async def draw(params: Chart, ctx: ToolContext) -> ToolOutcome:
    try:
        data = select(
            ctx.ctx.query_results, params.query, [params.category, params.series, *params.values]
        )
        chart = await anyio.to_thread.run_sync(render, params, data, ctx.settings.artifacts_dir)
    except (ValueError, OSError, ImportError) as exc:
        return ToolOutcome.failure(f"绘图失败，{exc}")
    return ToolOutcome(
        ok=True, summary="已生成图表", content=f"已生成《{chart.title}》", artifacts=(chart,)
    )
