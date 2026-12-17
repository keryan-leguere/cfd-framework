"""Tests for batch curve plotting helpers."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import pytest

from cfd_plot import batch as batch_module
from cfd_plot import (
    batch_compare_flight_points,
    batch_plot,
    build_compare_output_path,
    build_output_path,
    config_extra_keys,
    config_style_keys,
    discover_flight_point_values,
    format_axis_label,
    format_axis_title_label,
    format_flight_point_title_suffix,
    format_plot_title,
    ignored_config_keys,
    iter_fixed_sweep_combinations,
    iter_flight_points,
    varying_flight_keys,
)
from cfd_plot.batch import (
    _enumerate_jobs,
    _extract_plot_style_kwargs,
    _prepare_flight_point_dict,
    _prepare_sweep_dict,
)


def _make_row(
    mach: float,
    altitude: float,
    alpha: float,
    cn: float,
    scheme: str,
    *,
    beta: float = 0.0,
) -> dict:
    return {
        "Mach": mach,
        "Altitude_m": altitude,
        "alpha": alpha,
        "beta": beta,
        "DL": 0.0,
        "DM": 0.0,
        "DN": 0.0,
        "CN": cn,
        "scheme": scheme,
    }


@pytest.fixture()
def sample_configuration_dict() -> dict:
    rows_a = [
        _make_row(0.80, 8000, alpha, 0.1 + 0.01 * alpha, "KW")
        for alpha in [0.0, 2.0, 4.0]
    ]
    rows_b = [
        _make_row(0.80, 8000, alpha, 0.12 + 0.01 * alpha, "SA")
        for alpha in [0.0, 2.0, 4.0]
    ]
    rows_c = [
        _make_row(0.85, 10000, alpha, 0.11 + 0.01 * alpha, "KW")
        for alpha in [1.0, 3.0]
    ]
    return {
        "KW": {
            "name": "KW",
            "label": "KW",
            "dir": "",
            "CDG": [0, 0, 0],
            "df": pd.DataFrame(rows_a + rows_c),
        },
        "SA": {
            "name": "SA",
            "label": "SA",
            "dir": "",
            "CDG": [0, 0, 0],
            "df": pd.DataFrame(rows_b),
        },
    }


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


# Minimal axis / sweep / flight-point dictionaries for tests that only need a
# batch run to happen at all, and assert something other than its output.
_CN_AXIS = {
    "CN": {
        "col_name": "CN",
        "literal_name": "Normal force coefficient",
        "symbol": r"$C_N$",
        "unit": "-",
        "y_save_name": "CN",
    },
}
_ALPHA_SWEEP = {
    "alpha": {
        "col_name": "alpha",
        "literal_name": "Angle of attack",
        "symbol": r"$\alpha$",
        "unit": "deg",
        "x_save_name": "alpha",
        "polar_prefix": "ALPHA_POLAR",
    },
}
_EMPTY_FLIGHT_POINTS = {
    key: {"values": [], "label": key, "save_name": key.upper()}
    for key in ("Mach", "Altitude_m", "beta", "DL", "DM", "DN")
}



@pytest.fixture()
def compare_configuration_dict() -> dict:
    """Two flight points whose CN differ by a factor of five.

    Deliberately lopsided: panels left to autoscale independently would draw
    the same-looking curve at two scales, which is what a compare figure is
    there to rule out.
    """
    rows = [
        _make_row(mach, altitude, alpha, scale * 0.1 * alpha, "CFD")
        for mach, altitude, scale, alphas in (
            (0.80, 8000, 1.0, [0.0, 2.0, 4.0, 6.0]),
            (0.85, 10000, 5.0, [0.0, 2.0, 4.0, 6.0, 8.0]),
        )
        for alpha in alphas
    ]
    return {"CFD": {"name": "CFD", "label": "CFD", "df": pd.DataFrame(rows)}}


_COMPARE_POINTS = {
    "design": {"Mach": 0.80, "Altitude_m": 8000, "beta": 0.0, "DL": 0.0, "DM": 0.0, "DN": 0.0},
    "high": {"Mach": 0.85, "Altitude_m": 10000, "beta": 0.0, "DL": 0.0, "DM": 0.0, "DN": 0.0},
}


def _compare(config, tmp_path, **kwargs):
    """Run a two-panel compare figure over the lopsided fixture."""
    return batch_compare_flight_points(
        configuration_dict=config,
        y_axis_dict=_CN_AXIS,
        compare_flight_points=_COMPARE_POINTS,
        sweep_dict=_ALPHA_SWEEP,
        flight_point_dict=_EMPTY_FLIGHT_POINTS,
        output_base=tmp_path,
        formats=("svg",),
        report=False,
        **kwargs,
    )


class TestDiscoverFlightPointValues:
    def test_returns_sorted_unique_values(self, sample_configuration_dict):
        keys = ["Mach", "Altitude_m", "beta", "DL", "DM", "DN"]
        discovered = discover_flight_point_values(sample_configuration_dict, keys)

        assert discovered["Mach"] == [0.80, 0.85]
        assert discovered["Altitude_m"] == [8000, 10000]
        assert discovered["beta"] == [0.0]
        assert discovered["DL"] == [0.0]


class TestVaryingFlightKeys:
    def test_skips_single_value_columns(self, sample_configuration_dict):
        keys = ["Mach", "Altitude_m", "beta", "DL", "DM", "DN"]
        varying = varying_flight_keys(sample_configuration_dict, keys)

        assert varying == ["Mach", "Altitude_m"]


class TestBuildOutputPath:
    def test_uses_polar_prefix_and_save_names(self):
        flight_point = {
            "Mach": 0.80,
            "Altitude_m": 10000,
            "DL": 0.0,
            "DM": 0.0,
            "DN": 0.0,
        }
        specs = {
            "Mach": {"save_name": "M"},
            "Altitude_m": {"save_name": "Z"},
        }
        path = build_output_path(
            "/tmp/out",
            flight_point,
            ["Mach", "Altitude_m"],
            {"beta": 2.0},
            ["beta"],
            "ALPHA_POLAR",
            "alpha",
            "CN",
            specs,
            {"beta": {"save_name": "BETA"}},
        )

        assert path == Path("/tmp/out/ALPHA_POLAR/M_0.8/Z_10000/BETA_2/CN_vs_alpha")

    def test_falls_back_to_uppercase_key_without_save_name(self):
        flight_point = {"Mach": 0.80, "Altitude_m": 10000}
        path = build_output_path(
            "/tmp/out",
            flight_point,
            ["Mach", "Altitude_m"],
            {},
            [],
            "ALPHA_POLAR",
            "alpha",
            "CN",
        )

        assert path == Path("/tmp/out/ALPHA_POLAR/MACH_0.8/ALTITUDE_M_10000/CN_vs_alpha")


class TestIterFixedSweepCombinations:
    def test_yields_other_sweep_values(self, sample_configuration_dict):
        combos = list(
            iter_fixed_sweep_combinations(
                sample_configuration_dict,
                ["alpha", "beta"],
                "alpha",
            )
        )
        assert combos == [{"beta": 0.0}]

    def test_yields_cross_sweep_combinations(self):
        rows = [
            _make_row(0.80, 8000, alpha, 0.1 + 0.01 * alpha, "KW", beta=beta)
            for alpha in [0.0, 2.0, 4.0]
            for beta in [0.0, 2.0]
        ]
        config = {
            "KW": {
                "name": "KW",
                "label": "KW",
                "dir": "",
                "CDG": [0, 0, 0],
                "df": pd.DataFrame(rows),
            }
        }
        combos = list(iter_fixed_sweep_combinations(config, ["alpha", "beta"], "alpha"))
        assert len(combos) == 2
        assert {"beta": 0.0} in combos
        assert {"beta": 2.0} in combos


class TestFormatAxisLabel:
    def test_builds_label_from_literal_symbol_unit(self):
        spec = {
            "literal_name": "Normal force coefficient",
            "symbol": r"$C_N$",
            "unit": "-",
        }
        assert format_axis_label(spec, "CN") == "Normal force coefficient, $C_N$ (-)"

    def test_skips_empty_literal_name(self):
        spec = {
            "literal_name": "",
            "symbol": r"$C_N$",
            "unit": "-",
        }
        assert format_axis_label(spec, "CN") == "$C_N$ (-)"

    def test_falls_back_to_default_name(self):
        assert format_axis_label({}, "CN") == "CN"

    def test_supports_legacy_xlabel(self):
        assert format_axis_label({"xlabel": r"$\alpha$ (deg)"}, "alpha") == r"$\alpha$ (deg)"


class TestFormatAxisTitleLabel:
    def test_uses_symbol_only_without_unit(self):
        spec = {
            "literal_name": "Normal force coefficient",
            "symbol": r"$C_N$",
            "unit": "-",
        }
        assert format_axis_title_label(spec, "CN") == "$C_N$"


class TestFormatFlightPointTitleSuffix:
    def test_groups_equal_deflections_with_labels(self):
        flight_point = {
            "Mach": 0.80,
            "Altitude_m": 8000,
            "beta": 0.0,
            "DL": 0.0,
            "DM": 0.0,
            "DN": 0.0,
        }
        keys = ["Mach", "Altitude_m", "beta", "DL", "DM", "DN"]
        specs = {
            "Mach": {"label": "M"},
            "Altitude_m": {"label": "H", "unit": "m"},
            "beta": {"label": r"$\beta$", "unit": "°"},
            "DL": {"label": r"$\delta_L$", "unit": "°"},
            "DM": {"label": r"$\delta_M$", "unit": "°"},
            "DN": {"label": r"$\delta_N$", "unit": "°"},
        }
        suffix = format_flight_point_title_suffix(flight_point, keys, specs)

        assert (
            suffix
            == r"M=0.8, H=8000 m, $\beta$=0°, $\delta_L$=$\delta_M$=$\delta_N$=0°"
        )


class TestFormatPlotTitle:
    def test_uses_symbol_only_and_flight_point_labels(self):
        y_spec = {
            "literal_name": "",
            "symbol": r"$C_N$",
            "unit": "-",
        }
        x_spec = {
            "literal_name": "Angle of attack",
            "symbol": r"$\alpha$",
            "unit": "deg",
        }
        flight_point = {
            "Mach": 0.80,
            "Altitude_m": 8000,
            "beta": 0.0,
            "DL": 0.0,
            "DM": 0.0,
            "DN": 0.0,
        }
        specs = {
            "Mach": {"label": "M"},
            "Altitude_m": {"label": "H", "unit": "m"},
            "beta": {"label": r"$\beta$", "unit": "deg"},
            "DL": {"label": r"$\delta_L$", "unit": "deg"},
            "DM": {"label": r"$\delta_M$", "unit": "deg"},
            "DN": {"label": r"$\delta_N$", "unit": "deg"},
        }
        title = format_plot_title(
            y_spec,
            "CN",
            x_spec,
            "alpha",
            flight_point,
            ["Mach", "Altitude_m", "beta", "DL", "DM", "DN"],
            specs,
        )

        assert (
            title
            == r"$C_N$ vs. $\alpha$ "
            r"(M=0.8, H=8000 m, $\beta$=0 deg, $\delta_L$=$\delta_M$=$\delta_N$=0 deg)"
        )


class TestIterFlightPoints:
    def test_yields_unique_combinations(self, sample_configuration_dict):
        keys = ["Mach", "Altitude_m", "beta", "DL", "DM", "DN"]
        points = list(iter_flight_points(sample_configuration_dict, keys))

        assert len(points) == 2
        assert any(p["Mach"] == 0.80 and p["Altitude_m"] == 8000 for p in points)
        assert any(p["Mach"] == 0.85 and p["Altitude_m"] == 10000 for p in points)


class TestBatchPlot:
    def test_single_sweep_polar(self, sample_configuration_dict, tmp_path):
        y_axis_dict = {
            "CN": {
                "col_name": "CN",
                "literal_name": "Normal force coefficient",
                "symbol": r"$C_N$",
                "unit": "-",
                "y_save_name": "CN",
            },
        }
        sweep_dict = {
            "alpha": {
                "col_name": "alpha",
                "literal_name": "Angle of attack",
                "symbol": r"$\alpha$",
                "unit": "deg",
                "x_save_name": "alpha",
                "polar_prefix": "ALPHA_POLAR",
            },
        }
        flight_point_dict = {
            "Mach": {"values": [], "label": "M", "save_name": "M"},
            "Altitude_m": {"values": [], "label": "H", "save_name": "H"},
            "beta": {"values": [], "label": "beta", "save_name": "BETA"},
            "DL": {"values": [], "label": "DL", "save_name": "DL"},
            "DM": {"values": [], "label": "DM", "save_name": "DM"},
            "DN": {"values": [], "label": "DN", "save_name": "DN"},
        }

        written = batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=y_axis_dict,
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
        )

        assert len(written) == 2
        assert all("ALPHA_POLAR" in str(path) for path in written)
        assert any("M_0.8" in str(path) for path in written)
        assert any("M_0.85" in str(path) for path in written)

    def test_flight_point_dict_can_include_sweep_keys(self, sample_configuration_dict, tmp_path):
        """Sweep keys listed in flight_point_dict are ignored as flight axes."""
        y_axis_dict = {"CN": {"col_name": "CN", "y_save_name": "CN"}}
        sweep_dict = {
            "alpha": {
                "col_name": "alpha",
                "x_save_name": "alpha",
                "polar_prefix": "ALPHA_POLAR",
            }
        }
        # Full reusable template including the sweep variable itself.
        flight_point_dict = {
            "Mach": {"values": [], "label": "M", "save_name": "M"},
            "Altitude_m": {"values": [], "label": "H", "save_name": "H"},
            "alpha": {"values": [], "label": r"$\alpha$", "save_name": "ALPHA"},
            "beta": {"values": [], "label": r"$\beta$", "save_name": "BETA"},
            "DL": {"values": [], "label": "DL", "save_name": "DL"},
            "DM": {"values": [], "label": "DM", "save_name": "DM"},
            "DN": {"values": [], "label": "DN", "save_name": "DN"},
        }

        written = batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=y_axis_dict,
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
        )

        assert len(written) == 2
        # alpha is the polar x-axis, not a flight-point directory segment
        assert not any("ALPHA_" in path.name for path in written)
        assert all("ALPHA_POLAR" in str(path) for path in written)

    def test_cross_sweep_generates_both_polars(self, tmp_path):
        rows = [
            _make_row(0.80, 8000, alpha, 0.1 + 0.01 * alpha, "KW", beta=beta)
            for alpha in [0.0, 2.0, 4.0]
            for beta in [0.0, 2.0]
        ]
        config = {
            "KW": {
                "name": "KW",
                "label": "KW",
                "dir": "",
                "CDG": [0, 0, 0],
                "df": pd.DataFrame(rows),
            }
        }
        sweep_dict = {
            "alpha": {
                "col_name": "alpha",
                "symbol": r"$\alpha$",
                "unit": "deg",
                "x_save_name": "alpha",
                "polar_prefix": "ALPHA_POLAR",
                "save_name": "ALPHA",
            },
            "beta": {
                "col_name": "beta",
                "symbol": r"$\beta$",
                "unit": "deg",
                "x_save_name": "beta",
                "polar_prefix": "BETA_POLAR",
                "save_name": "BETA",
            },
        }
        flight_point_dict = {
            "Mach": {"values": [], "label": "M", "save_name": "M"},
            "Altitude_m": {"values": [], "label": "H", "save_name": "H"},
            "DL": {"values": [], "label": "DL", "save_name": "DL"},
            "DM": {"values": [], "label": "DM", "save_name": "DM"},
            "DN": {"values": [], "label": "DN", "save_name": "DN"},
        }

        written = batch_plot(
            configuration_dict=config,
            y_axis_dict={"CN": {"col_name": "CN", "y_save_name": "CN"}},
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
        )

        # 1 flight point × 2 beta slices × 1 y (ALPHA) + 1 flight × 3 alpha slices × 1 y (BETA)
        assert len(written) == 5
        assert sum("ALPHA_POLAR" in str(path) for path in written) == 2
        assert sum("BETA_POLAR" in str(path) for path in written) == 3
        assert any("BETA_2" in str(path) for path in written)
        assert any("ALPHA_2" in str(path) for path in written)

    def test_include_curve_filters_sources(self, sample_configuration_dict, tmp_path):
        y_axis_dict = {"CN": {"col_name": "CN", "y_save_name": "CN"}}
        sweep_dict = {"alpha": {"col_name": "alpha", "x_save_name": "alpha", "polar_prefix": "ALPHA_POLAR"}}
        flight_point_dict = {
            "Mach": {"values": [], "label": "M", "save_name": "M"},
            "Altitude_m": {"values": [], "label": "H", "save_name": "H"},
            "beta": {"values": [], "label": "beta", "save_name": "BETA"},
            "DL": {"values": [], "label": "DL", "save_name": "DL"},
            "DM": {"values": [], "label": "DM", "save_name": "DM"},
            "DN": {"values": [], "label": "DN", "save_name": "DN"},
        }

        written = batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=y_axis_dict,
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
            include_curve=lambda source, *_args: source == "KW",
        )

        assert len(written) == 2

    def test_on_before_save_receives_context(self, sample_configuration_dict, tmp_path):
        y_axis_dict = {"CN": {"col_name": "CN", "y_save_name": "CN"}}
        sweep_dict = {
            "alpha": {
                "col_name": "alpha",
                "x_save_name": "alpha",
                "polar_prefix": "ALPHA_POLAR",
            }
        }
        flight_point_dict = {
            "Mach": {"values": [], "label": "M", "save_name": "M"},
            "Altitude_m": {"values": [], "label": "H", "save_name": "H"},
            "beta": {"values": [], "label": "beta", "save_name": "BETA"},
            "DL": {"values": [], "label": "DL", "save_name": "DL"},
            "DM": {"values": [], "label": "DM", "save_name": "DM"},
            "DN": {"values": [], "label": "DN", "save_name": "DN"},
        }
        seen: list[str] = []

        def on_before_save(fig, ax, context):
            seen.append(context.y_key)
            ax.axhline(0.0, color="0.5", lw=0.5)

        written = batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=y_axis_dict,
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
            on_before_save=on_before_save,
        )

        assert len(written) == 2
        assert seen == ["CN", "CN"]

    def test_dry_run_returns_paths_without_writing(
        self, sample_configuration_dict, tmp_path, capsys
    ):
        y_axis_dict = {"CN": {"col_name": "CN", "y_save_name": "CN"}}
        sweep_dict = {
            "alpha": {
                "col_name": "alpha",
                "x_save_name": "alpha",
                "polar_prefix": "ALPHA_POLAR",
            }
        }
        flight_point_dict = {
            "Mach": {"values": [], "label": "M", "save_name": "M"},
            "Altitude_m": {"values": [], "label": "H", "save_name": "H"},
            "beta": {"values": [], "label": "beta", "save_name": "BETA"},
            "DL": {"values": [], "label": "DL", "save_name": "DL"},
            "DM": {"values": [], "label": "DM", "save_name": "DM"},
            "DN": {"values": [], "label": "DN", "save_name": "DN"},
        }

        planned = batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=y_axis_dict,
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=tmp_path,
            formats=("svg",),
            dry_run=True,
            verbose=True,
            report=True,
        )

        assert len(planned) == 2
        assert all(path.suffix == ".svg" for path in planned)
        assert not any(path.exists() for path in planned)
        assert list(tmp_path.iterdir()) == []
        captured = capsys.readouterr()
        assert "Batch plan" in captured.out or "=== Batch plan ===" in captured.out
        assert "Figures" in captured.out
        assert "Dry run complete" in captured.out
        assert "Flight" in captured.out
        assert "alpha" in captured.out

    def test_n_jobs_matches_sequential(self, sample_configuration_dict, tmp_path):
        y_axis_dict = {"CN": {"col_name": "CN", "y_save_name": "CN"}}
        sweep_dict = {
            "alpha": {
                "col_name": "alpha",
                "x_save_name": "alpha",
                "polar_prefix": "ALPHA_POLAR",
            }
        }
        flight_point_dict = {
            "Mach": {"values": [], "label": "M", "save_name": "M"},
            "Altitude_m": {"values": [], "label": "H", "save_name": "H"},
            "beta": {"values": [], "label": "beta", "save_name": "BETA"},
            "DL": {"values": [], "label": "DL", "save_name": "DL"},
            "DM": {"values": [], "label": "DM", "save_name": "DM"},
            "DN": {"values": [], "label": "DN", "save_name": "DN"},
        }
        out_seq = tmp_path / "seq"
        out_par = tmp_path / "par"

        seq = batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=y_axis_dict,
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=out_seq,
            formats=("svg",),
            report=False,
            n_jobs=1,
        )
        par = batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=y_axis_dict,
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=out_par,
            formats=("svg",),
            report=False,
            n_jobs=2,
        )

        assert {p.relative_to(out_seq) for p in seq} == {p.relative_to(out_par) for p in par}
        assert all(p.exists() for p in seq)
        assert all(p.exists() for p in par)


class TestBatchCompareFlightPoints:
    def test_compare_builds_subplot_figures(self, sample_configuration_dict, tmp_path):
        y_axis_dict = {"CN": {"col_name": "CN", "y_save_name": "CN"}}
        sweep_dict = {
            "alpha": {
                "col_name": "alpha",
                "x_save_name": "alpha",
                "polar_prefix": "ALPHA_POLAR",
                "save_name": "ALPHA",
            }
        }
        flight_point_dict = {
            "Mach": {"values": [], "label": "M", "save_name": "M"},
            "Altitude_m": {"values": [], "label": "H", "save_name": "H"},
            "alpha": {"values": [], "label": r"$\alpha$", "save_name": "ALPHA"},
            "beta": {"values": [], "label": "beta", "save_name": "BETA"},
            "DL": {"values": [], "label": "DL", "save_name": "DL"},
            "DM": {"values": [], "label": "DM", "save_name": "DM"},
            "DN": {"values": [], "label": "DN", "save_name": "DN"},
        }
        compare_flight_points = {
            "design": {
                "Mach": 0.80,
                "Altitude_m": 8000,
                "beta": 0.0,
                "DL": 0.0,
                "DM": 0.0,
                "DN": 0.0,
            },
            "high": {
                "Mach": 0.85,
                "Altitude_m": 10000,
                "beta": 0.0,
                "DL": 0.0,
                "DM": 0.0,
                "DN": 0.0,
            },
        }

        written = batch_compare_flight_points(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=y_axis_dict,
            compare_flight_points=compare_flight_points,
            sweep_dict=sweep_dict,
            flight_point_dict=flight_point_dict,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
            max_cols=3,
        )

        assert len(written) == 1
        assert "design_high" in str(written[0])
        assert written[0].exists()

    def test_panels_share_their_limits_by_default(self, compare_configuration_dict, tmp_path):
        """The comparison is the point: two panels, one scale."""
        seen: list[tuple] = []

        def on_before_save(fig, ax, context):
            seen.append((ax.get_xlim(), ax.get_ylim()))

        _compare(compare_configuration_dict, tmp_path, on_before_save=on_before_save)

        assert len(seen) == 2
        assert seen[0] == seen[1]
        # And the shared range covers both panels: alpha to 8, CN to 5 * 0.8.
        (x_low, x_high), (y_low, y_high) = seen[0]
        assert x_high > 8.0 and x_low < 0.0
        assert y_high > 4.0 and y_low < 0.0

    def test_sync_axes_none_leaves_every_panel_to_autoscale(
        self, compare_configuration_dict, tmp_path
    ):
        seen: list[tuple] = []

        def on_before_save(fig, ax, context):
            seen.append(ax.get_ylim())

        _compare(compare_configuration_dict, tmp_path, sync_axes=None, on_before_save=on_before_save)

        assert seen[0] != seen[1]
        assert seen[0][1] < 1.0 < seen[1][1]

    def test_sync_axes_y_leaves_x_alone(self, compare_configuration_dict, tmp_path):
        seen: list[tuple] = []

        def on_before_save(fig, ax, context):
            seen.append((ax.get_xlim(), ax.get_ylim()))

        _compare(compare_configuration_dict, tmp_path, sync_axes="y", on_before_save=on_before_save)

        assert seen[0][1] == seen[1][1]
        assert seen[0][0] != seen[1][0]

    def test_the_sync_runs_before_the_hooks(self, compare_configuration_dict, tmp_path, monkeypatch):
        """Order is the contract: the hook is the caller's last word.

        A hook that pins its own limits must not be undone, and one that reads
        ``ax.get_ylim()`` must read the limits the figure ships with.
        """
        events: list[str] = []
        real_sync = batch_module.sync_axes_limits

        def recording_sync(axes, **kwargs):
            events.append(f"sync:{len(list(axes))}")
            return real_sync(axes, **kwargs)

        monkeypatch.setattr(batch_module, "sync_axes_limits", recording_sync)

        def on_before_save(fig, ax, context):
            events.append(f"hook:{context.panel_index}")

        _compare(compare_configuration_dict, tmp_path, on_before_save=on_before_save)

        assert events == ["sync:2", "hook:0", "hook:1"]

    def test_only_the_panels_carrying_data_are_synced(
        self, compare_configuration_dict, tmp_path, monkeypatch
    ):
        """A 3-panel figure on a 2-wide grid has a hidden fourth cell.

        Handing it to the sync would give limits to an axes that shows nothing,
        and let its emptiness into the shared range.
        """
        synced: list[int] = []
        real_sync = batch_module.sync_axes_limits

        def recording_sync(axes, **kwargs):
            synced.append(len(list(axes)))
            return real_sync(axes, **kwargs)

        monkeypatch.setattr(batch_module, "sync_axes_limits", recording_sync)

        three_points = {
            **_COMPARE_POINTS,
            "third": {"Mach": 0.80, "Altitude_m": 8000, "beta": 0.0, "DL": 0.0, "DM": 0.0, "DN": 0.0},
        }
        batch_compare_flight_points(
            configuration_dict=compare_configuration_dict,
            y_axis_dict=_CN_AXIS,
            compare_flight_points=three_points,
            sweep_dict=_ALPHA_SWEEP,
            flight_point_dict=_EMPTY_FLIGHT_POINTS,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
            max_cols=2,
        )

        assert synced == [3]

    def test_a_single_panel_is_not_synced(self, compare_configuration_dict, tmp_path, monkeypatch):
        synced: list[int] = []
        monkeypatch.setattr(
            batch_module, "sync_axes_limits", lambda axes, **kw: synced.append(len(list(axes)))
        )
        batch_compare_flight_points(
            configuration_dict=compare_configuration_dict,
            y_axis_dict=_CN_AXIS,
            compare_flight_points={"design": _COMPARE_POINTS["design"]},
            sweep_dict=_ALPHA_SWEEP,
            flight_point_dict=_EMPTY_FLIGHT_POINTS,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
        )
        assert synced == []

    def test_an_unknown_sync_axes_is_rejected(self, compare_configuration_dict, tmp_path):
        with pytest.raises(ValueError, match="sync_axes must be None or one of"):
            _compare(compare_configuration_dict, tmp_path, sync_axes="all")

    def test_the_plan_states_the_sync(self, compare_configuration_dict, tmp_path, capsys):
        _compare(compare_configuration_dict, tmp_path, dry_run=True, verbose=True)
        assert "Sync axes" in capsys.readouterr().out

    def test_build_compare_output_path(self):
        path = build_compare_output_path(
            "/tmp/out",
            {"beta": 2.0},
            ["beta"],
            "ALPHA_POLAR",
            "alpha",
            "CN",
            {"beta": {"save_name": "BETA"}},
        )
        assert path == Path("/tmp/out/ALPHA_POLAR/COMPARE/BETA_2/CN_vs_alpha")


class TestBackendIsNotHijacked:
    """The package must never switch the caller's Matplotlib backend.

    Regression: batch.py used to call ``matplotlib.use("Agg")`` at module
    scope, and cfd_plot/__init__.py re-exports batch — so a plain
    ``import cfd_plot`` silently forced Agg on the whole session. In Spyder,
    Jupyter or IPython that yields "FigureCanvasAgg is non-interactive" and no
    figure ever appears. The same call inside the render functions clobbered
    the backend again on every serial ``batch_plot``, which is the default
    (``n_jobs=1``).

    The "template" backend is used as the sentinel: it is a real built-in
    backend, it is not Agg, and it needs no display, so these tests are safe
    on a headless CI runner.
    """

    def test_importing_the_package_leaves_the_backend_alone(self):
        # A subprocess is required: cfd_plot is already imported here, so the
        # import-time side effect could not be observed in this process.
        code = (
            "import matplotlib; matplotlib.use('template');"
            "import cfd_plot;"
            "print(matplotlib.get_backend())"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        )
        assert out.stdout.strip().lower() == "template"

    def test_a_serial_batch_run_leaves_the_backend_alone(
        self, sample_configuration_dict, tmp_path
    ):
        previous = matplotlib.get_backend()
        matplotlib.use("template")
        try:
            written = batch_plot(
                configuration_dict=sample_configuration_dict,
                y_axis_dict=_CN_AXIS,
                sweep_dict=_ALPHA_SWEEP,
                flight_point_dict=_EMPTY_FLIGHT_POINTS,
                output_base=tmp_path,
                formats=("svg",),
                report=False,
            )
            assert written, "the run must actually have produced figures"
            assert matplotlib.get_backend().lower() == "template"
        finally:
            matplotlib.use(previous)

    def test_a_parallel_batch_run_leaves_the_parent_backend_alone(
        self, sample_configuration_dict, tmp_path
    ):
        """Workers still get Agg — from the pool initializer, not the parent."""
        previous = matplotlib.get_backend()
        matplotlib.use("template")
        try:
            written = batch_plot(
                configuration_dict=sample_configuration_dict,
                y_axis_dict=_CN_AXIS,
                sweep_dict=_ALPHA_SWEEP,
                flight_point_dict=_EMPTY_FLIGHT_POINTS,
                output_base=tmp_path,
                formats=("svg",),
                report=False,
                n_jobs=2,
            )
            assert written
            assert matplotlib.get_backend().lower() == "template"
        finally:
            matplotlib.use(previous)

    def test_the_worker_initializer_selects_a_headless_backend(self):
        """What the pool runs in each worker, checked in an isolated process."""
        code = (
            "import matplotlib; matplotlib.use('template');"
            "from cfd_plot.batch import _init_worker; _init_worker();"
            "print(matplotlib.get_backend())"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        )
        assert out.stdout.strip().lower() == "agg"


class TestConfigurationExtraKeys:
    """A configuration entry may carry the caller's own bookkeeping.

    Everything that was not a Matplotlib keyword used to be forwarded to
    ``ax.plot`` — ``{"masse": 1200}`` died with *Line2D has no property
    'masse'*. Only real style keywords are sent now.
    """

    def test_unknown_keys_are_not_forwarded_to_plot_line(self):
        kwargs = _extract_plot_style_kwargs(
            {
                "name": "KW",
                "label": "KW",
                "df": None,
                "color": "C0",
                "marker": "o",
                "masse": 1200.0,
                "maillage": "fin",
            }
        )
        assert kwargs == {"color": "C0", "marker": "o"}

    def test_matplotlib_aliases_still_pass(self):
        kwargs = _extract_plot_style_kwargs({"c": "red", "lw": 2, "ls": "--", "ms": 4})
        assert kwargs == {"c": "red", "lw": 2, "ls": "--", "ms": 4}

    def test_the_data_keywords_are_never_forwarded(self):
        """``data``/``xdata``/``ydata`` are Line2D setters but ours to supply."""
        kwargs = _extract_plot_style_kwargs(
            {"data": [1, 2], "xdata": [0], "ydata": [0], "color": "C0"}
        )
        assert kwargs == {"color": "C0"}

    def test_style_sub_dict_is_forced_through(self):
        """The escape hatch: never filtered, and it wins over the top level."""
        kwargs = _extract_plot_style_kwargs(
            {"color": "C0", "style": {"color": "C3", "path_effects": []}}
        )
        assert kwargs == {"color": "C3", "path_effects": []}

    def test_style_must_be_a_dict(self):
        with pytest.raises(TypeError, match="must be a dict"):
            _extract_plot_style_kwargs({"style": "dashed"})

    def test_key_classification_helpers(self):
        config = {"name": "KW", "df": None, "color": "C0", "lw": 2, "masse": 1200}
        assert config_style_keys(config) == ["color", "lw"]
        assert config_extra_keys(config) == ["masse"]

    def test_ignored_config_keys_lists_only_the_sources_concerned(self):
        found = ignored_config_keys(
            {
                "KW": {"color": "C0", "masse": 1200, "maillage": "fin"},
                "SA": {"color": "C1"},
            }
        )
        assert found == {"KW": ["maillage", "masse"]}

    def test_batch_plot_runs_with_extra_keys(self, sample_configuration_dict, tmp_path):
        """End to end: the run that used to raise now writes its figures."""
        for source, config in sample_configuration_dict.items():
            config["masse"] = 1200.0
            config["maillage"] = f"{source}_fin"
            config["color"] = "C0" if source == "KW" else "C1"

        colors: list[str] = []

        def on_before_save(fig, ax, context):
            colors.extend(line.get_color() for line in ax.lines)

        written = batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=_CN_AXIS,
            sweep_dict=_ALPHA_SWEEP,
            flight_point_dict=_EMPTY_FLIGHT_POINTS,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
            on_before_save=on_before_save,
        )

        assert len(written) == 2
        assert all(path.exists() for path in written)
        # The style keys next to them still reach the curves.
        assert set(colors) == {"C0", "C1"}

    def test_the_plan_names_the_keys_it_keeps_as_metadata(
        self, sample_configuration_dict, tmp_path, capsys
    ):
        """A misspelt style keyword is still discoverable in the plan."""
        sample_configuration_dict["KW"]["masse"] = 1200.0
        sample_configuration_dict["KW"]["colour"] = "C0"

        batch_plot(
            configuration_dict=sample_configuration_dict,
            y_axis_dict=_CN_AXIS,
            sweep_dict=_ALPHA_SWEEP,
            flight_point_dict=_EMPTY_FLIGHT_POINTS,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
            dry_run=True,
            verbose=True,
        )

        out = capsys.readouterr().out
        assert "colour" in out
        assert "masse" in out


# The fine fixture varies beta too, and some tests draw the alpha polar alone:
# their curves do mix two betas, which batch_plot rightly warns about. These
# tests only count paths.
@pytest.mark.filterwarnings("ignore:some curves hold several rows per abscissa")
class TestDeclaredValues:
    """``values`` say which levels to write — they are not decoration.

    The case that brought this up: a model called finely enough to draw a
    smooth polar holds a hundred alphas, and every one of them that is *not*
    the abscissa used to become a directory of its own on every other polar.
    """

    @staticmethod
    def _fine_config() -> dict:
        rows = [
            _make_row(mach, 8000, alpha, 0.1 + 0.01 * alpha, "KW", beta=beta)
            for mach in (0.80, 0.85)
            for alpha in (0.0, 1.0, 2.0, 3.0, 4.0)
            for beta in (0.0, 2.0)
        ]
        return {
            "KW": {"name": "KW", "label": "KW", "dir": "", "df": pd.DataFrame(rows)}
        }

    _TWO_SWEEPS = {
        "alpha": {"col_name": "alpha", "symbol": r"$\alpha$", "x_save_name": "alpha",
                  "polar_prefix": "ALPHA_POLAR", "save_name": "ALPHA"},
        "beta": {"col_name": "beta", "symbol": r"$\beta$", "x_save_name": "beta",
                 "polar_prefix": "BETA_POLAR", "save_name": "BETA"},
    }

    def _run(self, config, tmp_path, flight_points, sweeps=None):
        return batch_plot(
            configuration_dict=config,
            y_axis_dict=_CN_AXIS,
            sweep_dict=sweeps or self._TWO_SWEEPS,
            flight_point_dict=flight_points,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
            dry_run=True,
        )

    def test_a_flight_point_is_restricted_to_the_values_it_declares(self, tmp_path):
        written = self._run(
            self._fine_config(),
            tmp_path,
            {"Mach": {"values": [0.80], "label": "M", "save_name": "M"}},
            sweeps=_ALPHA_SWEEP,
        )
        assert {path.parent.name for path in written} == {"M_0.8"}

    def test_no_declared_values_still_walks_the_table(self, tmp_path):
        written = self._run(
            self._fine_config(),
            tmp_path,
            {"Mach": {"values": [], "label": "M", "save_name": "M"}},
            sweeps=_ALPHA_SWEEP,
        )
        assert {path.parent.name for path in written} == {"M_0.8", "M_0.85"}

    def test_a_sweep_is_pinned_at_the_values_its_flight_point_entry_declares(
        self, tmp_path
    ):
        """alpha in both dicts: two levels on the beta polar, not five."""
        written = self._run(
            self._fine_config(),
            tmp_path,
            {
                "Mach": {"values": [0.80], "label": "M", "save_name": "M"},
                "alpha": {"values": [0.0, 4.0], "label": "alpha", "save_name": "ALPHA"},
            },
        )
        beta_polar = [path for path in written if "BETA_POLAR" in path.parts]
        assert {path.parent.name for path in beta_polar} == {"ALPHA_0", "ALPHA_4"}

    def test_its_own_polar_still_holds_every_point(self, tmp_path):
        """The restriction is about directories, never about the abscissa."""
        config = self._fine_config()
        jobs = _enumerate_jobs(
            configuration_dict=config,
            y_axis_dict=_CN_AXIS,
            completed_sweeps=_prepare_sweep_dict(
                config,
                self._TWO_SWEEPS,
                {"alpha": {"values": [0.0, 4.0], "label": "a", "save_name": "ALPHA"}},
            ),
            completed_flight_points=_prepare_flight_point_dict(
                config, {"Mach": {"values": [0.80], "label": "M", "save_name": "M"}},
                list(self._TWO_SWEEPS),
            ),
            output_base=tmp_path,
            include_curve=None,
        )
        alpha_polar = [job for job in jobs if job.sweep_key == "alpha"]
        assert alpha_polar
        for job in alpha_polar:
            assert len(job.curves[0].x) == 5

    def test_a_sweep_entry_of_its_own_wins(self, tmp_path):
        sweeps = {
            **self._TWO_SWEEPS,
            "alpha": {**self._TWO_SWEEPS["alpha"], "values": [2.0]},
        }
        written = self._run(
            self._fine_config(),
            tmp_path,
            {
                "Mach": {"values": [0.80], "label": "M", "save_name": "M"},
                "alpha": {"values": [0.0, 4.0], "label": "alpha", "save_name": "ALPHA"},
            },
            sweeps=sweeps,
        )
        beta_polar = [path for path in written if "BETA_POLAR" in path.parts]
        assert {path.parent.name for path in beta_polar} == {"ALPHA_2"}

    def test_the_count_of_figures_follows_the_study_not_the_discretisation(
        self, tmp_path
    ):
        config = self._fine_config()
        loose = self._run(
            config, tmp_path, {"Mach": {"values": [], "label": "M", "save_name": "M"}}
        )
        tight = self._run(
            config,
            tmp_path,
            {
                "Mach": {"values": [], "label": "M", "save_name": "M"},
                "alpha": {"values": [0.0, 4.0], "label": "a", "save_name": "ALPHA"},
            },
        )
        # 2 Mach x (2 beta levels on the alpha polar + 5 alpha levels on the
        # beta polar) against 2 x (2 + 2) once alpha says where it is pinned.
        assert len(loose) == 14
        assert len(tight) == 8

    def test_a_value_no_row_holds_is_named_rather_than_silently_dropped(
        self, tmp_path
    ):
        with pytest.warns(RuntimeWarning, match=r"declares \[0\.9\]"):
            written = self._run(
                self._fine_config(),
                tmp_path,
                {"Mach": {"values": [0.80, 0.9], "label": "M", "save_name": "M"}},
                sweeps=_ALPHA_SWEEP,
            )
        assert {path.parent.name for path in written} == {"M_0.8"}

    def test_the_warning_names_what_the_table_does_hold(self, tmp_path):
        with pytest.warns(RuntimeWarning, match="0.8, 0.85"):
            self._run(
                self._fine_config(),
                tmp_path,
                {"Mach": {"values": [0.9], "label": "M", "save_name": "M"}},
                sweeps=_ALPHA_SWEEP,
            )

    def test_iter_flight_points_takes_the_specs_directly(
        self, sample_configuration_dict
    ):
        specs = {"Mach": {"values": [0.85]}}
        points = list(
            iter_flight_points(sample_configuration_dict, ["Mach", "Altitude_m"], specs)
        )
        assert points == [{"Mach": 0.85, "Altitude_m": 10000.0}]

    def test_the_abscissa_sweep_never_restricts_itself(self, sample_configuration_dict):
        """iter_fixed_sweep_combinations drops the x sweep before it looks at values."""
        specs = {"alpha": {"values": [0.0]}, "beta": {"values": [0.0]}}
        combos = list(
            iter_fixed_sweep_combinations(
                sample_configuration_dict, ["alpha", "beta"], "alpha", specs
            )
        )
        assert combos == [{"beta": 0.0}]


# Module-level so they pickle: a hook chain is only as parallel as its hooks.
def _hook_stamp(fig, ax, context):
    ax.text(0.02, 0.98, "stamp", transform=ax.transAxes, va="top")


def _hook_pin_limits(fig, ax, context):
    ax.set_xlim(-1.0, 11.0)


class TestSeveralHooks:
    """``on_before_save`` takes a list: one concern per function, run in order."""

    def _run(self, config, tmp_path, hooks, **kwargs):
        return batch_plot(
            configuration_dict=config,
            y_axis_dict=_CN_AXIS,
            sweep_dict=_ALPHA_SWEEP,
            flight_point_dict=_EMPTY_FLIGHT_POINTS,
            output_base=tmp_path,
            formats=("svg",),
            report=False,
            on_before_save=hooks,
            **kwargs,
        )

    def test_every_hook_runs_on_every_figure(self, sample_configuration_dict, tmp_path):
        calls: list[str] = []

        def first(fig, ax, context):
            calls.append("first")

        def second(fig, ax, context):
            calls.append("second")

        written = self._run(sample_configuration_dict, tmp_path, [first, second])
        assert calls == ["first", "second"] * len(written)

    def test_hooks_run_in_the_order_given(self, sample_configuration_dict, tmp_path):
        """The second hook sees the first one's limits, not the autoscaled ones."""
        seen: list[tuple[float, float]] = []

        def record(fig, ax, context):
            seen.append(tuple(float(v) for v in ax.get_xlim()))

        self._run(sample_configuration_dict, tmp_path, [_hook_pin_limits, record])
        assert set(seen) == {(-1.0, 11.0)}

    def test_a_single_callable_still_works(self, sample_configuration_dict, tmp_path):
        calls: list[int] = []
        self._run(sample_configuration_dict, tmp_path, lambda f, a, c: calls.append(1))
        assert calls

    def test_a_tuple_is_as_good_as_a_list(self, sample_configuration_dict, tmp_path):
        calls: list[str] = []
        self._run(
            sample_configuration_dict,
            tmp_path,
            (lambda f, a, c: calls.append("a"), lambda f, a, c: calls.append("b")),
        )
        assert calls[:2] == ["a", "b"]

    def test_an_empty_list_means_no_hook(self, sample_configuration_dict, tmp_path):
        assert self._run(sample_configuration_dict, tmp_path, [])

    def test_a_non_callable_in_the_list_is_named(self, sample_configuration_dict, tmp_path):
        with pytest.raises(TypeError, match=r"not callable.*'oops'"):
            self._run(sample_configuration_dict, tmp_path, [_hook_stamp, "oops"])

    def test_a_string_is_not_a_sequence_of_hooks(self, sample_configuration_dict, tmp_path):
        with pytest.raises(TypeError, match="callable, a sequence of callables"):
            self._run(sample_configuration_dict, tmp_path, "stamp")

    def test_a_chain_of_module_level_hooks_keeps_the_pool(
        self, sample_configuration_dict, tmp_path, recwarn
    ):
        written = self._run(
            sample_configuration_dict, tmp_path, [_hook_stamp, _hook_pin_limits], n_jobs=2
        )
        assert written
        assert not [w for w in recwarn if "not picklable" in str(w.message)]

    def test_one_lambda_in_the_chain_costs_the_pool_like_a_lone_one(
        self, sample_configuration_dict, tmp_path
    ):
        with pytest.warns(UserWarning, match="not picklable"):
            self._run(
                sample_configuration_dict,
                tmp_path,
                [_hook_stamp, lambda f, a, c: None],
                n_jobs=2,
            )

    def test_the_chain_is_exported_and_pickles(self):
        import pickle

        from cfd_plot import HookChain

        chain = HookChain((_hook_stamp, _hook_pin_limits))
        assert pickle.loads(pickle.dumps(chain)).hooks == chain.hooks

    def test_compare_takes_a_list_too(self, compare_configuration_dict, tmp_path):
        calls: list[str] = []

        def one(fig, ax, context):
            calls.append("one")

        def two(fig, ax, context):
            calls.append("two")

        _compare(compare_configuration_dict, tmp_path, on_before_save=[one, two])
        assert calls and calls[:2] == ["one", "two"]


# ---------------------------------------------------------------------------
# Studies without flight points
# ---------------------------------------------------------------------------


_NO_FP_SEEN: list = []


def _no_fp_hook(fig, ax, context):
    _NO_FP_SEEN.append((dict(context.flight_point), ax.get_title()))


class TestNoFlightPoint:
    """``flight_point_dict`` is optional: one figure per polar, no FP level."""

    @staticmethod
    def _config(**extra_columns) -> dict:
        alpha = [0.0, 2.0, 4.0, 6.0]
        rows = [
            {"alpha": a, "beta": b, "CN": 0.1 * a + 0.01 * b, "CA": 0.02 + 0.001 * a * a,
             **extra_columns}
            for a in alpha
            for b in (0.0, 2.0)
        ]
        df = pd.DataFrame(rows)
        return {
            "KW": {"df": df, "label": "KW", "color": "C0"},
            "SA": {"df": df.assign(CN=df["CN"] * 1.05), "label": "SA", "color": "C1"},
        }

    Y = {"CN": {"col_name": "CN", "symbol": r"$C_N$"}, "CA": {"col_name": "CA"}}
    ALPHA_ONLY = {"alpha": {"col_name": "alpha", "symbol": r"$\alpha$"}}

    @pytest.mark.parametrize("fp", ["absent", None, {}])
    def test_every_way_of_saying_none(self, tmp_path, fp):
        config = self._config()
        for entry in config.values():
            entry["df"] = entry["df"][entry["df"]["beta"] == 0.0]
        kwargs = {} if fp == "absent" else {"flight_point_dict": fp}
        planned = batch_plot(
            configuration_dict=config, y_axis_dict=self.Y, sweep_dict=self.ALPHA_ONLY,
            output_base=tmp_path, dry_run=True, report=False, **kwargs,
        )
        assert sorted(p.relative_to(tmp_path).as_posix() for p in planned) == [
            "ALPHA_POLAR/CA_vs_alpha.svg",
            "ALPHA_POLAR/CN_vs_alpha.svg",
        ]

    def test_defaults_keep_the_columns_the_data_has(self, tmp_path):
        config = self._config()
        frames = [entry["df"].assign(Mach=m) for entry in config.values() for m in (0.5, 0.9)]
        config = {"KW": {"df": pd.concat(frames[:2], ignore_index=True)}}
        planned = batch_plot(
            configuration_dict=config, y_axis_dict={"CN": {"col_name": "CN"}},
            sweep_dict=self.ALPHA_ONLY | {"beta": {"col_name": "beta"}},
            output_base=tmp_path, dry_run=True, report=False,
        )
        # Mach (a default key present in the data) still splits the tree;
        # Altitude_m, DL, DM, DN (absent) are no longer required.
        assert {p.relative_to(tmp_path).parts[1] for p in planned} == {"MACH_0.5", "MACH_0.9"}

    def test_full_pipeline_renders(self, tmp_path):
        _NO_FP_SEEN.clear()
        written = batch_plot(
            configuration_dict=self._config(),
            y_axis_dict=self.Y,
            sweep_dict={
                "alpha": {"col_name": "alpha", "symbol": r"$\alpha$",
                          "zoom": {"xlim": (2, 4), "mode": "both"}},
                "beta": {"col_name": "beta", "symbol": r"$\beta$"},
            },
            flight_point_dict={},
            output_base=tmp_path,
            formats=("png",),
            fold=["y", "context", "overlay"],
            on_before_save=_no_fp_hook,
            pdf_report=tmp_path / "report.pdf",
            report=True,
            verbose=True,
        )
        names = {p.relative_to(tmp_path).as_posix() for p in written}
        assert "ALPHA_POLAR/BETA_0/CN_vs_alpha.png" in names
        assert "ALPHA_POLAR/BETA_0/CN_vs_alpha_ZOOM_2_4.png" in names
        assert "BETA_POLAR/ALPHA_2/CA_vs_beta.png" in names
        assert any("/FOLD/" in name for name in names)
        assert any("/FOLD_OVERLAY/" in name for name in names)
        assert "report.pdf" in names
        assert all(p.stat().st_size > 0 for p in written)
        assert all(point == {} for point, _ in _NO_FP_SEEN)

    def test_title_without_context_has_no_empty_brackets(self, tmp_path):
        _NO_FP_SEEN.clear()
        config = self._config()
        for entry in config.values():
            entry["df"] = entry["df"][entry["df"]["beta"] == 0.0]
        batch_plot(
            configuration_dict=config, y_axis_dict=self.Y, sweep_dict=self.ALPHA_ONLY,
            flight_point_dict={}, output_base=tmp_path, formats=("png",),
            on_before_save=_no_fp_hook, report=False,
        )
        titles = {title for _, title in _NO_FP_SEEN}
        assert titles == {r"$C_N$ vs. $\alpha$", r"CA vs. $\alpha$"}

    def test_parallel(self, tmp_path):
        written = batch_plot(
            configuration_dict=self._config(), y_axis_dict=self.Y,
            sweep_dict=self.ALPHA_ONLY | {"beta": {"col_name": "beta"}},
            flight_point_dict={}, output_base=tmp_path, formats=("png",),
            n_jobs=2, report=False,
        )
        assert len(written) == 2 * 2 + 4 * 2

    def test_undeclared_varying_column_is_named(self, tmp_path):
        config = self._config()
        df = config["KW"]["df"]
        mixed = pd.concat([df.assign(Mach=0.5), df.assign(Mach=0.9)], ignore_index=True)
        with pytest.warns(RuntimeWarning, match=r"several rows per abscissa.*KW: Mach"):
            batch_plot(
                configuration_dict={"KW": {"df": mixed, "label": "KW"}},
                y_axis_dict=self.Y,
                sweep_dict=self.ALPHA_ONLY | {"beta": {"col_name": "beta"}},
                flight_point_dict={}, output_base=tmp_path, dry_run=True, report=False,
            )

    def test_exact_duplicates_are_not_reported(self, tmp_path, recwarn):
        config = self._config()
        df = config["KW"]["df"]
        batch_plot(
            configuration_dict={"KW": {"df": pd.concat([df, df], ignore_index=True)}},
            y_axis_dict=self.Y,
            sweep_dict=self.ALPHA_ONLY | {"beta": {"col_name": "beta"}},
            flight_point_dict={}, output_base=tmp_path, dry_run=True, report=False,
        )
        assert not [w for w in recwarn if "abscissa" in str(w.message)]

    def test_compare_refuses_without_flight_points(self, tmp_path):
        with pytest.raises(ValueError, match="at least one flight-point key"):
            batch_compare_flight_points(
                configuration_dict=self._config(), y_axis_dict=self.Y,
                sweep_dict=self.ALPHA_ONLY | {"beta": {"col_name": "beta"}},
                flight_point_dict={}, compare_flight_points={"A": {}, "B": {}},
                output_base=tmp_path, dry_run=True, report=False,
            )

    def test_carto_without_flight_points(self, tmp_path):
        from cfd_plot import batch_carto

        written = batch_carto(
            configuration_dict=self._config(), y_axis_dict=self.Y,
            sweep_dict=self.ALPHA_ONLY | {"beta": {"col_name": "beta"}},
            flight_point_dict={}, output_base=tmp_path, formats=("png",), report=False,
        )
        assert sorted(p.name for p in written) == ["CA_vs_alpha_beta.png", "CN_vs_alpha_beta.png"]


class _Lines:
    """Hook recording the data of every line drawn (picklable: module level)."""

    seen: list = []

    def __call__(self, fig, ax, context):
        for line in ax.get_lines():
            _Lines.seen.append((list(line.get_xdata()), list(line.get_ydata())))


class TestKeepOrder:
    """``keep_order``: table order kept, a NaN row breaks the curve."""

    @staticmethod
    def _run(tmp_path, keep_order):
        import numpy as np

        # a deflection traced along the incidence: it turns back (non-monotonic in x)
        df = pd.DataFrame({"M": 0.8, "alpha": [0.0, 1.0, 2.0, np.nan, 5.0, 6.0],
                           "dm": [0.0, 2.0, 1.0, np.nan, 3.0, 4.0], "Cz": [0.0, 0.1, 0.2, np.nan, 0.5, 0.6]})
        entry = {"df": df, "label": "A", "color": "C0"}
        if keep_order:
            entry["keep_order"] = True
        _Lines.seen = []
        with _no_warning():
            batch_plot(
                configuration_dict={"A": entry},
                y_axis_dict={"Cz": {"col_name": "Cz", "literal_name": "Cz", "symbol": "Cz", "unit": "-"}},
                sweep_dict={"dm": {"col_name": "dm", "literal_name": "dm", "symbol": "dm", "unit": "deg",
                                   "polar_prefix": "DM", "save_name": "DM"}},
                flight_point_dict={"M": {"values": [], "label": "M", "save_name": "M", "unit": "-"}},
                output_base=tmp_path, formats=("png",), on_before_save=_Lines(), report=False, n_jobs=1,
            )
        return next(s for s in _Lines.seen if len(s[0]) == 6)

    def test_table_order_and_break(self, tmp_path):
        import numpy as np

        x, y = self._run(tmp_path, keep_order=True)
        assert x[:3] == [0.0, 2.0, 1.0] and np.isnan(x[3]) and x[4:] == [3.0, 4.0]
        assert np.isnan(y[3])

    def test_default_still_sorts(self, tmp_path):
        x, _ = self._run(tmp_path, keep_order=False)
        assert x[:5] == [0.0, 1.0, 2.0, 3.0, 4.0]

    def test_not_reported_as_ignored(self):
        assert ignored_config_keys({"A": {"keep_order": True, "color": "C0"}}) == {}


def _no_warning():
    import contextlib
    import warnings

    @contextlib.contextmanager
    def ctx():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            yield

    return ctx()
