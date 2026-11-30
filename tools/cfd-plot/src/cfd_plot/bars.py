"""Bar charts that read as a breakdown: categories, their parts, and a Total.

A CFD bar chart is almost always a **breakdown**: the drag of an aircraft split
into fuselage, wing, tail; the cost of a run split into mesh, solve, post. Each
category is a share of a whole, and the whole — the ``Total`` — is a number of
its own, *not* the sum of the bars: interference drag, overheads, rounding all
live in the gap. This module draws that, paper-ready by default:

    from cfd_plot import Split, plot_bars

    data = {
        "Config A": {"Fuselage": 120.0, "Wing": Split(210.0, {"Pressure": 0.8,
                                                              "Friction": 0.2}),
                     "Tail": 45.0, "Total": 395.0},
        "Config B": {"Fuselage": 118.0, "Wing": 190.0, "Tail": 47.0, "Total": 370.0},
    }
    plot_bars(ax, data, sort="descending")

What you get without asking
---------------------------
* one group of bars per category, one bar per **series**, side by side;
* above each bar, its **percentage of the series' Total** (the Total bar itself
  carries its value — "100 %" says nothing);
* the Total **last**, set slightly apart behind a dotted rule, whatever the sort;
* a category split into **components** (``Split`` or a plain ``{part: value}``
  dict) drawn stacked, in tints of its series colour, with each part's share
  written inside its segment when it fits;
* a light grid on the value axis only, behind the bars; no ticks on the
  category axis; the value axis anchored at zero; headroom so no label ever
  leaves the frame; category names rotated only when they would collide.

Choices worth knowing
---------------------
**The Total is always given, never computed.** A breakdown whose Total is the
sum of its bars cannot show the interference term, and a silently computed one
would make every percentage plausible and wrong. A series without the Total
category is refused (``KeyError`` naming the series). ``show_total=False`` hides
the bar but keeps it as the denominator.

**Colour is the series, lightness is the component.** With several series and
components at once, a component keeps the same *tint level* in every series, so
the legend can show it once, in grey. ``hatches=True`` adds a hatch per
component for a black-and-white print.

**Comparing series** — :func:`plot_bar_comparison` adds a panel under the bars
with each series' difference to a reference series, relative (``%``) or
absolute, on an axis symmetric about zero. A zero reference in relative mode is
a hole, not an infinity.

Data can come as nested dicts (:func:`bar_data`) or as a long DataFrame
(:func:`bar_data_from_frame`); both land in one :class:`BarData`.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Union

import matplotlib as mpl
from matplotlib.colors import to_rgb
from matplotlib.patches import Patch

from .mpl_template import make_legend, new_figure
from .palettes import palette_colors

__all__ = [
    "BarData",
    "BarResult",
    "Split",
    "bar_data",
    "bar_data_from_frame",
    "plot_bar_comparison",
    "plot_bars",
]

#: Default palette: Tol's bright scheme. Okabe-Ito, the line default, opens on
#: black — right for one curve, a black slab for one bar.
DEFAULT_BAR_PALETTE = "tol_bright"

_SORT_MODES = ("ascending", "descending", "name")
_LABEL_MODES = ("percent", "value", "both")
_HATCHES = ("", "///", "...", "xxx", "\\\\\\", "+++", "ooo", "---")
_NBSP = "\u00a0"
_MINUS = "\u2212"

# Gap between the last category and the Total, in category slots.
_TOTAL_GAP = 0.35
# Lightest tint a component may reach (fraction of white mixed in).
_MAX_TINT = 0.62
# Darkest a component may reach (fraction of black mixed in, as a negative).
_MIN_TINT = -0.28
_SUM_RTOL = 1e-6


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Split:
    """A category value divided into components.

    Parameters
    ----------
    value
        The category's value — the height of the whole bar.
    parts
        ``{component: share}``. With ``as_fraction=True`` (the default) shares
        are fractions of *value* and must sum to 1; otherwise they are absolute
        and must sum to *value*.
    """

    value: float
    parts: Mapping[str, float]
    as_fraction: bool = True

    def absolute_parts(self, where: str = "") -> dict[str, float]:
        """The parts in the value's own units, checked against the value."""
        parts = {str(k): float(v) for k, v in self.parts.items()}
        if not parts:
            raise ValueError(f"Split{where} has no parts.")
        total = sum(parts.values())
        if self.as_fraction:
            if not math.isclose(total, 1.0, rel_tol=_SUM_RTOL, abs_tol=1e-9):
                raise ValueError(f"Split{where}: fractions sum to {total:.6g}, not 1.")
            return {k: v * float(self.value) for k, v in parts.items()}
        if not math.isclose(total, float(self.value), rel_tol=_SUM_RTOL, abs_tol=1e-12):
            raise ValueError(f"Split{where}: parts sum to {total:.6g}, not to the value {float(self.value):.6g}.")
        return parts


CategoryValue = Union[float, int, Mapping[str, float], Split]


@dataclass(frozen=True)
class BarData:
    """The one structure every bar helper draws from.

    ``values[series][category]`` is the bar height (``nan`` when the series
    lacks the category); ``parts[series][category]`` maps components to
    absolute values, empty for an undivided bar. ``categories`` excludes the
    Total, which lives in ``total`` and in every series' values.
    """

    series: tuple[str, ...]
    categories: tuple[str, ...]
    components: tuple[str, ...]
    total: str
    values: Mapping[str, Mapping[str, float]]
    parts: Mapping[str, Mapping[str, Mapping[str, float]]]

    def value(self, series: str, category: str) -> float:
        return float(self.values[series].get(category, math.nan))

    def total_of(self, series: str) -> float:
        return self.value(series, self.total)

    def percent(self, series: str, category: str) -> float:
        """Share of the series' Total, in percent (``nan`` for a zero Total)."""
        total = self.total_of(series)
        if total == 0 or not math.isfinite(total):
            return math.nan
        return 100.0 * self.value(series, category) / total

    def with_categories(self, categories: Sequence[str]) -> BarData:
        return BarData(self.series, tuple(categories), self.components, self.total, self.values, self.parts)


def _finish(
    raw_values: dict[str, dict[str, float]],
    raw_parts: dict[str, dict[str, dict[str, float]]],
    order: list[str],
    components: list[str],
    total: str,
) -> BarData:
    for series, values in raw_values.items():
        if total not in values:
            seen = ", ".join(repr(c) for c in values) or "none"
            raise KeyError(
                f"Series {series!r} has no {total!r} category (categories seen: {seen}). "
                "The Total is never computed: give it, it is what the percentages are of."
            )
    if not raw_values:
        raise ValueError("No series to draw.")
    categories = tuple(c for c in order if c != total)
    return BarData(
        series=tuple(raw_values),
        categories=categories,
        components=tuple(components),
        total=total,
        values=raw_values,
        parts=raw_parts,
    )


def bar_data(data: Mapping[str, Mapping[str, CategoryValue]] | BarData, *, total: str = "Total") -> BarData:
    """Normalise ``{series: {category: value | {part: value} | Split}}``.

    A plain dict as a category value is a set of **absolute** parts whose sum
    is the bar; use :class:`Split` to give fractions of a stated value.
    """
    if isinstance(data, BarData):
        return data
    values: dict[str, dict[str, float]] = {}
    parts: dict[str, dict[str, dict[str, float]]] = {}
    order: list[str] = []
    components: list[str] = []
    for series, cats in data.items():
        s = str(series)
        values[s] = {}
        parts[s] = {}
        for category, raw in cats.items():
            c = str(category)
            where = f" ({s!r}, {c!r})"
            if isinstance(raw, Split):
                p = raw.absolute_parts(where)
                v = float(raw.value)
            elif isinstance(raw, Mapping):
                p = Split(sum(float(x) for x in raw.values()), raw, as_fraction=False).absolute_parts(where)
                v = sum(p.values())
            else:
                p = {}
                v = float(raw)
            values[s][c] = v
            parts[s][c] = p
            if c not in order:
                order.append(c)
            for comp in p:
                if comp not in components:
                    components.append(comp)
    return _finish(values, parts, order, components, total)


def bar_data_from_frame(
    df: Any,
    *,
    value: str,
    category: str,
    series: str | None = None,
    component: str | None = None,
    component_as: str = "value",
    total: str = "Total",
) -> BarData:
    """Read a long DataFrame — one row per (series, category[, component]).

    Parameters
    ----------
    value, category
        Column names of the bar value and of the category.
    series
        Column naming the series; without it the frame is one series, named
        after *value*.
    component
        Column naming the component. Rows where it is empty give the
        category's own value; rows where it is filled give its parts.
    component_as : {"value", "fraction"}
        Whether component rows hold absolute values or fractions of the
        category value. ``"fraction"`` needs the category's own (empty
        component) row.
    """
    if component_as not in ("value", "fraction"):
        raise ValueError(f"component_as must be 'value' or 'fraction', got {component_as!r}.")
    needed = [c for c in (value, category, series, component) if c is not None]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        raise KeyError(f"Columns not in the frame: {missing}. Columns present: {list(df.columns)}.")

    plain: dict[str, dict[str, float]] = {}
    comps: dict[str, dict[str, dict[str, float]]] = {}
    order: list[str] = []
    seen: set[tuple[str, str, str | None]] = set()
    for idx, row in df.iterrows():
        s = str(row[series]) if series is not None else str(value)
        c = str(row[category])
        comp_raw = row[component] if component is not None else None
        comp = (
            None
            if comp_raw is None or (isinstance(comp_raw, float) and math.isnan(comp_raw)) or comp_raw == ""
            else str(comp_raw)
        )
        key = (s, c, comp)
        if key in seen:
            raise ValueError(f"Duplicate row {idx!r}: series={s!r}, category={c!r}, component={comp!r}.")
        seen.add(key)
        if c not in order:
            order.append(c)
        if comp is None:
            plain.setdefault(s, {})[c] = float(row[value])
        else:
            comps.setdefault(s, {}).setdefault(c, {})[comp] = float(row[value])

    nested: dict[str, dict[str, CategoryValue]] = {}
    for s in list(dict.fromkeys([*plain, *comps])):
        nested[s] = {}
        for c in order:
            p = comps.get(s, {}).get(c)
            v = plain.get(s, {}).get(c)
            if p is None:
                if v is not None:
                    nested[s][c] = v
            elif component_as == "fraction":
                if v is None:
                    raise ValueError(f"({s!r}, {c!r}): fractions given but no row with the category value.")
                nested[s][c] = Split(v, p, as_fraction=True)
            else:
                nested[s][c] = Split(sum(p.values()) if v is None else v, p, as_fraction=False)
    return bar_data(nested, total=total)


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------
def _number(x: float, spec: str, decimal: str, *, sign: bool = False) -> str:
    if not math.isfinite(x):
        return "—"
    text = format(abs(x), spec)
    if decimal != ".":
        text = text.replace(".", decimal)
    if x < 0 and any(ch in "123456789" for ch in text):
        text = _MINUS + text
    elif sign and x > 0:
        text = "+" + text
    return text


def _percent(x: float, spec: str, decimal: str, *, sign: bool = False) -> str:
    text = _number(x, spec, decimal, sign=sign)
    return text if text == "—" else f"{text}{_NBSP}%"


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------
@dataclass
class BarResult:
    """What :func:`plot_bars` drew — for a hook that wants to retouch it."""

    data: BarData
    positions: dict[str, float]
    colors: dict[str, str]
    patches: dict[tuple[str, str, str | None], Any] = field(default_factory=dict)
    labels: dict[tuple[str, str], Any] = field(default_factory=dict)
    part_labels: dict[tuple[str, str, str], Any] = field(default_factory=dict)
    legend: Any = None


def _tint(color: str, amount: float) -> tuple[float, float, float]:
    """Mix *color* with white (``amount > 0``) or with black (``amount < 0``)."""
    r, g, b = to_rgb(color)
    if amount < 0:
        k = 1.0 + amount
        return (r * k, g * k, b * k)
    return (r + (1 - r) * amount, g + (1 - g) * amount, b + (1 - b) * amount)


def _tint_levels(n: int) -> list[float]:
    """Darkest component first, lightest last — and none equal to the series colour.

    The plain series colour is kept for undivided bars: a component sharing it
    would make an undivided bar read as "all of that component".
    """
    if n <= 1:
        return [_MIN_TINT]
    return [_MIN_TINT + (_MAX_TINT - _MIN_TINT) * k / (n - 1) for k in range(n)]


def _luminance(rgb: Sequence[float]) -> float:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(float(c)) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _sorted_categories(data: BarData, sort: Any, reference: str) -> list[str]:
    cats = list(data.categories)
    if sort is None:
        return cats
    if isinstance(sort, str):
        if sort not in _SORT_MODES:
            raise ValueError(f"sort must be one of {_SORT_MODES}, a sequence of categories or None; got {sort!r}.")
        if sort == "name":
            return sorted(cats)

        def key(c: str) -> float:
            v = data.value(reference, c)
            return math.inf if math.isnan(v) else (-v if sort == "descending" else v)

        return sorted(cats, key=key)
    wanted = [str(c) for c in sort if str(c) != data.total]
    unknown = [c for c in wanted if c not in cats]
    if unknown:
        raise ValueError(f"sort names unknown categories {unknown}; known: {cats}.")
    return wanted + [c for c in cats if c not in wanted]


def _renderer(fig: Any) -> Any:
    getter = getattr(fig.canvas, "get_renderer", None)
    if getter is not None:
        try:
            return getter()
        except Exception:
            pass
    return fig._get_renderer()  # pragma: no cover - old backends


def plot_bars(
    ax: Any,
    data: Mapping[str, Mapping[str, CategoryValue]] | BarData,
    *,
    total: str = "Total",
    show_total: bool = True,
    sort: str | Sequence[str] | None = None,
    reference: str | None = None,
    orientation: str = "v",
    width: float = 0.8,
    gap: float = 0.0,
    labels: str | None = "percent",
    total_label: str | None = "value",
    percent_fmt: str = ".1f",
    value_fmt: str = ".3g",
    decimal: str = ".",
    part_labels: bool = True,
    hatches: bool = False,
    palette: str | Sequence[str] = DEFAULT_BAR_PALETTE,
    colors: Mapping[str, str] | None = None,
    edgecolor: str = "0.15",
    linewidth: float = 0.6,
    legend: bool | str = "auto",
    legend_kwargs: Mapping[str, Any] | None = None,
    label_kwargs: Mapping[str, Any] | None = None,
    value_label: str | None = None,
) -> BarResult:
    """Draw a breakdown bar chart: series side by side, parts stacked, % of Total.

    Parameters
    ----------
    data
        ``{series: {category: value | {part: value} | Split}}`` or a
        :class:`BarData` (see :func:`bar_data_from_frame` for DataFrames).
        Every series must hold the *total* category.
    show_total
        Draw the Total bar. Hidden, it still is the denominator of the %.
    sort : {"descending", "ascending", "name"}, sequence or None
        Category order, read on the *reference* series; ``None`` keeps the
        input order. A sequence fixes the order (categories it omits follow in
        input order). The Total is always last.
    reference
        Series the sort reads; defaults to the first.
    orientation : {"v", "h"}
        Vertical bars, or horizontal ones (categories top to bottom) — the
        one for long category names.
    width, gap
        Width of a category's group of bars (in category slots), and the gap
        between the bars of one group, as a fraction of a bar.
    labels : {"percent", "value", "both"} or None
        What to write at the end of each category bar.
    total_label : {"value", "percent"} or None
        What to write on the Total bar.
    percent_fmt, value_fmt, decimal
        Format specs of the percentages and values; ``decimal=","`` for a
        French figure.
    part_labels
        Write each component's share of its bar inside its segment, when the
        segment is big enough to hold it.
    hatches
        Hatch components as well as tinting them (black-and-white print).
    palette, colors
        Series colours: a palette name or sequence, or an explicit
        ``{series: colour}`` overriding it.
    legend : "auto", bool or a legend ``loc``
        ``"auto"`` draws one when there are several series or components.
    value_label
        Label of the value axis.

    Returns
    -------
    BarResult
    """
    if orientation not in ("v", "h"):
        raise ValueError(f"orientation must be 'v' or 'h', got {orientation!r}.")
    if labels is not None and labels not in _LABEL_MODES:
        raise ValueError(f"labels must be one of {_LABEL_MODES} or None, got {labels!r}.")
    if total_label is not None and total_label not in ("value", "percent"):
        raise ValueError(f"total_label must be 'value', 'percent' or None, got {total_label!r}.")

    bd = bar_data(data, total=total)
    ref = bd.series[0] if reference is None else str(reference)
    if ref not in bd.series:
        raise KeyError(f"Reference series {ref!r} not in {list(bd.series)}.")
    cats = _sorted_categories(bd, sort, ref)
    bd = bd.with_categories(cats)

    shown = list(cats) + ([bd.total] if show_total else [])
    positions = {c: float(i) for i, c in enumerate(cats)}
    if show_total:
        positions[bd.total] = len(cats) - 1 + 1 + _TOTAL_GAP

    palette_list = palette_colors(palette, len(bd.series))
    series_colors = {s: (colors or {}).get(s, palette_list[i]) for i, s in enumerate(bd.series)}
    tints = dict(zip(bd.components, _tint_levels(len(bd.components))))
    hatch_of = {c: (_HATCHES[i % len(_HATCHES)] if hatches else "") for i, c in enumerate(bd.components)}

    ns = len(bd.series)
    bar_w = width / ns
    draw_w = bar_w * (1.0 - gap)
    vertical = orientation == "v"
    draw = ax.bar if vertical else ax.barh
    result = BarResult(data=bd, positions=positions, colors=series_colors)
    lw = linewidth

    label_style = {"fontsize": mpl.rcParams.get("xtick.labelsize", 9), "color": "0.1"}
    if isinstance(label_style["fontsize"], str):
        label_style["fontsize"] = 9
    label_style.update(label_kwargs or {})

    end_texts = []
    for k, s in enumerate(bd.series):
        offset = (k - (ns - 1) / 2.0) * bar_w
        for c in shown:
            v = bd.value(s, c)
            if math.isnan(v):
                continue
            pos = positions[c] + offset
            parts = bd.parts[s].get(c, {})
            base = series_colors[s]
            if parts:
                bottom = 0.0
                for comp in bd.components:
                    if comp not in parts:
                        continue
                    pv = parts[comp]
                    face = _tint(base, tints[comp])
                    kw = {"bottom" if vertical else "left": bottom}
                    cont = draw(
                        pos,
                        pv,
                        draw_w,
                        color=face,
                        edgecolor=edgecolor,
                        linewidth=lw,
                        hatch=hatch_of[comp] or None,
                        zorder=2,
                        **kw,
                    )
                    result.patches[(s, c, comp)] = cont
                    if part_labels and v != 0:
                        share = 100.0 * pv / v
                        txt = ax.text(
                            pos if vertical else bottom + pv / 2.0,
                            bottom + pv / 2.0 if vertical else pos,
                            _percent(share, ".0f", decimal),
                            ha="center",
                            va="center",
                            zorder=4,
                            fontsize=float(label_style["fontsize"]) * 0.85,
                            color="white" if _luminance(face) < 0.35 else "0.1",
                        )
                        txt._cfd_bar_segment = (pos, bottom, pv)
                        result.part_labels[(s, c, comp)] = txt
                    bottom += pv
            else:
                cont = draw(pos, v, draw_w, color=base, edgecolor=edgecolor, linewidth=lw, zorder=2)
                result.patches[(s, c, None)] = cont

            mode = total_label if c == bd.total else labels
            if mode is None:
                continue
            pct = bd.percent(s, c)
            if mode == "percent":
                text = _percent(pct, percent_fmt, decimal)
            elif mode == "value":
                text = _number(v, value_fmt, decimal)
            else:
                text = f"{_number(v, value_fmt, decimal)} ({_percent(pct, percent_fmt, decimal)})"
            if c != bd.total and mode == "percent" and math.isnan(pct):
                warnings.warn(f"Series {s!r}: Total is zero or missing, percentages undefined.", stacklevel=2)
            neg = v < 0
            if vertical:
                t = ax.annotate(
                    text,
                    (pos, v),
                    xytext=(0, -3 if neg else 3),
                    textcoords="offset points",
                    ha="center",
                    va="top" if neg else "bottom",
                    zorder=4,
                    annotation_clip=False,
                    **label_style,
                )
            else:
                t = ax.annotate(
                    text,
                    (v, pos),
                    xytext=(-3 if neg else 3, 0),
                    textcoords="offset points",
                    ha="right" if neg else "left",
                    va="center",
                    zorder=4,
                    annotation_clip=False,
                    **label_style,
                )
            result.labels[(s, c)] = t
            end_texts.append(t)

    _style_axes(ax, bd, shown, positions, vertical, show_total)
    if value_label:
        (ax.set_ylabel if vertical else ax.set_xlabel)(value_label)

    # Legend before headroom: the legend may ask for room of its own.
    want_legend = (ns > 1 or bool(bd.components)) if legend == "auto" else bool(legend)
    if want_legend:
        handles = []
        if ns > 1 or not bd.components:
            handles += [
                Patch(facecolor=series_colors[s], edgecolor=edgecolor, linewidth=lw, label=s) for s in bd.series
            ]
        if bd.components:
            grey = "0.35" if ns > 1 else series_colors[bd.series[0]]
            handles += [
                Patch(
                    facecolor=_tint(grey, tints[c]),
                    edgecolor=edgecolor,
                    linewidth=lw,
                    hatch=hatch_of[c] or None,
                    label=c,
                )
                for c in bd.components
            ]
        leg_kw: dict[str, Any] = {
            "handles": handles,
            "loc": legend if isinstance(legend, str) and legend != "auto" else "best",
        }
        leg_kw.update(legend_kwargs or {})
        result.legend = make_legend(ax, **leg_kw)

    _fit_labels(ax, end_texts, list(result.part_labels.values()), vertical, bar_w=draw_w)
    if vertical:
        _rotate_category_ticks(ax)
    return result


def _style_axes(
    ax: Any, bd: BarData, shown: list[str], positions: dict[str, float], vertical: bool, show_total: bool
) -> None:
    ticks = [positions[c] for c in shown]
    names = list(shown)
    cat_axis, val_axis = ("x", "y") if vertical else ("y", "x")
    if vertical:
        ax.set_xticks(ticks)
        ax.set_xticklabels(names)
        ax.set_xlim(-0.6, ticks[-1] + 0.6 if ticks else 0.6)
    else:
        ax.set_yticks(ticks)
        ax.set_yticklabels(names)
        ax.set_ylim(ticks[-1] + 0.6 if ticks else 0.6, -0.6)
    ax.tick_params(axis=cat_axis, which="both", length=0)
    ax.tick_params(axis=cat_axis, which="minor", bottom=False, top=False, left=False, right=False)
    getattr(ax, f"{cat_axis}axis").set_minor_locator(mpl.ticker.NullLocator())
    ax.set_axisbelow(True)
    ax.grid(False)
    ax.grid(True, axis=val_axis, which="major", color="0.85", linewidth=0.5, linestyle="-")

    if show_total and len(shown) > 1:
        sep = (positions[shown[-2]] + positions[bd.total]) / 2.0
        line = ax.axvline if vertical else ax.axhline
        line(sep, color="0.45", linewidth=0.6, linestyle=":", zorder=1)

    finite = [bd.value(s, c) for s in bd.series for c in shown if not math.isnan(bd.value(s, c))]
    lo = min(finite, default=0.0)
    hi = max(finite, default=1.0)
    lo, hi = min(lo, 0.0), max(hi, 0.0)
    if lo == hi:
        hi = lo + 1.0
    pad = 0.02 * (hi - lo)
    (ax.set_ylim if vertical else ax.set_xlim)(lo - (pad if lo < 0 else 0.0), hi + (pad if hi > 0 else 0.0))
    if lo < 0 < hi:
        (ax.axhline if vertical else ax.axvline)(0.0, color="0.15", linewidth=0.8, zorder=1)


def _fit_labels(ax: Any, ends: list[Any], parts: list[Any], vertical: bool, *, bar_w: float) -> None:
    """Make room for the end labels, rotate them if too wide, hide parts that do not fit."""
    fig = ax.figure
    renderer = _renderer(fig)
    get_lim = ax.get_ylim if vertical else ax.get_xlim
    set_lim = ax.set_ylim if vertical else ax.set_xlim

    def px_per_unit_cat() -> float:
        p0 = ax.transData.transform((0, 0))
        p1 = ax.transData.transform((1, 1))
        return abs(p1[0] - p0[0]) if vertical else abs(p1[1] - p0[1])

    # Rotate the end labels when two of them would touch, or one overhangs a
    # neighbouring bar by more than a little (it would sit on that bar's top).
    if vertical and ends:
        slot = bar_w * px_per_unit_cat()
        boxes = [t.get_window_extent(renderer).padded(1.5) for t in ends]
        touching = any(a.overlaps(b) for i, a in enumerate(boxes) for b in boxes[i + 1 :])
        if touching or any(b.width > 1.3 * slot for b in boxes):
            for t in ends:
                neg = t.xy[1] < 0
                t.set_rotation(90)
                t.set_va("top" if neg else "bottom")
                t.set_ha("center")

    # Headroom: extend the value axis until every end label is inside, with a
    # margin for the layout engine, which only ever shrinks the axes.
    for _ in range(4):
        lo, hi = get_lim()
        inv = ax.transData.inverted()
        need_hi, need_lo = hi, lo
        for t in ends:
            bb = t.get_window_extent(renderer)
            if vertical:
                (_, y0), (_, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
                need_hi, need_lo = max(need_hi, y1), min(need_lo, y0)
            else:
                (x0, _), (x1, _) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
                need_hi, need_lo = max(need_hi, x1), min(need_lo, x0)
        span = hi - lo
        new_hi = hi + (need_hi - hi) * 1.12 + (0.01 * span if need_hi > hi else 0.0)
        new_lo = lo - (lo - need_lo) * 1.12 - (0.01 * span if need_lo < lo else 0.0)
        if math.isclose(new_hi, hi) and math.isclose(new_lo, lo):
            break
        set_lim(new_lo, new_hi)

    # Component labels: keep only those that fit inside their segment. One
    # orientation for all of them — a mix of upright and rotated shares on one
    # figure reads as two kinds of number.
    seg_wid = bar_w * px_per_unit_cat()
    p0 = ax.transData.transform((0, 0))
    fits: list[tuple[Any, bool, bool]] = []
    for t in parts:
        length = t._cfd_bar_segment[2]
        p1 = ax.transData.transform((length, length))
        seg_len = abs(p1[1] - p0[1]) if vertical else abs(p1[0] - p0[0])
        bb = t.get_window_extent(renderer)
        along, across = (bb.height, bb.width) if vertical else (bb.width, bb.height)
        upright = along * 1.25 <= seg_len and across * 1.1 <= seg_wid
        # A narrow vertical bar may still hold the share written along it.
        rotated = vertical and across * 1.25 <= seg_len and along * 1.1 <= seg_wid
        fits.append((t, upright, rotated))
    rotate = vertical and any(not up and rot for _, up, rot in fits)
    for t, upright, rotated in fits:
        if rotate:
            t.set_rotation(90)
            t.set_visible(rotated)
        else:
            t.set_visible(upright)


def _rotate_category_ticks(ax: Any) -> None:
    """Tilt the category names only when two neighbours would touch."""
    renderer = _renderer(ax.figure)
    labels = [t for t in ax.get_xticklabels() if t.get_text()]
    boxes = [t.get_window_extent(renderer) for t in labels]
    overlap = any(a.x1 + 2 > b.x0 for a, b in zip(boxes, boxes[1:]))
    if overlap:
        for t in labels:
            t.set_rotation(30)
            t.set_ha("right")
            t.set_rotation_mode("anchor")


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------
def plot_bar_comparison(
    data: Mapping[str, Mapping[str, CategoryValue]] | BarData,
    *,
    reference: str | None = None,
    delta: str = "relative",
    total: str = "Total",
    show_total: bool = True,
    sort: str | Sequence[str] | None = None,
    orientation: str = "v",
    figsize: tuple[float, float] | None = None,
    ratio: tuple[float, float] = (3.0, 1.0),
    delta_labels: bool = True,
    delta_fmt: str | None = None,
    decimal: str = ".",
    delta_label: str | None = None,
    **bar_kwargs: Any,
) -> tuple[Any, tuple[Any, Any], BarResult]:
    """Bars of every series, plus a panel of their differences to a reference.

    The delta panel sits under the bars (beside them for ``orientation="h"``),
    shares the category axis, and shows for each non-reference series
    ``(s \u2212 ref) / ref`` in % (``delta="relative"``) or ``s \u2212 ref``
    (``"absolute"``), on an axis symmetric about zero.

    Returns
    -------
    fig, (ax_bars, ax_delta), BarResult
    """
    if delta not in ("relative", "absolute"):
        raise ValueError(f"delta must be 'relative' or 'absolute', got {delta!r}.")
    bd = bar_data(data, total=total)
    if len(bd.series) < 2:
        raise ValueError("A comparison needs at least two series; use plot_bars for one.")
    ref = bd.series[0] if reference is None else str(reference)
    if ref not in bd.series:
        raise KeyError(f"Reference series {ref!r} not in {list(bd.series)}.")

    vertical = orientation == "v"
    if vertical:
        fig, (ax_b, ax_d) = new_figure(2, 1, figsize=figsize, sharex=True, gridspec_kw={"height_ratios": list(ratio)})
    else:
        fig, (ax_b, ax_d) = new_figure(1, 2, figsize=figsize, sharey=True, gridspec_kw={"width_ratios": list(ratio)})

    res = plot_bars(
        ax_b,
        bd,
        total=total,
        show_total=show_total,
        sort=sort,
        reference=ref,
        orientation=orientation,
        decimal=decimal,
        **bar_kwargs,
    )
    bd = res.data
    shown = list(bd.categories) + ([bd.total] if show_total else [])
    others = [s for s in bd.series if s != ref]
    width = float(bar_kwargs.get("width", 0.8))
    ns = len(bd.series)
    bar_w = width / ns
    edge = bar_kwargs.get("edgecolor", "0.15")
    lw = bar_kwargs.get("linewidth", 0.6)
    fmt = delta_fmt or (".1f" if delta == "relative" else ".3g")

    texts = []
    values = []
    for s in others:
        k = bd.series.index(s)
        offset = (k - (ns - 1) / 2.0) * bar_w
        for c in shown:
            r, v = bd.value(ref, c), bd.value(s, c)
            if delta == "relative":
                d = math.nan if (r == 0 or math.isnan(r)) else 100.0 * (v - r) / abs(r)
            else:
                d = v - r
            if math.isnan(d):
                continue
            values.append(d)
            pos = res.positions[c] + offset
            if vertical:
                ax_d.bar(
                    pos,
                    d,
                    bar_w * (1.0 - float(bar_kwargs.get("gap", 0.0))),
                    color=res.colors[s],
                    edgecolor=edge,
                    linewidth=lw,
                    zorder=2,
                )
            else:
                ax_d.barh(
                    pos,
                    d,
                    bar_w * (1.0 - float(bar_kwargs.get("gap", 0.0))),
                    color=res.colors[s],
                    edgecolor=edge,
                    linewidth=lw,
                    zorder=2,
                )
            if delta_labels:
                text = (_percent if delta == "relative" else _number)(d, fmt, decimal, sign=True)
                neg = d < 0
                fs = (
                    float(mpl.rcParams.get("xtick.labelsize", 9))
                    if not isinstance(mpl.rcParams.get("xtick.labelsize"), str)
                    else 9.0
                )
                if vertical:
                    t = ax_d.annotate(
                        text,
                        (pos, d),
                        xytext=(0, -3 if neg else 3),
                        textcoords="offset points",
                        ha="center",
                        va="top" if neg else "bottom",
                        fontsize=fs * 0.9,
                        color="0.1",
                        annotation_clip=False,
                        zorder=4,
                    )
                else:
                    t = ax_d.annotate(
                        text,
                        (d, pos),
                        xytext=(-3 if neg else 3, 0),
                        textcoords="offset points",
                        ha="right" if neg else "left",
                        va="center",
                        fontsize=fs * 0.9,
                        color="0.1",
                        annotation_clip=False,
                        zorder=4,
                    )
                texts.append(t)

    m = max((abs(x) for x in values), default=1.0) or 1.0
    (ax_d.set_ylim if vertical else ax_d.set_xlim)(-1.08 * m, 1.08 * m)
    (ax_d.axhline if vertical else ax_d.axvline)(0.0, color="0.15", linewidth=0.8, zorder=3)
    cat_axis, val_axis = ("x", "y") if vertical else ("y", "x")
    ax_d.tick_params(axis=cat_axis, which="both", length=0)
    getattr(ax_d, f"{cat_axis}axis").set_minor_locator(mpl.ticker.NullLocator())
    ax_d.set_axisbelow(True)
    ax_d.grid(False)
    ax_d.grid(True, axis=val_axis, which="major", color="0.85", linewidth=0.5)
    if show_total and len(shown) > 1:
        sep = (res.positions[shown[-2]] + res.positions[bd.total]) / 2.0
        (ax_d.axvline if vertical else ax_d.axhline)(sep, color="0.45", linewidth=0.6, linestyle=":", zorder=1)
    if delta_label is None:
        delta_label = f"Δ vs {ref} (%)" if delta == "relative" else f"Δ vs {ref}"
    (ax_d.set_ylabel if vertical else ax_d.set_xlabel)(delta_label)
    if vertical:
        ax_b.tick_params(axis="x", labelbottom=False)
    else:
        ax_d.tick_params(axis="y", labelleft=False)
    _fit_labels(ax_d, texts, [], vertical, bar_w=bar_w)
    _symmetrise(ax_d, vertical)
    if vertical:
        _rotate_category_ticks(ax_d)
    return fig, (ax_b, ax_d), res


def _symmetrise(ax: Any, vertical: bool) -> None:
    lo, hi = (ax.get_ylim if vertical else ax.get_xlim)()
    m = max(abs(lo), abs(hi))
    (ax.set_ylim if vertical else ax.set_xlim)(-m, m)
