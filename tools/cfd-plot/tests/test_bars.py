"""Tests for cfd_plot.bars — breakdown bar charts."""

from __future__ import annotations

import math
import warnings

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import pytest

from cfd_plot import (
    BarData,
    Split,
    bar_data,
    bar_data_from_frame,
    new_figure,
    plot_bar_comparison,
    plot_bars,
    use_style,
)

DATA = {
    "A": {"Fuselage": 120.0, "Wing": Split(210.0, {"Pressure": 0.8, "Friction": 0.2}), "Tail": 45.0, "Total": 400.0},
    "B": {"Fuselage": 118.0, "Wing": 190.0, "Tail": 47.0, "Total": 380.0},
}


@pytest.fixture(autouse=True)
def _paper():
    use_style("paper")
    with warnings.catch_warnings():
        # A missing glyph is a UserWarning: make it fail the test.
        warnings.simplefilter("error", UserWarning)
        yield
    plt.close("all")


def _texts(result) -> dict:
    return {k: t.get_text() for k, t in result.labels.items()}


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
class TestData:
    def test_dict_normalised(self):
        bd = bar_data(DATA)
        assert bd.series == ("A", "B")
        assert bd.categories == ("Fuselage", "Wing", "Tail")
        assert bd.components == ("Pressure", "Friction")
        assert bd.parts["A"]["Wing"] == pytest.approx({"Pressure": 168.0, "Friction": 42.0})
        assert bd.percent("A", "Fuselage") == pytest.approx(30.0)

    def test_plain_dict_is_absolute_parts(self):
        bd = bar_data({"S": {"X": {"a": 1.0, "b": 3.0}, "Total": 8.0}})
        assert bd.value("S", "X") == 4.0
        assert bd.percent("S", "X") == 50.0

    def test_total_missing_refused(self):
        with pytest.raises(KeyError, match=r"'B'.*Total"):
            bar_data({"A": {"X": 1.0, "Total": 2.0}, "B": {"X": 1.0}})

    def test_custom_total_name(self):
        bd = bar_data({"A": {"X": 1.0, "Somme": 4.0}}, total="Somme")
        assert bd.categories == ("X",)
        assert bd.percent("A", "X") == 25.0

    def test_fractions_must_sum_to_one(self):
        with pytest.raises(ValueError, match=r"'A', 'X'.*sum to 0\.9"):
            bar_data({"A": {"X": Split(10.0, {"a": 0.5, "b": 0.4}), "Total": 10.0}})

    def test_absolute_split_must_sum_to_value(self):
        with pytest.raises(ValueError, match="not to the value"):
            Split(10.0, {"a": 4.0, "b": 4.0}, as_fraction=False).absolute_parts()

    def test_frame_equals_dict(self):
        rows = [
            ("A", "Fuselage", None, 120.0),
            ("A", "Wing", None, 210.0),
            ("A", "Wing", "Pressure", 0.8),
            ("A", "Wing", "Friction", 0.2),
            ("A", "Tail", None, 45.0),
            ("A", "Total", None, 400.0),
            ("B", "Fuselage", None, 118.0),
            ("B", "Wing", None, 190.0),
            ("B", "Tail", None, 47.0),
            ("B", "Total", None, 380.0),
        ]
        df = pd.DataFrame(rows, columns=["conf", "cat", "comp", "val"])
        bd = bar_data_from_frame(
            df, value="val", category="cat", series="conf", component="comp", component_as="fraction"
        )
        ref = bar_data(DATA)
        assert bd.series == ref.series and bd.categories == ref.categories
        assert bd.values == ref.values
        assert bd.parts["A"]["Wing"] == pytest.approx(ref.parts["A"]["Wing"])

    def test_frame_absolute_components_without_value_row(self):
        df = pd.DataFrame({"cat": ["X", "X", "Total"], "comp": ["a", "b", None], "v": [1.0, 3.0, 8.0]})
        bd = bar_data_from_frame(df, value="v", category="cat", component="comp")
        assert bd.series == ("v",)
        assert bd.value("v", "X") == 4.0

    def test_frame_duplicate_refused(self):
        df = pd.DataFrame({"cat": ["X", "X", "Total"], "v": [1.0, 2.0, 3.0]})
        with pytest.raises(ValueError, match="Duplicate row 1"):
            bar_data_from_frame(df, value="v", category="cat")

    def test_frame_missing_column(self):
        with pytest.raises(KeyError, match="nope"):
            bar_data_from_frame(pd.DataFrame({"cat": ["Total"], "v": [1.0]}), value="v", category="nope")


# --------------------------------------------------------------------------
# Drawing
# --------------------------------------------------------------------------
class TestPlotBars:
    def _ticks(self, ax, vertical=True):
        labels = ax.get_xticklabels() if vertical else ax.get_yticklabels()
        return [t.get_text() for t in labels]

    @pytest.mark.parametrize(
        "sort, expected",
        [
            (None, ["Fuselage", "Wing", "Tail", "Total"]),
            ("descending", ["Wing", "Fuselage", "Tail", "Total"]),
            ("ascending", ["Tail", "Fuselage", "Wing", "Total"]),
            ("name", ["Fuselage", "Tail", "Wing", "Total"]),
            (["Tail", "Total"], ["Tail", "Fuselage", "Wing", "Total"]),
        ],
    )
    def test_sort_total_last(self, sort, expected):
        fig, ax = new_figure()
        plot_bars(ax, DATA, sort=sort)
        fig.canvas.draw()
        assert self._ticks(ax) == expected

    def test_sort_on_reference(self):
        data = {"A": {"X": 1.0, "Y": 2.0, "Total": 3.0}, "B": {"X": 5.0, "Y": 1.0, "Total": 6.0}}
        fig, ax = new_figure()
        plot_bars(ax, data, sort="descending", reference="B")
        fig.canvas.draw()
        assert self._ticks(ax) == ["X", "Y", "Total"]

    def test_sort_unknown_category(self):
        fig, ax = new_figure()
        with pytest.raises(ValueError, match="unknown categories"):
            plot_bars(ax, DATA, sort=["Nope"])

    def test_percent_labels(self):
        fig, ax = new_figure()
        res = plot_bars(ax, DATA)
        texts = _texts(res)
        assert texts[("A", "Fuselage")] == "30.0\u00a0%"
        assert texts[("A", "Total")] == "400"
        assert texts[("B", "Wing")] == "50.0\u00a0%"

    def test_decimal_comma_and_modes(self):
        fig, ax = new_figure()
        res = plot_bars(ax, DATA, labels="both", decimal=",", value_fmt=".1f", total_label="percent")
        texts = _texts(res)
        assert texts[("A", "Tail")] == "45,0 (11,2\u00a0%)"
        assert texts[("A", "Total")] == "100,0\u00a0%"

    def test_hidden_total_still_denominator(self):
        fig, ax = new_figure()
        res = plot_bars(ax, DATA, show_total=False)
        fig.canvas.draw()
        assert "Total" not in self._ticks(ax)
        assert ("A", "Total") not in res.labels
        assert _texts(res)[("A", "Fuselage")] == "30.0\u00a0%"

    def test_stacked_segments_sum_to_value(self):
        fig, ax = new_figure()
        res = plot_bars(ax, DATA)
        p = res.patches[("A", "Wing", "Pressure")][0]
        f = res.patches[("A", "Wing", "Friction")][0]
        assert p.get_height() == pytest.approx(168.0)
        assert f.get_y() == pytest.approx(168.0)
        assert p.get_y() + p.get_height() + f.get_height() == pytest.approx(210.0)

    def test_undivided_bar_keeps_series_colour(self):
        fig, ax = new_figure()
        res = plot_bars(ax, DATA)
        plain = res.patches[("A", "Fuselage", None)][0].get_facecolor()[:3]
        comps = [res.patches[("A", "Wing", c)][0].get_facecolor()[:3] for c in ("Pressure", "Friction")]
        assert all(c != pytest.approx(plain) for c in comps)

    @pytest.mark.parametrize("orientation", ["v", "h"])
    def test_labels_inside_axes(self, orientation):
        fig, ax = new_figure()
        res = plot_bars(ax, DATA, orientation=orientation, labels="both")
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        box = ax.get_window_extent(renderer)
        for t in res.labels.values():
            bb = t.get_window_extent(renderer)
            assert box.x0 - 0.5 <= bb.x0 and bb.x1 <= box.x1 + 0.5
            assert box.y0 - 0.5 <= bb.y0 and bb.y1 <= box.y1 + 0.5

    def test_horizontal_reads_top_down(self):
        fig, ax = new_figure()
        res = plot_bars(ax, DATA, orientation="h")
        fig.canvas.draw()
        assert self._ticks(ax, vertical=False) == ["Fuselage", "Wing", "Tail", "Total"]
        lo, hi = ax.get_ylim()
        assert lo > hi  # inverted: first category on top
        assert res.patches[("A", "Wing", "Friction")][0].get_x() == pytest.approx(168.0)

    def test_negative_values(self):
        data = {"A": {"Gain": -20.0, "Loss": 60.0, "Total": 40.0}}
        fig, ax = new_figure()
        res = plot_bars(ax, data)
        assert ax.get_ylim()[0] < -20.0
        assert _texts(res)[("A", "Gain")] == "\u221250.0\u00a0%"

    def test_zero_total_warns(self):
        fig, ax = new_figure()
        with pytest.warns(UserWarning, match="percentages undefined"):
            res = plot_bars(ax, {"A": {"X": 1.0, "Total": 0.0}})
        assert _texts(res)[("A", "X")] == "—"

    def test_legend_auto(self):
        fig, ax = new_figure()
        assert plot_bars(ax, {"A": {"X": 1.0, "Total": 1.0}}).legend is None
        fig, ax = new_figure()
        leg = plot_bars(ax, DATA).legend
        assert [t.get_text() for t in leg.get_texts()] == ["A", "B", "Pressure", "Friction"]

    def test_accepts_bardata(self):
        fig, ax = new_figure()
        bd = bar_data(DATA)
        assert isinstance(plot_bars(ax, bd).data, BarData)


# --------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------
class TestComparison:
    def test_relative_delta(self):
        fig, (ax_b, ax_d), res = plot_bar_comparison(DATA)
        texts = [t.get_text() for t in ax_d.texts]
        # B vs A: Fuselage -1.7 %, Wing -9.5 %, Tail +4.4 %, Total -5.0 %
        assert texts == ["\u22121.7\u00a0%", "\u22129.5\u00a0%", "+4.4\u00a0%", "\u22125.0\u00a0%"]
        lo, hi = ax_d.get_ylim()
        assert lo == pytest.approx(-hi)

    def test_absolute_delta(self):
        fig, (ax_b, ax_d), res = plot_bar_comparison(DATA, delta="absolute", show_total=False)
        heights = [p.get_height() for p in ax_d.patches]
        assert heights == pytest.approx([-2.0, -20.0, 2.0])

    def test_zero_reference_is_a_hole(self):
        data = {"A": {"X": 0.0, "Y": 2.0, "Total": 2.0}, "B": {"X": 1.0, "Y": 2.0, "Total": 3.0}}
        fig, (ax_b, ax_d), res = plot_bar_comparison(data, show_total=False)
        assert len(ax_d.patches) == 1
        assert all(math.isfinite(p.get_height()) for p in ax_d.patches)

    def test_needs_two_series(self):
        with pytest.raises(ValueError, match="two series"):
            plot_bar_comparison({"A": {"X": 1.0, "Total": 1.0}})

    def test_horizontal(self):
        fig, (ax_b, ax_d), res = plot_bar_comparison(DATA, orientation="h", reference="B")
        lo, hi = ax_d.get_xlim()
        assert lo == pytest.approx(-hi)
        assert ax_d.get_xlabel() == "Δ vs B (%)"
