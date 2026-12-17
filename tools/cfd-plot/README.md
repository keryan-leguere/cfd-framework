# cfd-plot — Matplotlib figure template for CFD post-processing

A thin wrapper around Matplotlib that adds publication defaults (old-school framed axes,
white-filled markers, thick legend borders, bundled TeX Gyre fonts) **without hiding the
underlying API**. Every helper takes and returns ordinary Matplotlib objects, so you can
always drop back to `ax.something()` for anything the wrapper does not cover.

Four things it gives you that plain Matplotlib does not:

1. **Three consistent style profiles** — `notebook`, `slides`, `paper` — swapped with one call.
2. **CFD-shaped 2D helpers** — structured grids, masked bodies, vector fields, shared colorbars.
3. **Batch plotting** — generate hundreds of comparison figures across flight points from a
   handful of dictionaries.
4. **Animations** — GIF and MP4 that do not shake, boil or rescale, from one call or from
   your own capture loop.

---

## Table of contents

- [Install](#install)
- [Quick start](#quick-start)
- [1. Style profiles](#1-style-profiles)
- [2. Figure lifecycle](#2-figure-lifecycle)
- [3. 1D curves](#3-1d-curves)
- [4. Titles and annotations](#4-titles-and-annotations)
- [5. Axes helpers](#5-axes-helpers)
- [6. Legends](#6-legends)
- [7. 2D scalar fields](#7-2d-scalar-fields)
- [8. Interpolation](#8-interpolation)
- [9. Masking bodies](#9-masking-bodies)
- [10. Vector fields](#10-vector-fields)
- [11. Combined scalar + vector](#11-combined-scalar--vector)
- [12. Shared colorbar](#12-shared-colorbar)
- [13. Data preparation](#13-data-preparation)
- [14. Exporting figures](#14-exporting-figures)
- [15. Batch plotting](#15-batch-plotting)
  - [Cleaning the output tree](#cleaning-the-output-tree)
  - [Folding: bonus sheets that gather siblings](#folding-bonus-sheets-that-gather-siblings)
  - [Zooming on part of the x axis](#zooming-on-part-of-the-x-axis)
- [16. Animations (GIF / MP4)](#16-animations-gif--mp4)
- [17. Panel labels and palettes](#17-panel-labels-and-palettes)
- [18. PDF reports and contact sheets](#18-pdf-reports-and-contact-sheets)
- [19. Domain regions](#19-domain-regions)
- [20. Cartographies](#20-cartographies)
- [21. Bar charts: breakdowns against a Total](#21-bar-charts-breakdowns-against-a-total)
- [API reference](#api-reference)
- [Development](#development)
- [Troubleshooting](#troubleshooting)

---

## Install

```bash
cd tools/cfd-plot
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"      # runtime deps + pytest / ruff / mypy
pytest                       # 590 tests
```

| Extra | Pulls | Needed for |
|:---|:---|:---|
| *(base)* | `matplotlib`, `numpy`, **`pandas`** | `import cfd_plot` |
| `.[interp]` | `scipy` | `interpolate_field2d`, `plot_pcolormesh_interp` |
| `.[rich]` | `rich` | pretty terminal export reports |
| `.[dev]` | the above + `pytest`, `pytest-cov`, `pytest-mpl`, `ruff`, `mypy`, type stubs | development |

> **pandas is required, not optional.** `cfd_plot/__init__.py` re-exports `batch.py`, which
> imports pandas at module level — without it `import cfd_plot` raises `ImportError`.

Other packages in this repo (`cfd-perf`, `cfd-atm`, `cfd-stats`) import `cfd_plot`
*optionally*: install it next to them for house-styled figures, omit it and they fall back
to plain Matplotlib.

---

## Quick start

```python
import numpy as np
import matplotlib.pyplot as plt
from cfd_plot import use_style, plot_line, make_legend, save_figure

use_style("notebook")                       # or "slides", "paper"

alpha = np.linspace(-4, 16, 21)
fig, ax = plt.subplots()
plot_line(ax, alpha, 0.11 * alpha + 0.004 * alpha**2, label="SA")
plot_line(ax, alpha, 0.108 * alpha + 0.0035 * alpha**2, marker="s", label=r"$k$-$\omega$ SST")
ax.set_xlabel(r"$\alpha$ [deg]")
ax.set_ylabel(r"$C_N$ [-]")
make_legend(ax)

save_figure(fig, "output/polar", formats=("png", "svg"), report=True)
```

![notebook profile](00_DOC/FIGURES/01_style_notebook.png)

---

## 1. Style profiles

`use_style(profile)` applies a profile globally; `style_context(profile)` applies it to a
`with` block and restores the previous rcParams afterwards. Both accept `"notebook"`,
`"slides"`, `"paper"`.

| Profile | Target | Figsize | Base font | Line width | Grid | `savefig.dpi` |
|:---|:---|:---|:---|:---|:---|:---|
| `notebook` | screen, exploration | 8 × 5 | 11 | 1.8 | on | 150 |
| `slides` | projected slides | 12 × 7 | 16 | 2.8 | on | 600 |
| `paper` | reports, publications | 6 × 4 | 10 | 1.4 | **off** | 300 |

All three use a serif family (TeX Gyre Termes/Heros, bundled in `src/cfd_plot/fonts/` and
registered automatically at import — no system font install needed).

| `notebook` | `slides` | `paper` |
|:---:|:---:|:---:|
| ![notebook](00_DOC/FIGURES/01_style_notebook.png) | ![slides](00_DOC/FIGURES/01_style_slides.png) | ![paper](00_DOC/FIGURES/01_style_paper.png) |

```python
from cfd_plot import use_style, style_context

use_style("paper")                  # global, stays until changed

with style_context("slides"):       # scoped, auto-restored
    ...                             # everything drawn here is slide-styled
```

**Rule of thumb:** use `style_context` in libraries and scripts that produce several figures
in different styles; use `use_style` once at the top of a notebook.

---

## 2. Figure lifecycle

```python
new_figure(nrows=1, ncols=1, *, profile=None, figsize=None, **subplots_kw) -> (fig, axes)
```

A `plt.subplots` wrapper that can apply a profile for this figure only. `axes` is a bare
`Axes` for 1×1, otherwise the usual NumPy array.

```python
from cfd_plot import new_figure

fig, ax = new_figure()                           # single axes
fig, axes = new_figure(2, 2, figsize=(12, 8))    # axes.ravel() to iterate
fig, axes = new_figure(1, 3, profile="paper")    # profile for this figure only
```

`register_fonts()` re-registers the bundled fonts; call it only if you dropped extra
`.otf`/`.ttf` files into `src/cfd_plot/fonts/` at runtime.

---

## 3. 1D curves

![1D helpers](00_DOC/FIGURES/02_1d_helpers.png)

```python
plot_line(ax, x, y, *, marker="o", label=None, **kwargs) -> Line2D
plot_with_band(ax, x, y, *, y_low=None, y_high=None, band_alpha=0.15,
               band_color=None, band_label=None, **line_kwargs) -> (Line2D, PolyCollection | None)
plot_bar(ax, categories, values, *, label=None, color=None,
         edgecolor="0.15", edgewidth=None, **kwargs) -> BarContainer
```

For breakdowns — several series, stacked components, % of a Total — use `plot_bars`
([§21](#21-bar-charts-breakdowns-against-a-total)).

`plot_line` is `ax.plot` plus the house marker treatment: white-filled markers with a
coloured edge, which stay readable when curves overlap. Any Matplotlib keyword passes
straight through (`ls`, `color`, `lw`, `alpha`, …).

```python
plot_line(ax, alpha, cn_sa, label="SA")
plot_line(ax, alpha, cn_kw, marker="s", label=r"$k$-$\omega$ SST")
plot_line(ax, alpha, cn_exp, marker="^", ls="none", label="Experiment")   # markers only
```

`plot_with_band` draws a curve plus a shaded envelope — uncertainty, min/max across a sweep,
±2σ from an uncertainty study:

```python
plot_with_band(ax, alpha, cn, y_low=cn - 2 * sigma, y_high=cn + 2 * sigma,
               label="SA", band_label=r"$\pm\,2\sigma$")
```

`apply_marker_style(line)` retrofits the same marker treatment onto a `Line2D` you created
with plain `ax.plot`.

### `fill_between_curves`

![fill between curves](00_DOC/FIGURES/02b_fill_between.png)

```python
fill_between_curves(ax, x, y1, y2=0.0, *, color=None, alpha=0.15, label=None,
                    lines=True, line_kwargs=None, signed=False,
                    signed_colors=("tab:red", "tab:blue"), signed_labels=(None, None),
                    **fill_kwargs) -> (list[Line2D], list[PolyCollection])
```

Where `plot_with_band` shades an *uncertainty band around a central line*, this shades the
*gap between two curves that both matter* — a baseline against a modified configuration,
CFD against wind-tunnel data, the upper and lower bounds of an envelope. Neither curve is
privileged and there is no central line.

```python
fill_between_curves(ax, alpha, cn_sa, cn_kw, label="gap")     # between two curves
fill_between_curves(ax, alpha, cn_sa - cn_kw)                 # down to the zero baseline
fill_between_curves(ax, alpha, cn_sa, cn_kw, lines=False)     # shading only
```

The fill and both boundaries share one colour — the next of the cycle unless you pass
`color` — so the group reads as a single object. Only the fill is labelled; pass
`line_kwargs={"label": …}` if you want a boundary in the legend too. Boundaries carry no
markers by default: they delimit a region rather than report measurements.

**`signed=True`** splits the fill in two, coloured by which curve is on top — the useful
mode for "where does A beat B?". `interpolate=True` is applied for you so each half stops
exactly at the crossings instead of at the last sample before them. Here the fills carry
the meaning, so both boundaries drop to one neutral colour rather than competing for
attention:

```python
fill_between_curves(ax, alpha, cn_sa - cn_kw, signed=True,
                    signed_labels=("SA above", "SA below"))
```

---

## 4. Titles and annotations

![annotations](00_DOC/FIGURES/03_annotations.png)

```python
set_title(ax, text, **kwargs)          # styled axes title
set_subtitle(ax, text, **kwargs)       # smaller grey line under the title
set_suptitle(fig, text, **kwargs)      # figure-level title
add_textbox(ax, text, *, loc="upper right", fontsize=None, **kwargs)
annotate_point(ax, text, xy, *, xytext=None, offset=(30, 20), **kwargs)
add_reference_lines(ax, *, hlines=None, vlines=None, **kwargs)
```

```python
set_title(ax, "Normal force polar")
set_subtitle(ax, "M = 0.7, Re = 6e6")            # call AFTER set_title
add_reference_lines(ax, hlines=[0.0], vlines=[0.0])
add_textbox(ax, "mesh: 20 M cells\nsolver: foamRun", loc="upper left")
annotate_point(ax, "stall onset", (12.0, 1.89), offset=(-90, 30))
```

Two ordering rules worth remembering:

- **`set_subtitle` must come after `set_title`** — it reads the resolved title font size to
  pick its own, and pushes the title up to make room.
- **`annotate_point`'s `offset` is in points**, relative to the annotated data point;
  negative x moves the label left. Use it instead of hand-computing `xytext` in data
  coordinates, which breaks the moment the axis limits change.

To name a *stretch* of the x axis rather than a point — a regime, a domain, a phase — see
[19. Domain regions](#19-domain-regions).

---

## 5. Axes helpers

![axes helpers](00_DOC/FIGURES/04_axes_helpers.png)

```python
dual_axis(ax, *, ylabel="", color=None) -> Axes
set_axis_sci(ax, axis="y", *, scilimits=(0, 0), useMathText=True, useOffset=True)
sync_axes_limits(axes, *, which="y", margin=None)
apply_oldschool_axes(ax, *, legend=True, legend_kwargs=None)
```

**`dual_axis`** is a styled `twinx()`: pass `color=` and the right spine, ticks and label are
all tinted, so the reader can tell which curve belongs to which scale.

```python
ax_r = dual_axis(ax, ylabel=r"$C_D$ [-]", color="C3")
plot_line(ax_r, alpha, cd, marker="s", color="C3", label=r"$C_D$")
```

**`set_axis_sci`** forces clean scientific notation (`×10⁻⁴` in the corner) — the right call
for residuals and small pressure differences.

**`apply_oldschool_axes`** applies the spine/tick/legend polish on its own — useful when you
built the axes yourself and only want the finishing touches.

### `sync_axes_limits`

Panels drawn side by side autoscale independently, so a curve that looks steep in one panel
and flat in another may be the same curve. `sync_axes_limits` scans the *plotted data* of
every axes you give it, takes the global min/max, pads it the way Matplotlib's autoscale
would, and applies that one range everywhere. This is what makes multi-panel comparisons
honest:

![sync_axes_limits](00_DOC/FIGURES/04b_sync_axes_limits.png)

```python
sync_axes_limits(axes, which="y")                # or "x", or "both"
sync_axes_limits(axes, which="y", margin=0.0)    # flush with the data — no padding
sync_axes_limits(fig.axes, which="both")         # accepts any Axes iterable, or a bare Axes
```

**Every kind of drawn data is scanned**, not just curves:

| Scanned | Covers |
|:---|:---|
| lines | `ax.plot`, `plot_line`, the line part of `ax.errorbar` |
| collections | `ax.scatter`, `ax.fill_between` — so the band of `plot_with_band` is included, not clipped — `pcolormesh`, … |
| patches | `ax.bar`, `plot_bar` |
| images | `ax.imshow`, via its extent |

**Deliberately ignored:** artists drawn in a *blended* transform, because they mark a
position rather than carry data — `ax.axhline`/`ax.axvline` (so `add_reference_lines`) and
`ax.axhspan`/`ax.axvspan`. A reference line at an arbitrary value therefore cannot blow up
the shared scale. Invisible artists are skipped too.

**Sticky edges are honoured**, like Matplotlib's own autoscale: a bar chart whose data starts
at zero keeps sitting on its baseline instead of floating above it.

Call it **after** plotting everything and before saving. It sets explicit limits, so anything
drawn afterwards will not re-trigger autoscale.

> Fixed in the current version: `sync_axes_limits` previously scanned only `Line2D` artists.
> Panels containing scatters, bars, images or fill-betweens were left unsynced — and a mix of
> a line panel and a scatter panel synced to the *line's* range, silently clipping the
> scatter. If you have code that worked around this, you can drop the workaround.

---

## 6. Legends

![legends](00_DOC/FIGURES/05_legends.png)

```python
make_legend(ax, **kwargs)
make_figure_legend(fig, axes=None, *, loc="center right", bbox_to_anchor=(1.02, 0.5),
                   ncol=1, dedupe=True, frame_linewidth=None, **kwargs)
```

`make_legend` is the per-axes legend with the house frame. `make_figure_legend` collects
handles from **every** axes, drops duplicate labels (`dedupe=True`) and places one legend
outside the figure — the right choice when panels share the same series:

```python
fig, axes = new_figure(1, 2)
# ... plot the same three series on both panels ...
make_figure_legend(fig, axes, loc="center right", bbox_to_anchor=(1.13, 0.5))
```

---

## 7. 2D scalar fields

![2D scalar fields](00_DOC/FIGURES/06_field2d.png)

```python
plot_contour(ax, x, y, z, *, levels=15, colors=None, cmap=None, linewidths=1.0, ...)
plot_contourf(ax, x, y, z, *, levels=20, cmap="viridis", colorbar=True, ...)
plot_pcolormesh(ax, x, y, z, *, cmap="viridis", shading="auto", colorbar=True, ...)
plot_imshow(ax, z, *, extent=None, origin="lower", cmap="viridis", colorbar=True, ...)
```

All four **return `(artist, colorbar)`** — the colorbar is `None` when `colorbar=False`.
Remember to unpack:

```python
mesh, cbar = plot_pcolormesh(ax, x, y, z, cmap="RdBu_r", cbar_label=r"$C_p$ [-]")
```

Which one to use:

| Function | Use when | Notes |
|:---|:---|:---|
| `plot_contour` | you want **lines only**, e.g. Mach isolines over a filled field | `colors="k"` for monochrome |
| `plot_contourf` | smooth filled field, publication look | interpolates between levels |
| `plot_pcolormesh` | you must show the **real cell values**, no interpolation | honest for coarse grids |
| `plot_imshow` | regularly-spaced data, fastest path | needs `extent=(x0, x1, y0, y1)` |

Shared keywords: `vmin`/`vmax`/`norm` (colour scaling), `cbar_label`, `bad_color` (colour for
masked cells), `aspect` (`"equal"` by default — geometry is not distorted).

`x` and `y` accept either 1D vectors or full 2D meshgrids; they are normalised internally.

---

## 8. Interpolation

![interpolation](00_DOC/FIGURES/07_interpolation.png)

```python
interpolate_field2d(x, y, z, *, factor=2, method="cubic") -> (xi, yi, zi)
plot_pcolormesh_interp(ax, x, y, z, *, factor=2, method="cubic", ...)
```

Refines a structured grid by `factor` in each direction (requires SciPy —
`pip install -e ".[interp]"`). `plot_pcolormesh_interp` interpolates and draws in one call.

> **Interpolation is cosmetic.** It makes a coarse CFD grid look smooth; it does not add
> information and it will happily smooth over a shock. For quantitative plots prefer
> `plot_pcolormesh` on the raw grid.

---

## 9. Masking bodies

![masking](00_DOC/FIGURES/08_masking.png)

```python
mask_field(z, condition, *, fill=None) -> np.ma.MaskedArray
dataframe_to_masked_grid(df, *, x="x", y="y", values=None, mask_column, mask_value,
                         keep=True, fill=None, sort=True)
```

`mask_field` blanks the cells where `condition` is `True` — typically the solid body inside
the domain. Then either grey them out with `bad_color`, or draw the silhouette with the
`mask_outline` family of keywords available on `plot_contourf`, `plot_pcolormesh` and
`plot_contour_quiver`:

```python
inside = (X**2 / 1.1**2 + Y**2 / 0.45**2) < 1.0
z_masked = mask_field(z, inside)

plot_pcolormesh(ax, x, y, z_masked, bad_color="0.85")                    # grey body

plot_contourf(ax, x, y, z_masked, bad_color="white",
              mask_outline=inside, mask_outline_color="k", mask_outline_width=1.8)
```

| Keyword | Meaning |
|:---|:---|
| `mask_outline` | boolean array — the region to outline |
| `mask_outline_color` / `_width` | stroke colour and width |
| `mask_outline_level` | contour level of the boolean field (default `0.5` — the edge) |
| `mask_outline_zorder` | draw order; raise it to keep the outline on top |

---

## 10. Vector fields

![vector fields](00_DOC/FIGURES/09_vector2d.png)

```python
compute_speed(u, v) -> np.ndarray
subsample_vectors(x, y, u, v, *, stride=None, target=25) -> (x, y, u, v)
plot_quiver(ax, x, y, u, v, *, color=None, scale=None, pivot="mid", stride=None,
            magnitude_color=False, cmap="viridis", colorbar=False, ...)
plot_streamplot(ax, x, y, u, v, *, density=1.2, color=None, linewidth=None,
                cmap="viridis", norm=None, colorbar=False, ...)
```

A full CFD grid has far too many cells to draw an arrow per cell. Two ways to thin it out:

```python
plot_quiver(ax, x, y, u, v, stride=4)                        # every 4th point
xs, ys, us, vs = subsample_vectors(x, y, u, v, target=18)    # ≈18 arrows per direction
```

`target=` is usually what you want: it picks the stride for you, so arrow density stays
readable no matter the grid resolution.

Colour the arrows by magnitude with `magnitude_color=True`, or colour streamlines by any field:

```python
speed = compute_speed(u, v)
plot_streamplot(ax, x, y, u, v, density=1.4, color=speed, cmap="plasma",
                colorbar=True, cbar_label=r"$|U|$ [m/s]")
```

---

## 11. Combined scalar + vector

![composite](00_DOC/FIGURES/10_composite.png)

```python
plot_contour_quiver(ax, x, y, z, u, v, *, scalar_kind="contourf", levels=20,
                    cmap="viridis", cbar_label=None, quiver_stride=4,
                    quiver_color="k", quiver_scale=None, mask_outline=None, ...)
```

Scalar background + velocity arrows in one call; returns `(scalar_artist, quiver, colorbar)`.
`scalar_kind` selects the background renderer (`"contourf"`, `"contour"`, `"pcolormesh"`).

The right-hand panel above shows the manual equivalent — draw the background yourself, then
overlay `subsample_vectors` + `plot_quiver` — which you want when the two layers need
different masks or colour scales.

---

## 12. Shared colorbar

![shared colorbar](00_DOC/FIGURES/11_shared_colorbar.png)

```python
add_shared_colorbar(fig, mappable, *, axes=None, location="right", size="2%",
                    pad=0.02, match_axes=True, label=None, **kwargs)
```

One colour scale across several panels — mandatory when the panels are meant to be compared.
Two things must line up:

1. **Pin the scale on every panel** with the same `vmin`/`vmax`, otherwise each panel
   normalises independently and the shared bar lies.
2. **Turn off the per-panel colorbars** with `colorbar=False`.

```python
fig, axes = new_figure(1, 3, figsize=(14, 3.8))
for ax, mach in zip(axes, (0.5, 0.7, 0.85), strict=True):
    mappable, _ = plot_pcolormesh(ax, x, y, cp[mach], cmap="RdBu_r",
                                  colorbar=False, vmin=-0.9, vmax=0.9)
add_shared_colorbar(fig, mappable, axes=axes, location="right", label=r"$C_p$ [-]")
```

With `match_axes=True` (default) the bar height is computed from the bounding box of the
target axes, so it aligns with the panels instead of the whole figure.

---

## 13. Data preparation

![data prep](00_DOC/FIGURES/12_prep.png)

Post-processing usually hands you a **long** table (one row per point), while the plotting
functions want a **2D grid**. These bridge the gap:

```python
reshape_structured2d(x, y, values, *, order="yx") -> (X, Y, Z)
dataframe_to_grid(df, *, x="x", y="y", values=None, sort=True) -> (x, y, Z)
dataframe_to_masked_grid(df, *, x="x", y="y", values=None, mask_column, mask_value, ...)
extract_slice2d(field, *, axis, index=None, coord=None, x=None, y=None, z=None)
mask_field(z, condition, *, fill=None)
```

```python
df = pd.read_csv("surface.csv")          # columns: x, y, cp
gx, gy, gz = dataframe_to_grid(df, x="x", y="y", values="cp")
plot_pcolormesh(ax, gx, gy, gz, cbar_label=r"$C_p$ [-]")
```

**`extract_slice2d` cuts a plane out of a 3D volume**, not a line out of a plane. The volume
must be shaped `(nx, ny, nz)` — i.e. `np.meshgrid(x, y, z, indexing="ij")` ordering — and it
returns `(c1, c2, plane)`:

```python
X, Y, Z = np.meshgrid(x, y, z, indexing="ij")
c1, c2, plane = extract_slice2d(volume, axis="z", coord=0.75, x=x, y=y, z=z)
plot_pcolormesh(ax, c1, c2, plane)
```

Use `index=` for a direct index or `coord=` for the nearest physical coordinate (which needs
the matching 1D coordinate vector).

---

## 14. Exporting figures

```python
save_figure(fig, path, *, formats=("png",), dpi=None, transparent=None,
            declassify=None, declassify_label="DECLASSIFIE",
            declassify_stamp_kw=None, report=False) -> list[Path]
print_file_report(files, *, title="Exported files")
```

`path` is a base path **without extension**; parent directories are created for you.
Supported formats: `png`, `svg`, `pdf`, `emf` (EMF goes through an SVG intermediate and needs
Inkscape on `PATH` — without it the SVG is kept and a warning is logged).

```python
files = save_figure(fig, "output/polar", formats=("png", "svg", "pdf"), report=True)
```

`report=True` prints a table of what was written (Rich if installed, plain text otherwise).

### Declassified variants

`declassify="x" | "y" | "both"` writes a **second** file alongside the normal one with the
tick labels stripped from those axes and a stamp in the corner — for sharing a trend without
disclosing the values.

| Normal | `declassify="y"` |
|:---:|:---:|
| ![normal](00_DOC/FIGURES/13_declassify.png) | ![declassified](00_DOC/FIGURES/13_declassify_declass_y.png) |

```python
save_figure(fig, "output/polar", formats=("png",), declassify="y")
# → output/polar.png  and  output/polar_declass_y.png
```

Override the stamp text with `declassify_label=`, its appearance with `declassify_stamp_kw=`.
In a `batch_plot`, the same call goes in an `on_before_save` hook — see
[Hooks](#hooks) for a ready-made one.

---

## 15. Batch plotting

The problem: you have results from several sources (CFD codes, analytics, wind tunnel), for
many flight points, and you want the same comparison figure for every combination.
`batch_plot` takes four dictionaries and writes the whole tree.

![batch plot](00_DOC/FIGURES/19_batch_plot.png)

### The four dictionaries

**`configuration_dict`** — one entry per data source. `df` is the loaded DataFrame; every key
Matplotlib recognises (`color`, `marker`, `linestyle`, the `lw`/`ls`/`ms` aliases, …) is
forwarded to `plot_line` as a style keyword.

```python
configuration_dict = {
    "KW":  {"name": "KW",  "label": r"$k$-$\omega$", "df": df_kw,  "color": "C0", "marker": "o"},
    "SA":  {"name": "SA",  "label": "SA",            "df": df_sa,  "color": "C1", "marker": "s"},
    "EXP": {"name": "REF", "label": "Ref.",          "df": df_exp, "color": "C2",
            "marker": "^", "linestyle": "--"},
}
```

Every *other* key is yours. An entry is the natural place to record what the source actually
is, and those keys are simply left alone — they never reach `ax.plot`:

```python
configuration_dict = {
    "KW": {"name": "KW", "label": r"$k$-$\omega$", "df": df_kw,
           "color": "C0", "marker": "o",     # → plot_line
           "masse": 1200.0, "maillage": "fin", "run": "2026-02-11_A"},   # → yours
}
```

The list of accepted keywords is asked of Matplotlib itself, so it follows the version you
have installed. Three helpers say which side of the line a key falls on, and `verbose=True`
prints a `Metadata keys` line naming everything kept aside — that is where a misspelt
`colour` shows up, since an unknown keyword is now ignored instead of raising:

```python
from cfd_plot import config_style_keys, config_extra_keys, ignored_config_keys

config_style_keys(configuration_dict["KW"])   # ['color', 'marker']
config_extra_keys(configuration_dict["KW"])   # ['maillage', 'masse', 'run']
ignored_config_keys(configuration_dict)       # {'KW': ['maillage', 'masse', 'run']}
```

If you ever need to force a keyword through untouched, put it under `style`: that sub-dict is
merged last and never filtered.

`keep_order: True` draws the rows **in table order** instead of sorting them by abscissa. Use it
for a curve parametrised by something other than its x — an equilibrium polar `α_eq(δm_eq)` that
turns back on itself, `Cz(Cx)` — where sorting would zig-zag between branches. A row whose
abscissa is NaN then **breaks** the line, so one source can carry several separate branches
(e.g. two trimmable incidence ranges) without a segment joining them across the gap.

```python
"KW": {"df": df_kw, "color": "C0", "style": {"path_effects": [...], "gapcolor": "w"}},
```

**`y_axis_dict`** — the quantities of interest (one figure per entry).

```python
y_axis_dict = {
    "CN": {"col_name": "CN", "literal_name": "Normal force coefficient",
           "symbol": r"$C_N$", "unit": "-", "y_save_name": "CN"},
}
```

**`sweep_dict`** — the variables that can go on the X axis. `polar_prefix` names the top
directory level; `save_name` is used for sibling sweeps pinned in the path.

```python
sweep_dict = {
    "alpha": {"col_name": "alpha", "literal_name": "Angle of attack", "symbol": r"$\alpha$",
              "unit": "°", "x_save_name": "alpha", "polar_prefix": "ALPHA_POLAR",
              "label": r"$\alpha$", "save_name": "ALPHA"},
}
```

`values` on a sweep says **where it is pinned** — which of its values become a directory level
on the polars drawn against *another* sweep. It never touches the abscissa: the polar that
draws this sweep always shows every point the table holds, which is the whole reason for
calling a model finely.

A sweep entry may also carry a **`zoom`** — an x range to magnify, as an extra figure or as an
inset on the full one. See [Zooming on part of the x axis](#zooming-on-part-of-the-x-axis).

**`flight_point_dict`** — the parameters that define a flight point. `values` says which
levels to write, and can be left empty to take every value the data holds:

```python
from cfd_plot import discover_flight_point_values

keys = ["Mach", "Altitude_m", "alpha", "beta"]
found = discover_flight_point_values(configuration_dict, keys)
flight_point_dict = {
    "Mach":       {"values": found["Mach"],       "label": "M", "save_name": "M", "unit": "-"},
    "Altitude_m": {"values": found["Altitude_m"], "label": "Z", "save_name": "Z", "unit": "m"},
    "alpha":      {"values": found["alpha"],      "label": r"$\alpha$", "save_name": "ALPHA", "unit": "°"},
    "beta":       {"values": found["beta"],       "label": r"$\beta$",  "save_name": "BETA",  "unit": "°"},
}
```

A key present in **both** `sweep_dict` and `flight_point_dict` is handled by the sweep — it is
the abscissa on its own polar and a directory level on every other — but it **keeps the
`values` you wrote in `flight_point_dict`**, since that is where a reader naturally writes
"alpha is 0 and 10 for me". So you can keep one reusable `flight_point_dict` across projects
instead of editing it per sweep:

```python
sweep_dict        = {"alpha": {...}, "beta": {...}}
flight_point_dict = {"alpha": {"values": [0, 10], ...}, "Mach": {"values": [0.8, 1.2], ...}}
```

- the **alpha** polar draws all hundred alphas of a finely called model, one curve per figure;
- the **beta** polar is written at `ALPHA_0/` and `ALPHA_10/` only — two sheets, not a hundred.

Without the `values`, every alpha the table holds becomes a directory on the beta polar, and
the sheet count follows the discretisation rather than the study. A declared value that no row
holds is **named in a warning** rather than costing a directory that silently never appears.

**`flight_point_dict` is optional.** A study with no flight point at all — one table of
polars, a single condition — keeps the same formalism:

| You pass | Flight-point keys |
|:---|:---|
| `flight_point_dict={}` | **none**: one figure per (polar, pinned sweeps, Y), no flight-point directory level |
| nothing, or `None` | the keys of `DEFAULT_FLIGHT_POINT_KEYS` = `("Mach", "Altitude_m", "DL", "DM", "DN")` **that the tables actually hold** — none of them is required any more |
| `{"Mach": {...}, …}` | exactly those |

```python
batch_plot(configuration_dict=configuration_dict, y_axis_dict=y_axis_dict,
           sweep_dict={"alpha": {...}}, flight_point_dict={}, output_base="FIGURE")
# → FIGURE/ALPHA_POLAR/CN_vs_alpha.svg      title: "C_N vs. α", no empty brackets
```

Everything else works unchanged — pinned sweeps, folds, zooms, hooks (`context.flight_point`
is `{}`), `pdf_report`, `n_jobs`, `batch_carto`. The one exception is
`batch_compare_flight_points`, whose panels *are* flight points: without any key every panel
would draw the same curves, so it refuses with a message pointing to `batch_plot`.

With no flight point, a column you did not declare is no longer split into directories — and if
it still varies (two Mach numbers in the table, say), the rows of both land in one curve, sorted
by x into a zigzag that looks like noisy data. `batch_plot` (and the compare) **warn** whenever a
curve holds several rows for one abscissa, naming the columns that tell them apart
(`KW: Mach`); declare those as flight points or sweeps, or filter the tables first. Rows that are
exact duplicates split nothing and are not reported. The check is not specific to `{}`: it
fires for any column left out of both dictionaries.

### Running it

```python
from cfd_plot import batch_plot

written = batch_plot(
    configuration_dict=configuration_dict,
    y_axis_dict=y_axis_dict,
    sweep_dict=sweep_dict,
    flight_point_dict=flight_point_dict,
    output_base="09_POST_TRAITEMENT/FIGURE",
    style_profile="paper",
    formats=("svg",),
    n_jobs=-1,          # all cores; 1 = serial
    dry_run=False,      # True → report what would be written, draw nothing
    report=True,
)
```

Output tree — one directory level per varying parameter; levels for constant parameters are
omitted:

```
FIGURE/
└── ALPHA_POLAR/            ← sweep_dict[...]["polar_prefix"]
    ├── M_0.7/
    │   ├── Z_5000/
    │   │   ├── BETA_0/
    │   │   │   └── CN_vs_alpha.svg
    │   │   └── BETA_2/
    │   └── Z_10000/
    └── M_0.85/
```

Start with `dry_run=True` — it reports the figure count without rendering, which is how you
catch a dictionary mistake before waiting on 200 renders.

### Comparing flight points on one figure

![batch compare](00_DOC/FIGURES/20_batch_compare.png)

`batch_compare_flight_points` puts several flight points side by side as subplots. Each entry
of `compare_flight_points` is **one panel** and must pin *every* active flight-point key:

```python
from cfd_plot import batch_compare_flight_points

compare = {
    "M 0.70": {"Mach": 0.70, "Altitude_m": 5000, "beta": 0.0},
    "M 0.80": {"Mach": 0.80, "Altitude_m": 5000, "beta": 0.0},
    "M 0.85": {"Mach": 0.85, "Altitude_m": 5000, "beta": 0.0},
}

batch_compare_flight_points(
    configuration_dict=configuration_dict, y_axis_dict=y_axis_dict,
    sweep_dict=sweep_dict, flight_point_dict=flight_point_dict,
    compare_flight_points=compare, output_base="FIGURE",
    max_cols=3,          # 1–3 panels per row
    sync_axes="both",    # the default; "y", "x", or None
)
```

Omitting a key raises `KeyError: compare_flight_points['…'] missing flight-point keys: [...]`.
The sweep variable (`alpha` here) is excluded automatically.

**The panels share their limits by default** (`sync_axes="both"`, through
[`sync_axes_limits`](#sync_axes_limits)). Panels autoscaled independently make the same curve
look steep in one and flat in the next — the one thing a compare figure exists to rule out. A
Mach 0.85 panel whose `CN` runs five times higher than the Mach 0.70 one is exactly the case
you want to *see*, not to have normalised away by three separate autoscales. Pass
`sync_axes="y"` to leave the x ranges alone (each panel then ends where its own sweep does),
or `sync_axes=None` for the old per-panel behaviour.

Two details worth knowing:

- Only the panels that carry data are synced. A three-panel figure on a two-wide grid has a
  hidden fourth cell; it takes no limits and its emptiness never enters the shared range.
- **The sync runs before `on_before_save`**, exactly as on a folded sheet: the hook is your last
  word, so limits it pins survive, and limits it reads are the ones the figure ships with. A
  hook that adds data wider than the curves (a dispersion band) should widen the limits itself,
  or take `sync_axes=None` and call `sync_axes_limits(fig.axes)` from the last panel.

### Cleaning the output tree

A batch tree is generated output, and the generator only ever *writes*. Rename a Y variable,
drop a flight point, change a `save_name` — the previous run's files stay where they were and
nothing overwrites them. What you open afterwards is a directory holding two studies with no
way to tell which figure came from which. `clean` is the answer:

```python
batch_plot(..., clean=True)     # or clean="figures" — same thing
batch_plot(..., clean="all")    # rm -rf the tree, non-figures included
```

`clean=True` deletes only files with a figure extension (`.svg`, `.png`, `.pdf`, `.gif`,
`.mp4`, …) and then prunes the directories left empty — a `notes.md` or a CSV you dropped in
there survives. `clean="all"` removes the whole tree. Both honour `dry_run`, so
`batch_plot(dry_run=True, clean=True, verbose=True)` tells you what would go *and* what would
arrive, without touching the disk.

The same argument works on `batch_compare_flight_points`. Standalone:

```python
from cfd_plot import clean_figure_dir

report = clean_figure_dir("09_POST_TRAITEMENT/FIGURE", mode="figures", dry_run=True)
print(report.summary())   # clean (figures): would remove 214 file(s) and 61 empty ...
```

`output_base` is almost always assembled from variables, and an empty one turns it into `/`
or `$HOME` — where `mode="all"` is unrecoverable. So `clean_figure_dir` refuses the filesystem
root, the home directory, any top-level directory, and the root of a git repository. A figure
directory *inside* a repository is fine; the repository itself is not.

### Folding: bonus sheets that gather siblings

A batch run produces one figure per (polar, condition, Y). That is the right unit to *produce*
and the wrong unit to *read*: comparing CN against CA at one condition means opening two files,
and comparing one Y across nine incidences means opening nine files in nine directories.
`fold` writes **bonus sheets** that gather those siblings onto one page. The individual figures
stay exactly where they were — a fold is an extra file, never a replacement.

```python
batch_plot(..., fold="y")                # every Y of one condition, on one sheet
batch_plot(..., fold="context")          # one Y across conditions, as panels
batch_plot(..., fold="context-overlay")  # ... or all on one axes
batch_plot(..., fold=True)               # shorthand for ("y", "context")
```

`fold` exists on `batch_plot` only. A compare figure is already several flight points on one
sheet, so there is nothing left to fold.

#### The study these examples fold

Everything below is one real run, with **two sweeps** — so `alpha` is the x axis of one polar
and a pinned directory level in the other:

```python
sweep_dict  = {"alpha": {...}, "beta": {...}}   # → ALPHA_POLAR and BETA_POLAR
y_axis_dict = {"CN": {...},    "CA": {...}}     # → two quantities
# discovered from the data: Mach ∈ {0.70, 0.85}, Altitude_m ∈ {5000, 8000, 10000},
#                           alpha ∈ 0…8 (nine values), beta ∈ {0, 2}
```

That is **132 figures**, one directory level per varying parameter:

```
FIGURE/
├── ALPHA_POLAR/                     ← x = alpha, so beta is pinned in the path
│   ├── M_0.7/
│   │   ├── Z_5000/
│   │   │   ├── BETA_0/
│   │   │   │   ├── CN_vs_alpha.svg
│   │   │   │   └── CA_vs_alpha.svg
│   │   │   └── BETA_2/              ← the same two files
│   │   ├── Z_8000/                  ← ... and again, per beta
│   │   └── Z_10000/
│   └── M_0.85/                      ← ... and again, per altitude and beta
└── BETA_POLAR/                      ← x = beta, so *alpha* is pinned in the path
    ├── M_0.7/
    │   ├── Z_5000/
    │   │   ├── ALPHA_0/
    │   │   │   ├── CN_vs_beta.svg
    │   │   │   └── CA_vs_beta.svg
    │   │   ├── ALPHA_1/             ← ...
    │   │   └── ALPHA_8/             ← nine incidences, two files each
    │   ├── Z_8000/
    │   └── Z_10000/
    └── M_0.85/
```

`BETA_POLAR` is where folding earns its keep: 108 of those 132 files, spread over 54
directories that differ by one number.

#### `fold="y"` — every Y of one condition

One sheet per condition, one panel per entry of `y_axis_dict`, written **beside** the figures
it folds:

![fold y](00_DOC/FIGURES/28_batch_fold_y.png)

```
FIGURE/ALPHA_POLAR/M_0.7/Z_8000/BETA_0/
├── CN_vs_alpha.svg
├── CA_vs_alpha.svg
└── FOLD_Y_vs_alpha.svg      ← the fold: both quantities, same condition
```

**+66 sheets** here — one per leaf directory, in both polars (12 in `ALPHA_POLAR`, 54 in
`BETA_POLAR`). The panels keep **independent** axes: CN and CA have different units, so a
shared scale would flatten one of them. For the same reason `layout="overlay"` is rejected for
`kind="y"` — stacking quantities that share no unit on one axis is a coincidence, not a figure.

The heading names the quantities on the first line and the condition on the second, so the
sheet is readable out of context.

#### `fold="context"` — one Y across conditions

One sheet per Y, gathering the conditions that differ only by a directory level, under a
`FOLD/` sub-directory of the polar:

![fold context](00_DOC/FIGURES/26_batch_fold.png)

```python
batch_plot(..., fold=FoldSpec(kind="context", over=("Altitude_m",)))
```

```
FIGURE/ALPHA_POLAR/FOLD/
├── M_0.7/
│   ├── BETA_0/
│   │   ├── CN_vs_alpha_by_Z.svg     ← the three altitudes, one panel each
│   │   └── CA_vs_alpha_by_Z.svg
│   └── BETA_2/
└── M_0.85/
```

**+44 sheets**: 8 here (2 Mach × 2 beta × 2 Y), and 36 in `BETA_POLAR`, where the altitude
also varies under every pinned alpha.

Read the naming as a sentence: the **filename** says what was folded (`_by_Z`), the **path**
keeps what was not (`M_0.7/BETA_0`). Panels share their scales by default — same quantity,
same unit, so a common range is what makes them comparable.

#### `over=` — choosing what gets folded

`over` names the flight-point or sweep keys the sheet gathers. Left out, it folds *everything*
that varies inside the polar, which gives one family per Y covering the whole study.

The interesting case in this run is folding **over alpha**, in the polar where alpha is a
pinned directory level rather than the x axis:

```python
batch_plot(..., fold=FoldSpec(kind="context", over=("alpha",)))
```

```
FIGURE/BETA_POLAR/FOLD/
├── M_0.7/
│   ├── Z_5000/
│   │   ├── CN_vs_beta_by_ALPHA_p1of2.svg    ← alpha 0…5
│   │   ├── CN_vs_beta_by_ALPHA_p2of2.svg    ← alpha 6…8
│   │   ├── CA_vs_beta_by_ALPHA_p1of2.svg
│   │   └── CA_vs_beta_by_ALPHA_p2of2.svg
│   ├── Z_8000/
│   └── Z_10000/
└── M_0.85/
```

Nine directories of two files each collapse to two sheets per Y: **24 sheets standing in for
all 108 `BETA_POLAR` figures**. Nothing appears under `ALPHA_POLAR/` — there alpha is the
x axis, so there is no family of alphas to fold, and the key is skipped rather than erroring.
That is the general rule: a key that is a polar's own sweep, or that does not vary inside it,
simply produces no sheet there.

Naming a key that exists nowhere in the run *is* an error:

```
ValueError: FoldSpec.over refers to unknown keys ['Reynolds'].
            Available: ['Altitude_m', 'DL', 'DM', 'DN', 'Mach', 'alpha', 'beta'].
```

#### `max_panels` — a family too big for one sheet

A family larger than `max_panels` (6 by default) is **split**, never shrunk. The extra sheets
are numbered in the filename *and* in the subtitle, so a printed page still says which part it
is. The picture below is `CN_vs_beta_by_ALPHA_p1of2.svg` from the tree above — alpha 0 to 5,
with 6 to 8 on the second sheet:

![fold split](00_DOC/FIGURES/29_batch_fold_split.png)

A family of **one** is skipped entirely — a single-panel sheet is a copy of the figure it
folds, under a name that suggests otherwise.

#### `layout="overlay"` — all conditions on one axes

The altitude family again — `over=("Altitude_m",)`, the same sheet as two sections above —
drawn together instead of side by side, under `FOLD_OVERLAY/`:

![fold overlay](00_DOC/FIGURES/27_batch_fold_overlay.png)

Colour reads the **condition**, marker and linestyle read the **source** — that assignment is
what keeps a legend of `n_conditions × n_sources` entries decodable. With a single source the
legend drops the source name and shows the conditions alone, which is what this layout is best
at: one CFD campaign, one model, several altitudes.

`overlay_color="source"` flips it — each source keeps its own colour, and the condition is read
off the dash pattern:

![fold overlay by source](00_DOC/FIGURES/30_batch_fold_overlay_source.png)

Whichever you pick, the style channel carrying the *condition* overrides what
`configuration_dict` set there — `color` under `"fold"`, `linestyle` under `"source"` — and the
other channel is passed through untouched.

#### Every option

```python
from cfd_plot import FoldSpec

batch_plot(
    ...,
    fold=[
        FoldSpec(kind="y"),
        FoldSpec(kind="context", over=("Altitude_m",), max_panels=6, max_cols=3),
        FoldSpec(kind="context", layout="overlay", over=("Altitude_m",)),
        FoldSpec(kind="context", layout="overlay", over=("Altitude_m",),
                 overlay_color="source", folder="FOLD_OVERLAY_SOURCE"),
    ],
)
```

| Field | Default | Meaning |
|:---|:---|:---|
| `kind` | `"y"` | `"y"` folds the quantities, `"context"` folds the conditions |
| `layout` | `"subplot"` | `"subplot"` or `"overlay"`; `"overlay"` is rejected for `kind="y"` |
| `over` | `None` | keys a context fold gathers; `None` = every key that varies in the polar |
| `max_panels` | `6` | panels (or overlaid conditions) per sheet; the rest go to `_p2of3`, … |
| `max_cols` | `3` | subplot grid width, 1–3 |
| `folder` | `None` | sub-directory of the polar; `None` → `FOLD` / `FOLD_OVERLAY` |
| `sync_axes` | `"auto"` | `"x"`, `"y"`, `"both"`, `None`; `"auto"` = `"both"` for context subplots, off elsewhere |
| `overlay_color` | `"fold"` | `"fold"` colours by condition, `"source"` colours by source |

Two specs of the same layout writing to the same folder would overwrite each other, which is
what `folder` is for — as in the fourth entry above.

Shorthand strings map onto specs: `"y"` → `FoldSpec(kind="y")`, `"context"` →
`FoldSpec(kind="context")`, `"context-overlay"` (alias `"overlay"`) →
`FoldSpec(kind="context", layout="overlay")`, and `fold=True` → `("y", "context")`. A typo is
reported with the list of valid names rather than silently folding nothing.

#### Folds in the rest of the pipeline

They are ordinary figures as far as everything else is concerned:

- `verbose=True` prints a *Folded sheets* table before anything is drawn, one row per spec
  with the number of sheets it will produce — including a **zero**, which is how a mistaken
  `over=` is caught early rather than by noticing an empty directory later;
- `dry_run=True` returns every path, folds included, without drawing;
- `n_jobs` renders them in the same process pool;
- `pdf_report` includes them, in a `Folded` section under their own polar rather than as an
  orphan chapter at the end;
- the returned list contains their paths;
- `on_before_save` is called once per axes, with `context.fold_kind`, `context.fold_layout`
  and `context.fold_label` set (an overlay has one axes, so it gets one call whose
  `fold_label` names every condition on it):

```python
def on_before_save(fig, ax, context):
    if context.fold_kind is not None and context.fold_layout == "subplot":
        add_textbox(ax, context.fold_label, loc="lower right")
```

Axis synchronisation happens **before** the hook, so a hook that pins its own limits still wins.

### Zooming on part of the x axis

A polar over −4…20° shows the whole story and none of the detail: the stall, where two
turbulence models actually disagree, is ten pixels tall. Declare a **`zoom`** on the sweep
entry and every figure drawn against that sweep gets a magnified view of the range — as an
**extra figure** written beside it, as an **inset** drawn on it, or both.

```python
sweep_dict = {
    "alpha": {
        "col_name": "alpha", "symbol": r"$\alpha$", "unit": "°",
        "zoom": [
            {"xlim": (10, 16), "mode": "both", "name": "decrochage"},   # inset + extra figure
            {"xlim": (-1, 1),  "mode": "inset"},                        # inset only
        ],
    },
}
```

| Inset on the full figure (`mode="inset"`) | Extra figure (`mode="figure"`) |
|:---:|:---:|
| ![zoom inset](00_DOC/FIGURES/37_batch_zoom_inset.png) | ![zoom figure](00_DOC/FIGURES/38_batch_zoom_figure.png) |

```
ALPHA_POLAR/
├── CN_vs_alpha.svg                    ← full view, with the insets
└── CN_vs_alpha_ZOOM_decrochage.svg    ← the extra figure, right beside it
```

**Forms accepted.** A bare pair is one zoom with the defaults; a dict or a `ZoomSpec` sets
options; a list holds several. `x_axis_dict` accepts the same key.

```python
"zoom": (10, 16)                                    # one zoom, mode="figure"
"zoom": {"xlim": (10, 16), "mode": "inset"}
"zoom": ZoomSpec(xlim=(10, 16), mode="both", label="Décrochage")
"zoom": [(10, 16), {"xlim": (-1, 1), "mode": "inset"}]
```

| Option | Default | Meaning |
|:---|:---|:---|
| `xlim` | — | `(xmin, xmax)`, in data units. The only required key. |
| `mode` | `"figure"` | `"figure"` (extra file), `"inset"` (on the full figure) or `"both"`. The default never changes the figures you already had. |
| `ylim` | fitted | `(ymin, ymax)` to pin; by default fitted to every curve **inside** `xlim` — values interpolated at the bounds included, so a range between two samples still gets the right height. |
| `margin` | `0.05` | fraction of the fitted y span added above and below. |
| `name` | the bounds | file suffix: `<Y>_vs_<X>_ZOOM_<name>` (`ZOOM_10_16` by default). |
| `label` | `"Zoom ×k"` | the annotation saying it is a zoom: the inset's title, and the bracketed end of the extra figure's title. *k* = data span / zoomed span. `""` writes nothing. |
| `loc` | `"auto"` | inset position: `"auto"`, one of the eight Matplotlib names (`"upper left"`, `"lower center"`, …), or bounds `(x0, y0, w, h)` in axes fraction. |
| `size` | `(0.4, 0.4)` | inset box, in axes fraction. |
| `connectors` | `True` | lines from the magnified region to the inset (the rectangle around the region is always drawn). |

**How `loc="auto"` places an inset.** It is measured, not guessed. The inset's *whole
footprint* — box, tick labels and title — is tried on a 5 × 5 grid of positions inside the
axes, and each position is charged for the samples of drawn data it would cover (lines are
resampled finely, so a segment crossing the box counts even when no marker falls in it).
Covering the region it magnifies, *another* inset's region, another inset, or a legend
pinned at a fixed spot is forbidden while any free spot exists. Several insets are placed
**jointly** rather than one after the other — a first inset greedily taking the best corner
can leave the second nowhere but on top of the first one's region. When nothing is free at
the declared size, 85 % and 70 % are tried before settling for the least-covered spot, with
corners preferred on ties. The legend is then told where the insets are (an invisible
rectangle on the axes, `gid="cfd_plot_zoom_reserve"`), so `loc="best"` steers around them.
On a figure crowded edge to edge, no spot is free: pin `loc` yourself, or use
`mode="figure"`.

**What the inset shows.** Everything drawn on the axes in data coordinates when it is
added — the batch curves, and whatever `on_before_save` drew (a dispersion band, a reference
curve, a second line). Insets are added **after** the hook for exactly that reason, so they
magnify the figure as it ships; the placement avoids the hook's artists too. Decorations in
axes coordinates (`axhline`, text boxes) are not copied. The parent's limits are frozen once
an inset is placed, since a later autoscale would slide the data out from under it.

**What the extra figure is.** The same figure as its parent — same curves, legend, hook —
with the x limits set to the range and the y limits fitted. The hook sees `context.zoom` (the
`ZoomSpec`, `None` on every other figure), and the limits are already the zoom's when it runs,
so a hook that pins its own still has the last word.

**In the rest of the pipeline.** `dry_run` lists the extra files; `verbose=True` prints a
`Zoom` line with the count of extra figures and insets; the file report names each zoom;
`n_jobs` renders them in the pool (a `ZoomSpec` pickles); `pdf_report` puts each extra figure
right after its parent. Folded sheets and `batch_compare_flight_points` ignore the key — a fold
gathers full figures, never their zooms.

A zoom whose range holds no point of a figure (a mistyped bound, a flight point the range does
not reach) gets **no** extra file and no inset there, and is named in one `RuntimeWarning`
rather than written as an empty frame. Errors in the declaration name the sweep they come
from — `sweep_dict['alpha']['zoom'][1]: zoom xlim must be increasing, got (16.0, 10.0).` —
and two zooms that would write the same file are refused.

Outside `batch_plot`, the inset machinery works on any axes:

```python
from cfd_plot import ZoomSpec
from cfd_plot.zoom import add_zoom_insets

fig, ax = plt.subplots()
ax.plot(alpha, cn_kw, "o-", label="KW")
ax.legend()
add_zoom_insets(ax, [ZoomSpec(xlim=(10, 16), mode="inset")])   # → [(inset_ax, footprint)]
```

### Hooks

Two escape hatches keep the batch generic while letting you special-case individual figures.

**`include_curve(source_key, flight_point, x_key, y_key, fixed_sweeps) -> bool`** — return
`False` to omit one source from one figure:

```python
def include_curve(source_key, flight_point, x_key, y_key, fixed_sweeps):
    """Drop the experimental reference from axial-force polars."""
    return not (y_key == "CA" and source_key == "EXP")
```

**`on_before_save(fig, ax, context)`** — last call before writing, for extra artists or
axes-level tweaks. `context` is a `BatchPlotContext` with:

| Field | Meaning |
|:---|:---|
| `flight_point` | `dict` of the current flight-point values |
| `fixed_sweeps` | the sweeps pinned for this figure |
| `sweep_key`, `y_key` | current X and Y keys — **stable API, prefer these** |
| `x_spec`, `y_spec` | the matching dict entries |
| `polar_prefix` | top-level directory name |
| `output_path` | where the figure is about to be written |
| `compare_name` | set only in `batch_compare_flight_points` |
| `panel_index` | which panel this call is for, on compare figures and folded sheets |
| `fold_kind`, `fold_layout`, `fold_label` | set only on a [folded sheet](#folding-bonus-sheets-that-gather-siblings) |
| `zoom` | the `ZoomSpec`, set only on a [zoom's extra figure](#zooming-on-part-of-the-x-axis) |

```python
def on_before_save(fig, ax, context):
    if context.y_key == "CN":
        add_reference_lines(ax, hlines=[0.0])
    if context.flight_point.get("Mach", 0) > 0.8:
        add_textbox(ax, "transonic", loc="lower right")
```

Branch on `context.sweep_key` / `context.y_key`, not on `polar_prefix` — the keys are the
stable contract, the prefix is a path convenience.

**Several hooks** — pass a list (or a tuple) and they run in order on every figure, each seeing
the axes as the previous one left them. One concern per function, and whatever must have the
last word on the limits goes last:

```python
batch_plot(
    ...,
    on_before_save=[
        hook_dispersion_tableau(df_disperse),     # the band, from cfd-dispersion
        reference_lines,                          # CN = 0
        stamp_transonic,                          # a box, past M 0.8
    ],
)
```

The chain (`cfd_plot.HookChain`) pickles whenever its hooks do, so module-level functions keep
`n_jobs` on the pool; one `lambda` in the list costs it, exactly as a lone one would, with the
same warning. An empty list means no hook.

**A useful hook: declassified variants in a batch.** `batch_plot` has no `declassify=` of its
own — it calls `save_figure` with `formats=` only. But the hook receives the finished figure
and `context.output_path`, which is all [`save_figure(..., declassify=...)`](#declassified-variants)
needs:

```python
from dataclasses import dataclass
from cfd_plot import batch_plot, save_figure


@dataclass(frozen=True)  # module-level class, not a lambda: pickles, so n_jobs stays on the pool
class HookDeclassifie:
    axes: str = "both"           # "x" | "y" | "both"
    formats: tuple = ("svg",)    # same formats as batch_plot
    label: str = "DECLASSIFIE"

    def __call__(self, fig, ax, context):
        save_figure(fig, context.output_path, formats=self.formats,
                    declassify=self.axes, declassify_label=self.label)


batch_plot(
    ...,
    formats=("svg",),
    on_before_save=[
        reference_lines,                       # everything that draws comes first…
        HookDeclassifie(axes="y"),             # …the snapshot goes last
    ],
)
# → ALPHA_POLAR/M_0.8/CN_vs_alpha.svg  and  ALPHA_POLAR/M_0.8/CN_vs_alpha_declass_y.svg
```

Know what you are buying:

- **Put it last** in the list — it writes the figure as it stands, so anything a later hook adds
  would be missing from the declassified copy.
- `save_figure` writes the normal file too, and `batch_plot` then rewrites it, identically: the
  normal export is paid twice.
- The `_declass_*` files are invisible to the batch: not in the returned list, the `report=`
  table, the `dry_run` listing or the `pdf_report`.
- On [folded sheets](#folding-bonus-sheets-that-gather-siblings) and compare figures the hook
  runs **once per panel** with the same `output_path`, and before the sheet's final layout pass —
  skip them (`if context.panel_index is not None: return`) unless an approximate copy will do.

### Path helpers

Available if you need to reproduce the naming outside a batch run: `build_output_path`,
`build_compare_output_path`, `format_axis_label`, `format_axis_title_label`,
`format_flight_point_title_suffix`, `format_plot_title`, `iter_flight_points`,
`iter_fixed_sweep_combinations`, `varying_flight_keys`. `FOLD_Y_STEM` is the filename stem a
`kind="y"` fold uses, if you need to find those sheets again.

### End-to-end example

```bash
cd tools/cfd-plot
python3 tests/E2E_MULTIPLE_PLOTTING/run_batch_plot.py
python3 tests/E2E_MULTIPLE_PLOTTING/run_batch_plot.py --dry-run --verbose
python3 tests/E2E_MULTIPLE_PLOTTING/run_batch_plot.py --n-jobs -1
python3 tests/E2E_MULTIPLE_PLOTTING/run_batch_plot.py --demo-hooks
python3 tests/E2E_MULTIPLE_PLOTTING/run_batch_plot.py --clean --fold y context
python3 tests/E2E_MULTIPLE_PLOTTING/run_batch_plot.py --fold context-overlay --fold-over Altitude_m
```

The CSV fixtures (`kw.csv`, `sa.csv`, `exp.csv`) show the expected column layout.

---

## 16. Animations (GIF / MP4)

![reveal](00_DOC/FIGURES/21_animation_reveal.gif)

```python
from cfd_plot import animate_sweep

animate_sweep(alpha, cn, "polar.gif", reveal=True,
              xlabel=r"$\alpha$ (°)", ylabel=r"$C_N$ (-)")
```

### Why not `FuncAnimation` + `PillowWriter`?

Because the result shakes and boils, for four reasons that are not obvious until you
watch one:

| Symptom | Cause |
|:---|:---|
| Colours flicker frame to frame | the stock writers pick a **fresh 256-colour palette per frame** |
| The whole image jitters | `savefig.bbox: tight` — set by all three profiles — re-crops the figure to its ink on every save |
| The axes jump | `constrained_layout` re-solves the layout whenever a title or tick label changes width |
| The final state flashes past | no hold on the last frame; it gets one frame time, then the loop restarts |

`cfd_plot.anim` pins all four: one palette for the whole sequence, an `rc_context` that
switches tight cropping off for real, a layout frozen after the first frame, and a
`hold_last` in every preset. It never touches the global Matplotlib backend, so
animating from Spyder or Jupyter leaves your interactive session alone.

> Note: `savefig(bbox_inches=None)` does **not** disable tight cropping — `None` means
> "use the rcParam". Overriding the rcParam is the only way.

### Three layers

| Layer | Use when |
|:---|:---|
| `animate_sweep(...)` | one curve revealed, or one curve per frame |
| `animate(fig, ...)` | you own the loop — multi-panel, irregular data, anything else |
| `frames_to_gif` / `frames_to_mp4` | you already have images (ParaView, an earlier run) |

### Sweeping a family of curves

![sweep](00_DOC/FIGURES/21b_animation_sweep.gif)

```python
animate_sweep(
    alpha, cn_per_mach, "sweep.gif",
    labels=[f"M = {m:.2f}" for m in mach],
    keep_previous=True,     # leave a faded trail
    boomerang=True,         # play back down instead of snapping to the start
)
```

`reveal` mode walks the *points* of a curve; sweep mode walks the *curves*. It is
inferred from the shape of `y` (1-D reveals, 2-D sweeps) and can be forced either way.
Labels follow the mode: in reveal mode they are legend entries (one per curve), in sweep
mode they name the frame and go to the title.

Axes are locked to the full dataset before the first frame. This is not cosmetic — a
revealed curve under per-frame autoscaling appears to *shrink* as it grows, and a swept
family appears to breathe. Pass `lock_axes=False` only if you set the limits yourself.

### Writing the loop yourself

```python
fig, (ax_conv, ax_polar) = new_figure(1, 2, figsize=(11.5, 4.6))
line_res = plot_line(ax_conv,  [], [], marker="")
line_pol = plot_line(ax_polar, [], [], marker="")
ax_conv.set(xlim=(1, n), ylim=(1e-6, 3), yscale="log")   # lock *before* capturing
ax_polar.set(xlim=(-4, 16), ylim=(-0.5, 3))

with animate(fig, "run.gif", preset="slides") as anim:
    for path in sorted(Path("runs").glob("iter_*.csv")):
        df = pd.read_csv(path)
        if df["residual"].iloc[-1] > 1e3:
            continue                                  # skip a diverged step
        line_res.set_data(df.iteration, df.residual)
        line_pol.set_data(df.alpha, df.CN)
        set_suptitle(fig, path.stem)
        anim.capture(hold=1.0 if converged else 0.0)  # linger on the moment

print(anim.result)   # run.gif — 140 frames at 20 fps (7.0 s), 1280x512 px, 167 kB
```

`capture(hold=...)` and `hold_first`/`hold_last` are expressed by *repeating* a frame,
not by per-frame delays: a repeated identical frame costs almost nothing in either
container, and variable delays are where GIF writers disagree with each other and with
browsers. (ffmpeg keeps the repeats; Pillow merges them into one longer delay. Same
playback time — do not assert on GIF frame count.) `animate_frames(fig, update, n, path)`
is the callback form for when every frame really is a pure function of an index.

### Presets

| Preset | Width | fps | Colours | Hold | For |
|:---|---:|---:|---:|---:|:---|
| `slides` *(default)* | 1280 | 20 | 256 | 1.0 s | projected, or pasted into PowerPoint |
| `readme` | 800 | 10 | 128 | 1.0 s | inline in a README or chat (GitHub stops rendering past ~10 MB) |
| `report` | 1600 | 25 | 256 | 1.5 s | written reports, high-DPI screens |

Every field is individually overridable (`fps=`, `width_px=`, `max_colors=`, `dither=`,
`hold_last=`), or pass your own `AnimPreset`. Sizing comes from `width_px`, **not** from
the profile DPI — `slides.mplstyle` asks for 600 dpi, which on its 12-inch figure would
be a 7200 px animation.

The shipped frame rates all divide 100 on purpose: GIF stores its delay in
centiseconds, so 15 fps is silently rounded to 70 ms (≈14.3 fps) by every viewer.

### Formats and encoders

```python
animate_sweep(alpha, cn, "polar", formats=("gif", "mp4"))   # one render, two files
```

GIF encoding uses **ffmpeg** when it is installed (two-pass `palettegen`/`paletteuse`)
and falls back to a pure-Pillow global-palette encoder when it is not — same stability,
larger files. MP4 requires ffmpeg and raises a message saying so. ffmpeg is looked up in
`$CFD_PLOT_FFMPEG` (a path or a command name), then on `PATH`, then in the
`imageio-ffmpeg` wheel when that package is installed — an air-gapped workstation rarely
has a system ffmpeg, but a wheel carrying one is easy to bring along
(`ffmpeg_executable()` says which one won). Use MP4 for
colour-mapped fields, where GIF must dither a continuous colormap into 256 entries and
the dither noise defeats its own compression; on line plots the two are comparable.

### Escape hatches

| Need | Knob |
|:---|:---|
| Decorate the axes yourself | `ax=` — nothing on it is overwritten but the limits |
| Change something per frame | `on_frame=lambda i, ax: ...`, run just before each capture |
| Keep the figure afterwards | `close_fig=False` → `result.fig`, `result.axes` |
| Keep the PNG frames | `keep_frames="dir/"` — re-encode later without re-rendering |
| See progress on a long run | `progress=True` (quiet when the output is not a terminal) |
| A file-size table | `report=True`, or `result.report()` |

A runnable walkthrough of all six lives in
[`01_EXEMPLE/demo_animation.py`](01_EXEMPLE/demo_animation.py).

### Long MP4s are streamed

When MP4 is the only format, frames go straight from Agg to ffmpeg's standard input as
raw RGBA (`Mp4Stream`) instead of being written as PNGs and encoded at the end — the
same video through the same filter, without a zlib round-trip per frame, which is most of
the time on a 1 800-frame video. GIF (one palette for the whole sequence), `boomerang`
(plays it twice) and `keep_frames` need the full sequence and keep the file path;
`stream=False` forces it, `stream=True` raises if it cannot stream. `result.backend` is
then `"ffmpeg-stream"`.

### Animating in time: trajectories, 2-D or 3-D

`animate_sweep` walks *indices*. A physical process is animated by *time*: frame *k*
shows the state at `t0 + k·speed/fps`, interpolated, whatever the sampling — a trajectory
sampled every millisecond during the burn and every 100 ms in coast would otherwise race
through one and crawl through the other.

```python
from cfd_plot import animate_path

animate_path(t, x, y, z, "flight.mp4",
             events={"burnout": 4.0, "apogee": 40.6}, event_hold=1.0,   # markers + legend, pause
             duration=20, equal=True,                                   # 20 s of video, true proportions
             view=(20, -60), orbit=40,                                  # 3-D view turning 40° overall
             xlabel="x (m)", ylabel="y (m)", zlabel="z (m)", profile="paper")
```

Without `z` it is a 2-D path on ordinary axes. The building blocks are public, for when
the figure is yours (a rocket mesh flying along, a side panel):

| Piece | Does |
|:---|:---|
| `timeline(t0, t1, fps=, duration= \| speed=, holds={t: s})` | instant (and hold) of every frame; a held instant is inserted **exactly**, never snapped to the nearest frame |
| `PathReveal(ax, t, x, y[, z], trail=)` | faint ghost of the whole path, the trail flown so far (or the last `trail` seconds), an interpolated head; `update(t)` |
| `lock_limits(ax, mins, maxs, equal=)` | fixed limits — locked *after* the artists exist, since a 3-D `plot` of one point autoscales to a degenerate box |

### 3-D axes for a paper

The style profiles are written for 2-D axes, and three of their choices go wrong in 3-D:
`xtick.minor.visible` draws a grid line per *minor* tick on every pane (the panes turn
grey), a box in true proportion gets as many ticks on its short side as on its long one
(the labels collide), and the default panes are tinted. Matplotlib also draws any 3-D box
inside a **square**, so a tall box is either cut or lost in white, and
`bbox_inches="tight"` cannot help — a 3-D axes reports its whole square as its extent.

```python
from cfd_plot import bbox3d, fit_box3d, tidy_axes3d, true_proportions

true_proportions(ax, mins, maxs)          # limits + box aspect from the spans: nothing stretched
tidy_axes3d(ax, nbins=8)                  # no minor ticks, white panes, ticks ∝ side length
fit_box3d(ax, width=8 / 2.54)             # fill the square; projected box exactly 8 cm wide
fig.savefig("box.pdf", bbox_inches=bbox3d(fig))   # crop to box + tick/axis labels + legends + texts
```

`fit_box3d(ax)` without `width` only adjusts the zoom — for a video frame, whose size is
imposed. `bbox3d` ignores the labels of ticks outside the view, which a 3-D axis leaves at
stale, sometimes astronomical positions.

---

## 17. Panel labels and palettes

Two things every publication figure needs, and neither of which the style
profiles can do for you.

### `panel_labels`

```python
from cfd_plot import new_figure, panel_labels, plot_line

fig, axes = new_figure(2, 2)
# ... plot into each panel ...
panel_labels(axes)                       # (a) (b) (c) (d), reading order
panel_labels(axes, fmt="{}.")            # a.  b.  c.  d.
panel_labels(axes, loc="upper right", outside=True)
```

![panel labels](00_DOC/FIGURES/22_panel_labels.png)

Labels are placed in **axes coordinates**, so they survive a limit change, a
shared axis, or a constrained-layout reflow. A 2-D array from `new_figure(2, 2)`
is flattened row-major — reading order. Panels that are not visible are skipped:
`plt.subplots` on an over-large grid leaves blank axes behind, and labelling
those would shift every subsequent letter onto the wrong panel.

Past 26 panels the default labels continue `aa`, `ab`, … rather than repeating.

### Palettes

Matplotlib's default `tab10` is fine on screen and poor everywhere else: two of
its ten colours are indistinguishable to a red-green deficiency, and the whole
cycle collapses when the paper is printed in black and white.

```python
from cfd_plot import palette_colors, palette_context, set_palette

with palette_context("okabe_ito"):        # global, restored on exit
    ...

set_palette("grayscale", ax=ax)           # scoped to one Axes — prefer this
colors = palette_colors("tol_bright", 5)  # assign by hand; cycles past the end
```

![palettes](00_DOC/FIGURES/23_palettes.png)

| Palette | Colours | For |
|:---|:--|:---|
| `okabe_ito` | 8 | The default recommendation — designed for all three common forms of colour blindness. Black first, so a single-series figure comes out black. |
| `tol_bright` | 7 | Paul Tol's bright qualitative scheme. |
| `tol_muted` | 9 | Tol's muted scheme; the trailing pale grey is his designated "bad data" colour. |
| `grayscale` | 6 | Print, and checking that a figure still reads with the colour gone. Spaced evenly in *luminance*, not in RGB. |
| `tab10` | 10 | Matplotlib's default, for when you deliberately want it. |

`set_palette(ax=...)` and `palette_context` exist because `set_palette()` on its
own mutates global rcParams permanently — occasionally what you want in a
notebook, almost never what you want in a script that also draws other figures.

---

## 18. PDF reports and contact sheets

A parametric study writes hundreds of figures into a nested tree. These two turn
that pile into something you can read, and hand to someone else.

### The short version

```python
from cfd_plot import batch_plot

batch_plot(..., output_base="figures/", pdf_report="ETUDE.pdf")
```

Cover page, table of contents, one divider per polar, one page per figure, page
numbers, and a clickable outline. The figures go in as **vector**.

![pdf report](00_DOC/FIGURES/25_pdf_report.png)

`formats=()` alongside it means *the report is the deliverable* — no loose figure
files at all.

### Why it is built during the run

Matplotlib has no vector-to-vector import: it cannot place an existing SVG or
PDF onto a page. A report assembled afterwards from the files on disk is
therefore necessarily **raster**. Building it while the figures are still open
keeps them vector, which is why `pdf_report=` is a `batch_plot` argument rather
than a post-processing step.

The cost is that rendering becomes sequential — `PdfPages` cannot cross a
process boundary — so `n_jobs` is forced to 1, with a warning. For a study whose
figures are ordinary line plots this is rarely the bottleneck. If it is, run the
batch in parallel with `formats=("png",)` and assemble afterwards:

```python
from cfd_plot import pdf_report
written = batch_plot(..., formats=("png",), n_jobs=-1)
pdf_report(written, "ETUDE.pdf", title="Etude")   # raster, but parallel
```

Memory is not a concern either way: the page plan — and therefore every table of
contents page number — is computed from the figure *labels* before anything is
drawn, so figures stream into the document one at a time.

### Building a report by hand

```python
from cfd_plot import ReportSection, pdf_report

pdf_report(
    [
        ReportSection("ALPHA_POLAR", [fig_a, fig_b]),
        ReportSection("BETA_POLAR", [fig_c]),
    ],
    "etude.pdf",
    title="Etude X",
    subtitle="k-omega vs SA vs essais",
    summary=[("Figures", "3"), ("Sources", "CFD, essais")],
)
```

Items are live `Figure` objects, paths to **raster** images, or nested
`ReportSection`s. Sections nest arbitrarily; `divider_depth` controls how deep a
section gets its own divider page (default: top level only — otherwise a
200-figure report is half divider pages), and `toc_depth` how deep the contents
list goes. Figures are listed by their `fig.set_label(...)`.

A figure you pass in is **not** closed and **not** permanently resized: a report
must not be a side effect that reshapes the figures it was handed.

### Options

| Argument | Default | Notes |
|:---|:--|:---|
| `page_size`, `landscape` | `"a4"`, `True` | `PAGE_SIZES` has A3/A4/A5/letter/legal. `page_size=None` keeps each figure's own size, giving mixed page sizes. |
| `n_up` | `None` | `(rows, cols)` to put several figures on a page. Figures are **rasterised** in this mode — compositing them is not otherwise possible. |
| `toc`, `toc_depth` | `True`, `1` | |
| `divider_depth` | `0` | |
| `footer` | `True` | `page n / N`, or a callable `(number, total) -> str`. |
| `metadata` | `None` | PDF document metadata. `title` fills `Title`. |
| `bookmarks` | `True` | Needs `pypdf`; see below. |

### The outline is optional

Matplotlib cannot write a PDF outline, so the clickable bookmark tree needs
[`pypdf`](https://pypi.org/project/pypdf/):

```bash
pip install 'cfd-plot[pdf]'
```

Without it the report is written **identically**, minus the outline, after one
`logging.info`. Nothing raises, and nothing is lost but navigation.

### Contact sheets

For triage rather than delivery: everything at once, so you can spot the one
that went wrong and go open it full size.

```python
from cfd_plot import contact_sheet

contact_sheet(pngs, "sheet.pdf", rows=4, cols=3, title="Study")
contact_sheet(pngs, "sheet.png", rows=2, cols=3)   # one PNG per page
```

![contact sheet](00_DOC/FIGURES/24_contact_sheet.png)

Each image is fitted to its own aspect ratio inside its cell and the axes sized
to match, rather than letterboxed inside a fixed cell — letterboxing leaves grey
margins that make a regular grid look ragged, and it is what the obvious
implementation gives you.

**Contact sheets read rasters, not SVG.** `batch_plot` writes SVG by default, so
export PNG as well (`formats=("svg", "png")`) or use `pdf_report=` instead. The
error message says so, because it is the first mistake everyone makes.


---

## 19. Domain regions

A sweep is rarely one regime. A Mach sweep goes subsonic, transonic, supersonic; a polar goes
attached, buffet, stalled. The model usually says so already, as an integer column sampled at
the same points as the curve — `iDomain`, `regime`, `flag`. `plot_domains` turns that column
into a light tint behind each region with its **name** written above it.

![domain regions](00_DOC/FIGURES/31_domains.png)

```python
from cfd_plot import plot_domains

plot_line(ax, mach, cn, label=r"$C_N$")
plot_domains(ax, mach, idomain, domains={
    0: "Subsonic",
    1: {"name": "Transonic", "color": "#D55E00"},
    2: "Supersonic",
})
```

`domains` maps a value to a name, to a dict (`name`, `color`, `hatch`, `alpha`), or to a
`Domain(...)`. It is optional: a value with no entry is named after itself and coloured from
the palette. Draw the curves **first** — the regions are sized from `x`.

### How the column is read

Consecutive points sharing a value form one region, so a value that comes back later gets a
*second* region rather than one stretched over the gap:

```python
domain_segments([0, 1, 2, 3], [0, 1, 1, 0])
# [(0, 0.0, 0.5), (1, 0.5, 2.5), (0, 2.5, 3.0)]
```

Three details that are decisions, not accidents:

- **The cut is halfway between the two samples that disagree.** The model only says the switch
  happened *between* them, and the midpoint is the only unbiased reading of that. Use
  `boundary="left"` or `"right"` to snap it to a sample instead.
- **Points are sorted by x first.** Solver output is not always monotonic, and unsorted input
  would produce regions that overlap each other.
- **A missing domain (`NaN`, `None`) breaks the run and is left blank.** Shading through a hole
  would claim a region the model never gave. A point with no `x` is simply dropped — it cannot
  be placed, and it says nothing about its neighbours.

### Ways to delimit, from lightest to heaviest

The default — a `0.12` fill plus a name above each region — is the quietest thing that still
reads at a glance. The alternatives exist because the right answer depends on how busy the
figure already is:

![ways to delimit domain regions](00_DOC/FIGURES/32_domains_variants.png)

| Option | What it gives | When |
|:---|:---|:---|
| *(default)* | Tint + name above the frame | The general case |
| `alternate=True` | Tints every *other* region | A dense curve, or several overlapping ones — half the figure stays white |
| `lines=True` | A rule at each boundary | When *where* it changes matters more than *which* region it is; pass a dict to restyle |
| `fill=False, lines=True` | Boundaries only | Black-and-white printing, or a figure already carrying colour |
| `Domain(hatch="//")` | Hatching, drawn in the domain colour | The other black-and-white answer; survives a photocopier |
| `legend=True` | Names in the legend | Narrow regions, long names, small panels |
| `label_box=True` | Each name on a coloured chip | Reads as a ribbon above the axes, and ties a name to a pale tint |
| `label_loc="inside"` | Names under the top spine | When the header is already busy (a subtitle, a two-line suptitle) |

`label_loc="top"` (the default) writes the names just above the frame **and pushes the axes
title up** to make room — once per axes, no matter how many times you call it. `"inside"`,
`"bottom"` and `"none"` never touch the title. The room is remembered on the axes, so a title
set *afterwards* through `set_title` still clears the names (`ax.set_title` resets its own
pad on every call and cannot be told).

### Names that would collide

Narrow regions have names as long as wide ones, and two names over three narrow regions land
on each other. The names are **measured**, and the ones that would touch move up to a second
row — a third if it takes one — each with a thin leader down to the band it names:

![crowded domain names](00_DOC/FIGURES/32b_domains_crowded.png)

The widest regions keep the first row: their names sit right above them, and it is the narrow
ones that climb. The rows are offsets in *points*, so they stay the same distance apart
whatever the figure size, and the leader is an annotation pinned the same way — it keeps its
length whatever the layout engine does to the axes afterwards.

| `label_overlap=` | What happens |
|:---|:---|
| `"stagger"` *(default)* | Colliding names climb to a further row, with a leader |
| `"hide"` | One row only: what does not fit beside the wider regions' names is dropped |
| `"ignore"` | Every name in one row, where it falls — the old behaviour |

Names are measured before the layout engine has settled the axes, which only ever makes them
narrower; a 12 % margin covers what `constrained_layout` typically takes for the tick labels,
so a name that fits now still fits later. On a backend that cannot render off-screen nothing
is measured and nothing moves.

### The rest of the arguments

```python
plot_domains(
    ax, x, domain, *,
    domains=None,            # {value: name | dict | Domain}
    palette="okabe_ito",     # colours for values without an explicit one
    alpha=0.12,              # fill opacity — context, never competing with the curve
    fill=True, alternate=False, lines=False,
    labels=True, label_loc="top", label_rotation=0.0, label_box=False,
    label_kwargs=None,       # forwarded to ax.text (fontsize, color, …)
    label_overlap="stagger", # "hide" | "ignore" — see above
    min_label_width=0.01,    # fraction of the x range below which a name is dropped
    legend=False,
    boundary="midpoint",     # "left" | "right"
    extend="data",           # "axes" → run the outer regions out to the axis limits
    zorder=0.0,
    **kwargs,                # forwarded to ax.axvspan
) -> list[DomainSpan]
```

- **`min_label_width`** is only a noise filter now that colliding names are staggered: a
  region one sample wide in a column that flickers is not a regime anybody wants named. Set
  it to `0.0` to name them all, or `legend=True` to name the narrow ones somewhere they fit.
- **`extend="axes"`** removes the white slivers at the left and right edges (Matplotlib's
  autoscale margin sits outside the data). It reads the limits at call time, so call it last.
- **The returned `DomainSpan`s** carry `value`, `name`, `start`, `end`, `width`, `color`,
  `alpha`, and the `patch` / `text` artists — everything needed to keep tweaking.

### Colour stability across figures

Region colours are picked from the palette by the domain *value* when it is a non-negative
integer, not by order of appearance: `iDomain = 2` is the third palette colour whether or not
domains 0 and 1 occur in this particular sweep. A flight point that never leaves the transonic
range therefore keeps the colours of the one next to it — which is the whole point of a set of
figures meant to be compared. Pin them explicitly in `domains` when that is not enough.

With the default `okabe_ito` palette, domain `0` comes out neutral grey (its first colour is
black, faded to 12 %), which usually suits the baseline regime.

### In a batch

`plot_domains` is an ordinary axes helper, so in `batch_plot` it belongs in `on_before_save`.
Make the hook a **module-level** function or class — `batch_plot` silently drops to
`n_jobs=1` when its hook cannot be pickled:

```python
class DomainBands:
    """Shade the regime regions of whichever flight point is being drawn."""

    def __init__(self, df, *, column="iDomain", domains=None):
        self.df, self.column, self.domains = df, column, domains

    def __call__(self, fig, ax, context):
        sub = self.df
        for key, value in {**context.flight_point, **context.fixed_sweeps}.items():
            sub = sub[sub[key] == value]
        x_col = context.x_spec["col_name"]
        sub = sub.sort_values(x_col)
        plot_domains(ax, sub[x_col], sub[self.column], domains=self.domains)


batch_plot(..., on_before_save=DomainBands(df, domains={0: "Subsonic", 1: "Transonic"}))
```

---

## 20. Cartographies

`batch_plot` answers "how does `CN` vary with alpha?", one curve at a time. Past two sweeps
that stops scaling: on a Mach × alpha × altitude study it writes **252 curve figures**, and the
shape of `CN(Mach, alpha)` is spread across all of them. `batch_carto` puts that shape on one
sheet — **60 maps** for the same study — with one panel per configuration.

![cartography](00_DOC/FIGURES/33_batch_carto.png)

```python
from cfd_plot import batch_carto

batch_carto(
    configuration_dict=configuration_dict,   # one panel per source
    y_axis_dict=y_axis_dict,                 # one figure per quantity
    sweep_dict=sweep_dict,                   # one figure per PAIR of sweeps
    flight_point_dict=flight_point_dict,
    output_base="FIGURE",
)
```

The four dictionaries are `batch_plot`'s, read the same way — `sweep_dict` just needs **two**
entries or more. Each panel is `plot_contourf` + `plot_contour` in black + `ax.clabel`. With
exactly two configurations, `delta=True` adds a third panel with their difference.

### The tree it writes

Three sweeps make three pairs, and every sweep outside the pair is pinned as a directory
level, exactly as `batch_plot` pins it. With `alpha` (9), `Mach` (3), `Altitude_m` (3) as
sweeps, `beta` (2) as a flight point, and two quantities:

```
FIGURE/
├── ALPHA_MACH_CARTO/          # alpha × Mach, altitude pinned
│   ├── BETA_0/
│   │   ├── Z_5000/
│   │   │   ├── CN_vs_alpha_Mach.svg
│   │   │   └── CA_vs_alpha_Mach.svg
│   │   ├── Z_8000/  …
│   │   └── Z_10000/ …
│   └── BETA_2/ …                       12 figures
├── ALPHA_Z_CARTO/             # alpha × altitude, Mach pinned
│   └── BETA_{0,2}/M_{0.7,0.8,0.85}/    12 figures
└── MACH_Z_CARTO/              # Mach × altitude, alpha pinned
    └── BETA_{0,2}/ALPHA_{0…8}/         36 figures
```

`pairs=[("alpha", "Mach")]` restricts the run to the maps you want — the first key goes on the
horizontal axis. The default is every combination, in `sweep_dict` order.

### Reading a map honestly

Panels of the same quantity share their colour scale by default: the level *values* are
computed once from the combined range of every panel and handed to all of them, so a band
means the same thing left and right and one colorbar describes them all. Independently
levelled panels would make two different fields look alike, which is the one thing a
side-by-side map exists to rule out.

That is also why the panels must then agree on `cmap` and on an explicit `levels` array. A
single colorbar cannot describe two colormaps, so disagreeing sources raise rather than
produce a figure whose colorbar is wrong for half of it:

```
ValueError: cartography CN_vs_alpha_Mach: panels disagree on the colour scale
(['CFD'] → cmap='viridis', levels=11 vs ['MODEL'] → cmap='magma', levels=11). One
colorbar cannot describe two of them — make the 'CARTO' entries agree on 'cmap' and
'levels', or pass shared_scale=False to give each panel its own scale and colorbar.
```

`shared_scale=False` is the way out: each panel then gets its own scale *and* its own
colorbar, and anything goes.

### The `CARTO` sub-dict

Defaults come from `carto=` (a `CartoSpec`, or a plain dict of the same keys). A `"CARTO"`
sub-dict overrides them — on a `y_axis_dict` entry (the quantity: its colormap, its levels)
and then on a `configuration_dict` entry (that source's panel):

```python
y_axis_dict = {
    "CN": {"col_name": "CN", "symbol": r"$C_N$", "unit": "-", "y_save_name": "CN",
           "CARTO": {"cmap": "RdYlBu_r", "levels": 21, "line_levels": 7}},
}
configuration_dict = {
    "CFD":   {"label": "CFD", "df": df_cfd},
    "MODEL": {"label": "Engineering model", "df": df_model,
              "CARTO": {"line_color": "0.25", "clabel": False}},
}
```

![cartography with CARTO overrides](00_DOC/FIGURES/34_batch_carto_tuned.png)

That is the figure above, redrawn by the `y_axis_dict` override alone: 21 filled bands for a
smooth gradient, but only 7 labelled iso-lines, which is what makes it readable. `"CARTO"` is
metadata like `df` or `label` — it never reaches `plot_line`, so **the same
`configuration_dict` drives `batch_plot` and `batch_carto` unchanged**.

| Key | Default | What it does |
|:---|:---|:---|
| `cmap` | `"viridis"` | Colormap of the filled contours |
| `levels` | `11` | Level boundaries: a count, or the explicit values. An int becomes that many evenly spaced values across the shared range — Matplotlib's own "nice round numbers" would differ per panel |
| `line_levels` | `None` | Levels of the black iso-lines. `None` reuses the fill's, so a labelled line is exactly the edge of a band. Set it lower past ~10 levels |
| `line_color` | `"black"` | Iso-line colour; `None` drops the lines entirely |
| `line_width` | `0.6` | Iso-line width |
| `line_style` | `"solid"` | Matplotlib dashes every *negative* level by default; on a signed field that halves legibility to say what the colour already says |
| `clabel` | `True` | Label the iso-lines in place (`ax.clabel`) |
| `clabel_fmt` | `"%.3g"` | Label format |
| `clabel_fontsize` | `None` | Label size (default: the style's) |
| `colorbar` | `True` | One for the figure, or one per panel without a shared scale |
| `shared_scale` | `True` | See above |
| `max_cols` | `3` | Panels per row (1–3) |
| `panel_size` | `None` | `(width, height)` of one panel in inches. The default scales the style's figure size, which is cut for a wide *curve* panel — a map usually wants to be squarer |
| `extend` | `"neither"` | Colorbar arrows: `"both"`, `"min"`, `"max"` |
| `aspect` | `None` | Axes aspect. **Not** `"equal"` — a map over (Mach, alpha) has two unrelated units, and forcing it square would squash the map to a sliver |
| `delta` | `None` | The third panel — see below. A property of the *figure*, so it goes on `carto=` or a `y_axis_dict` entry; on a source's `CARTO` it raises |
| `equilibre` | `True` | The un-trimmable zone, read from an `Equilibre` column if the table has one — see below. `False` ignores the column |
| `missing` | `True` | The unrun zone: outline + hatch. `False` leaves the blanks blank, as before |
| `panel_title` | `None` | Template or callable for a panel's heading — see below |
| `suptitle`, `subtitle` | `None` | Same, for the two heading lines of the figure |

`"level"` is accepted as an alias for `"levels"` (and `"line_level"` for `"line_levels"`); any
other unknown key raises, naming it. A typo that silently draws the default is worse than a
stop.

### The delta panel: `conf2 − conf1`

With **exactly two configurations**, `delta=` adds a third panel with the difference. The
**first** entry of `configuration_dict` is the reference, by convention, so the sign reads as
"what the second one adds":

```python
batch_carto(..., delta=True)          # conf2 − conf1, in the quantity's own unit
batch_carto(..., delta="relative")    # 100 × (conf2 − conf1) / conf1, in percent
```

A delta is a *signed* quantity around zero, and that drives every default of `DeltaSpec`:

- **A diverging colormap** (`RdBu_r`). A sequential map on a signed field hides the sign.
- **A scale symmetric about zero** — it runs `−bound … +bound`, `bound` being the largest
  absolute difference on the figure. Neutral then means "no difference"; on an asymmetric
  scale the neutral colour lands on some arbitrary non-zero value and quietly misleads
  every reader.
- **An odd number of level boundaries** (13). Even, and zero falls in the *middle* of a band,
  so a whole neighbourhood of "no difference" takes one side's colour.
- **Its own colorbar.** The field's shared bar spans the two field panels only — letting it
  stretch over the delta would suggest they share a scale.

`bound=6.0` pins the range instead of taking it from the data. Worth doing across a study: an
auto bound rescales on every sheet, which makes a small difference look like a large one.

| Key | Default | What it does |
|:---|:---|:---|
| `mode` | `"absolute"` | `"relative"` for a percentage of the reference |
| `cmap` | `"RdBu_r"` | Diverging |
| `levels` | `13` | Keep it **odd** |
| `bound` | `None` | Half-range; `None` takes the largest absolute difference |
| `line_levels`, `line_color`, `line_width`, `line_style` | `None`, `"black"`, `0.6`, `"solid"` | Iso-lines, as for the field |
| `clabel`, `clabel_fmt`, `clabel_fontsize` | `True`, signed, `None` | `"%+.3g"` or `"%+.1f%%"` by mode |
| `colorbar`, `label` | `True`, `None` | Its own bar; the label defaults to `Δ$C_N$ (-)` or `Δ$C_N$ / $C_N$ (%)` |
| `extend` | `None` | `"both"` when `bound` clips, `"neither"` otherwise |
| `grid` | `"common"` | `"exact"` subtracts cell by cell and refuses two different grids |
| `resample` | `None` | Size of the common grid: an int, or `(nx, ny)`. `None` takes 4× the finer of the two, bounded to 81…321 per axis |
| `title` | `None` | Template or callable for the panel's heading — `{other}`, `{reference}` and the figure's fields |

**Both configurations are interpolated onto one fine grid before being subtracted.** The grid
spans the sweep range they *share* — the intersection, never the union: past the last point a
table holds there is nothing to interpolate, and extending the difference there would be
inventing it. Two tables run on different steps therefore still compare, and the iso-lines of
the difference read as curves rather than as the staircase of the coarser of the two.

Interpolating and subtracting commute — bilinear interpolation is linear — so the smoothing
cannot invent a difference that the tables do not hold. What it *cannot* bridge is a hole: a
cell of the fine grid whose surrounding values include one is a hole too, which is why a
missing or un-trimmable cell comes out one coarse cell wider on the delta panel than on the
field ones. `delta={"grid": "exact"}` restores the cell-by-cell subtraction and its refusal.

Two rules the panel still enforces rather than papering over:

- **The domains must overlap.** Two configurations with no sweep range in common raise, naming
  both ranges, instead of producing an empty panel.
- **In relative mode, a zero reference is a hole, not an infinity.** `CN = 0` at `α = 0` is the
  common case; that column comes out blank rather than as an `inf` that would rescale the whole
  map. Use `mode="absolute"` there.

A flight point where only one of the two ran simply comes out without the panel — the figure is
still valid.

### Blanks that say which blank they are

![zones on a cartography](00_DOC/FIGURES/36_batch_carto_zones.png)

A white patch on a map is a question, and two very different facts produce one. On the figure
above the CFD does not **trim** past the transonic corner, and the model was never **run**
above M 1.15. Both would come out white and identical; they are outlined, hatched and named
instead.

**The un-trimmable zone reads itself.** If a configuration's table carries an `Equilibre`
column, `batch_carto` uses it without being asked: every cell reading `NON` is hatched under a
*non équilibrable* message, and its value is dropped — `NaN` before anything measures the
field, so those cells leave the colour scale, the shared levels and the delta with them. A
coefficient at a flight point that does not trim is not a small value, it is not a value.

```python
# nothing to declare — the column is enough
df_cfd["Equilibre"] = np.where(trims, "OUI", "NON")

# unless you want to tune it
batch_carto(..., carto={"equilibre": {"message": "hors domaine de vol", "hatch": "///"}})
batch_carto(..., carto={"equilibre": False})        # ignore the column
```

`OUI`/`NON` are matched on the stripped upper-cased text, so `"oui "`, `True` and `1` all pass;
`YES`/`NO`/`O`/`N`/`TRUE`/`FALSE`/`0` are understood too, and an empty cell means "not
assessed" and is drawn normally. **Anything else raises, naming the value** — a house spelling
silently hatched, or silently drawn, is worse than a stop:

```
ValueError: column 'Equilibre' of configuration 'CFD' holds ['peut-être'] — expected one of
['1', 'O', 'OUI', 'TRUE', 'Y', 'YES'] (drawn) or ['0', 'FALSE', 'N', 'NO', 'NON'] (hatched),
or an empty cell (not assessed). Extend EquilibreSpec.ok_values / ko_values if that is your
spelling.
```

**The unrun zone is the same treatment for a different fact.** Cells the study never ran stay
blank — no interpolation, no smoothing — but they are now outlined and hatched so the blank
reads as an absence rather than as a drawing fault. It is off by one key, and it takes a
message of your own:

```python
batch_carto(..., carto={"missing": {"message": "non calculé"}})
batch_carto(..., carto={"missing": False})          # blanks stay blank
```

Turning the zones on also **puts the panels' axes back in step**: a configuration run over a
narrower sweep than its neighbour is padded to the figure's full extent and the gap is hatched,
instead of coming out as a *smaller* panel. Two maps of the same quantity that do not share
their axes are the one thing a side-by-side sheet exists to rule out — the reader compares
positions before values. `missing=False` asked for the blanks to stay blank, and that includes
this one.

| Key | Default (`missing`) | Default (`equilibre`) | What it does |
|:---|:---|:---|:---|
| `hatch` | `".."` | `"xx"` | Matplotlib hatch pattern; repeat a character to densify |
| `color` | `"0.55"` | `"0.35"` | Hatching *and* outline |
| `facecolor` | `None` | `"white"` | Wash under the hatching |
| `linewidth` | `0.7` | `0.8` | Outline width |
| `message` | `None` | `"non équilibrable"` | Written inside the zone, in a small white box |
| `fontsize` | `None` | `None` | Follows the style, one notch below body text |
| `min_area` | `0.02` | `0.02` | Fraction of the panel below which the zone gets no message — text wider than the zone it names reads as text about its neighbour |
| `legend` | `False` | `False` | A proxy patch on the panel, so a zone too small for its message is still named |
| `column` | — | `"Equilibre"` | Column to read |
| `ok_values`, `ko_values` | — | see above | Accepted spellings |

Two hatches that cannot be confused — dots for what was never run, crossed for what does not
trim. Not a mirror image of each other: `//` against `\\` is one pattern to a reader glancing
across a sheet, and *crossed* reads as barred, which is what a flight point that does not trim
is.

The hatching covers whole **cells**, not the half-cells a contour at 0.5 would give: `contourf`
blanks a cell as soon as one of its four corners is missing, so anything narrower would leave a
white ring between the field and its own hatching. The fill is drawn with `corner_mask=False`
for the same reason — Matplotlib's default still paints three quarters of a cell that has one
blank corner, which would show as an octagon bitten out of every hatched patch.

**On the seam between the two zones**, a cell has a corner in each and would be claimed by both;
two hatches on one cell read as a third pattern nobody declared. The un-trimmable zone wins the
seam — it is the more specific statement, "we know why this is blank" — and the unrun zone is
what is left. The zones sit **behind** the field (their cells are the ones it leaves blank, so
nothing is lost), with only the message on top.

The **delta panel** carries both zones too: an un-trimmable cell of either source is
un-trimmable on the difference, and it is padded to the field panels' extent the way they pad
each other — built on the intersection of the two sources, it would otherwise be the narrow one
on the sheet, and the margin it lacks is exactly "nothing to difference here".

### Headings you write yourself

`panel_title`, `suptitle` and `subtitle` take a `str.format` template or a callable. A panel's
template can name **any key of its `configuration_dict` entry**, which is where the mass and the
centre of gravity already live — `batch_plot` leaves those keys alone, so nothing has to be set
up for this:

```python
configuration_dict = {
    "CFD":   {"label": "CFD",               "df": df_cfd,   "masse": 12500, "CDG": 25.0},
    "MODEL": {"label": "Engineering model", "df": df_model, "masse": 12500, "CDG": 27.5},
}

batch_carto(
    ...,
    carto={
        "panel_title": "{label} — CDG {CDG} %, m={masse} kg",
        "suptitle": "{qoi_symbol} over {x} × {y} — {flight_point}",
        "subtitle": "",                       # drop the second line entirely
        "delta": {"title": "{other} against {reference}"},
    },
)

# or a callable, for anything a template cannot say
def titre(fields):
    return f"{fields['label']} ({fields['Mach']:.2f})"
```

| Field | |
|:---|:---|
| `source`, `label` | the configuration key and its label (panel titles only) |
| every other key | of that `configuration_dict` entry — `{masse}`, `{CDG}` — bar `df`, `style` and `CARTO` |
| `qoi`, `qoi_symbol`, `qoi_label`, `qoi_unit` | the quantity |
| `x`, `y`, `x_key`, `y_key` | the two sweeps, symbol and key |
| `flight_point`, `case`, `context` | the formatted flight point, the pinned sweeps, both |
| the values themselves | of the flight point and the pinned sweeps, by key — `{Mach}`, `{Altitude_m}` |
| `reference`, `other` | the two source labels (`delta` title only) |

A field the mapping does not have is **left as written, braces and all**. That is deliberate
twice over: `$\alpha_{max}$` is a perfectly good thing to put in a heading and `str.format`
would read `{max}` as a field, and a typo in `{masse}` should cost one wrong heading rather than
two hundred figures that never got written. `verbose=True` prints the first resolved heading,
which is where to catch one before the run:

```
First heading: $C_N$ over $\alpha$ × $M$ / Z=8000 m   [CFD — CDG 25.0 %, m=12500 kg | …]
```

A callable is resolved in the parent process, before the jobs are handed out, so a `lambda`
here does **not** drop the run to one core the way an unpicklable `on_before_save` would.

### A report-grade cartography

![report-grade cartography](00_DOC/FIGURES/35_batch_carto_rapport.png)

Everything on that figure is a setting, and this is the block to copy into your script:

```python
from cfd_plot import batch_carto

configuration_dict = {
    "CFD":   {"name": "CFD",   "label": "CFD",               "df": df_cfd},    # reference
    "MODEL": {"name": "MODEL", "label": "Engineering model", "df": df_model},
}

y_axis_dict = {
    "CN": {
        "col_name": "CN", "literal_name": "Normal force coefficient",
        "symbol": r"$C_N$", "unit": "-", "y_save_name": "CN",
        "CARTO": {
            "cmap": "Spectral_r",       # colourful, light at the centre, never dark
            "levels": 25,               # a smooth fill…
            "line_levels": 9,           # …but only 9 labelled iso-lines: that is what reads
            "line_width": 0.7,
            "clabel_fmt": "%.2f",
            "clabel_fontsize": 8,
            "panel_size": (4.6, 4.0),   # squarer than the default curve panel
            "suptitle": "{qoi_symbol} over {x} × {y} — CDG 25 %, m = 12 500 kg",
            "delta": {
                "mode": "relative",     # % of the CFD reference
                "cmap": "coolwarm",     # neutral at zero, mid-tone at both ends
                "levels": 13,           # odd: one boundary lands exactly on zero
                "bound": 6.0,           # ±6 %, pinned so every sheet compares
                "line_levels": 7,
                "clabel_fmt": "%+.1f%%",
                "clabel_fontsize": 8,
            },
        },
    },
}

sweep_dict = {
    "alpha": {"col_name": "alpha", "literal_name": "Angle of attack",
              "symbol": r"$\alpha$", "unit": "°", "x_save_name": "alpha", "save_name": "ALPHA"},
    "Mach":  {"col_name": "Mach", "literal_name": "Mach number",
              "symbol": r"$M$", "unit": "-", "x_save_name": "Mach", "save_name": "M"},
}

flight_point_dict = {
    "Altitude_m": {"values": [], "label": "Z", "save_name": "Z", "unit": "m"},
    "beta":       {"values": [], "label": r"$\beta$", "save_name": "BETA", "unit": "°"},
}

batch_carto(
    configuration_dict=configuration_dict,
    y_axis_dict=y_axis_dict,
    sweep_dict=sweep_dict,
    flight_point_dict=flight_point_dict,
    output_base="FIGURE",
    style_profile="paper",       # serif, thin frames, print-sized type
    formats=("pdf", "png"),      # vector for the report, raster for the review
    pairs=[("alpha", "Mach")],   # only the map you actually want
)
```

**On the colormaps**, which is where that figure was won. Black iso-lines and their labels are
the readable part of a map, and they disappear on a dark fill: measured on 256 samples,
`jet` bottoms out at **L\* 13** (its navy) and `RdBu_r` at 20, which is why the first version of
this figure had an unreadable left third. `Spectral_r` (L\* 33) is as colourful and stays light
through the middle; `coolwarm` (L\* 38) is neutral at zero and mid-tone at both ends, which is
exactly what a delta wants. If you need the wind-tunnel-plate look, `rainbow` never drops below
L\* 40 — and `jet` is still one word away if the report demands it.

The **blank column at α = 0** on the delta panel is the rule above: `CN = 0` there, so a
percentage is undefined and the cell stays empty rather than becoming an `inf`.

The `CARTO` block sits on the `y_axis_dict` entry rather than on `carto=`, so a second quantity
next to `CN` keeps its own colormap, its own levels and its own delta bound. Everything not
named there falls back to the defaults.

### Gridding, holes and duplicates

Each source's rows are pivoted onto a grid — no interpolation, no smoothing. Two consequences
worth knowing:

- **A cell the study never ran stays blank.** It comes out `NaN` and `contourf` leaves a hole,
  rather than inventing a value across it — outlined and hatched, so the blank reads as an
  absence. A ragged sweep therefore reads as ragged.
- **Two rows in one cell is an error**, naming the configuration and the flight point. Some
  column varies that is in neither `sweep_dict` nor `flight_point_dict`, so it never became a
  directory and the map has several values per cell.

### Hooks, and the rest of the pipeline

`on_before_save` fires once per panel, with a `BatchPlotContext` where `sweep_key` / `x_spec`
are the horizontal sweep and `y_key` / `y_spec` the mapped quantity — as everywhere else —
plus three fields only a map has:

```python
def annotate(fig, ax, context):
    if context.carto_source == "CFD":                  # whose panel this is
        ax.axhline(1.0, color="w", lw=0.8, ls="--")    # the sonic line
    if context.carto_delta:                            # "absolute" / "relative"
        ax.axhline(1.0, color="k", lw=0.8, ls="--")    # …and None on a field panel
    context.carto_sweep_key     # "Mach": the vertical sweep
    context.carto_sweep_spec    # its spec dict
```

On the delta panel `carto_source` is `None` — it belongs to no single source — and
`carto_delta` names the mode, so the two are how a hook tells the panels apart.

The figure is finished when the hook runs — panels drawn, colorbar placed, heading set — so
the hook is your last word, the same contract as folded sheets and compare figures.
`report=`, `verbose=`, `dry_run=`, `n_jobs=`, `pdf_report=` and `clean=` all behave as in
`batch_plot`, and `include_panel(source, flight_point, (x_key, y_key), qoi_key,
fixed_sweeps)` is the analogue of `include_curve`.

---

## 21. Bar charts: breakdowns against a Total

A CFD bar chart is nearly always a **breakdown** — drag split into fuselage, wing, tail;
a run's cost split into mesh, solve, post — and each bar matters as a *share of a whole*.
`plot_bars` draws exactly that, paper-ready with no option set; `plot_bar` (§3) stays the
thin `ax.bar` wrapper it always was.

```python
from cfd_plot import Split, plot_bars, plot_bar_comparison

data = {
    "Baseline": {"Fuselage": 120.0,
                 "Wing": Split(210.0, {"Pressure": 0.80, "Friction": 0.20}),
                 "Tail": 45.0, "Nacelles": 22.0, "Total": 420.0},
    "Winglet":  {"Fuselage": 118.0, "Wing": 190.0, "Tail": 47.0,
                 "Nacelles": 20.0, "Total": 392.0},
}
plot_bars(ax, data, sort="descending", value_label="Drag [counts]")
```

![bar breakdown](00_DOC/FIGURES/39_bars_breakdown.png)

What comes without asking:

- one group per category, one bar per **series**, side by side (any number of series);
- above each bar, its **% of that series' Total**; the Total bar carries its value;
- the **Total last**, set apart behind a dotted rule, whatever the sort;
- a category given as `Split(value, {part: fraction})` — or as a plain `{part: value}` dict
  of absolute parts — drawn **stacked**, the share of each part written in its segment when it
  fits (upright, or all rotated on narrow bars, never a mix);
- a light grid on the value axis only, no ticks on the category axis, the value axis anchored
  at 0, headroom so no label leaves the frame, category names tilted only if they collide,
  labels rotated only if they are wider than their bar.

**The Total is always given, never computed.** In CFD the total is not the sum of the parts —
interference, the bits nobody integrated — and a silently computed one would make every
percentage plausible and wrong. A series without it raises `KeyError` naming the series.
`show_total=False` hides the bar but keeps it as the denominator.

**Colour is the series, lightness the component.** Components are darker/lighter tints of
their series colour, never the colour itself — so an undivided bar never reads as "all one
component" — and share one tint level across series, so the legend shows them once, in grey.
`hatches=True` adds a hatch per component for a black-and-white print. The default palette is
`tol_bright` (Okabe–Ito opens on black, right for a curve, a slab for a bar).

| Option | Default | |
|:--|:--|:--|
| `sort` | `None` | `"descending"`, `"ascending"`, `"name"`, or a list (unlisted categories follow). Read on `reference` (first series by default). |
| `show_total` / `total` | `True` / `"Total"` | Hide the Total bar; rename the Total category. |
| `orientation` | `"v"` | `"h"` for long category names (first category on top). |
| `labels` | `"percent"` | `"value"`, `"both"`, `None`. `total_label` likewise (`"value"`). |
| `percent_fmt` / `value_fmt` / `decimal` | `".1f"` / `".3g"` / `"."` | `decimal=","` for a French figure. |
| `part_labels`, `hatches` | `True`, `False` | Shares inside segments; hatches per component. |
| `palette`, `colors` | `"tol_bright"`, `None` | `colors={"Baseline": "k"}` pins a series. |
| `width`, `gap` | `0.8`, `0.0` | Group width (category slots); gap between bars of a group. |
| `legend` | `"auto"` | Shown with several series or components; `True`/`False`/a `loc`. |

`plot_bars` returns a `BarResult` (patches keyed `(series, category, component)`, labels
keyed `(series, category)`, positions, colours) for a hook that wants to retouch something.

### Comparing series

```python
fig, (ax_bars, ax_delta), res = plot_bar_comparison(
    data, reference="Baseline", delta="relative", sort="descending")
```

![bar comparison](00_DOC/FIGURES/40_bars_comparison.png)

The panel under the bars (beside them with `orientation="h"`) shows, per category, each
series' difference to the reference — `(s − ref) / |ref|` in % (`delta="relative"`) or
`s − ref` (`"absolute"`) — signed labels, axis symmetric about zero, Total included. A zero
reference in relative mode is a hole, not an infinity. Every `plot_bars` option passes through.

### From a DataFrame

```python
from cfd_plot import bar_data_from_frame

# one row per (config, category[, component]); empty component = the category's value
bd = bar_data_from_frame(df, value="CD_counts", category="part", series="config",
                         component="kind", component_as="fraction")
plot_bars(ax, bd)
```

Component rows are absolute values (`component_as="value"`, the bar is their sum unless a
category row states it — then they must agree) or fractions of the category row
(`"fraction"`, must sum to 1). Duplicate rows are refused, naming the row.

---

## API reference

| Group | Functions |
|:---|:---|
| **Style** | `use_style`, `style_context`, `new_figure`, `register_fonts`, `BODY_FONT`, `TITLE_FONT` |
| **1D** | `plot_line`, `plot_with_band`, `fill_between_curves`, `plot_bar`, `apply_marker_style` |
| **2D scalar** | `plot_contour`, `plot_contourf`, `plot_pcolormesh`, `plot_imshow`, `plot_pcolormesh_interp`, `interpolate_field2d` |
| **2D vector** | `plot_quiver`, `plot_streamplot`, `compute_speed`, `subsample_vectors` |
| **2D composite** | `plot_contour_quiver` |
| **Annotations** | `set_title`, `set_subtitle`, `set_suptitle`, `add_textbox`, `annotate_point`, `add_reference_lines` |
| **Axes** | `dual_axis`, `set_axis_sci`, `sync_axes_limits`, `apply_oldschool_axes`, `add_shared_colorbar` |
| **Legends** | `make_legend`, `make_figure_legend` |
| **Data prep** | `reshape_structured2d`, `dataframe_to_grid`, `dataframe_to_masked_grid`, `mask_field`, `extract_slice2d` |
| **Export** | `save_figure`, `print_file_report` |
| **Batch** | `batch_plot`, `batch_compare_flight_points`, `BatchPlotContext`, `HookChain`, `ZoomSpec`, `DEFAULT_FLIGHT_POINT_KEYS`, + path/label helpers; `cfd_plot.zoom.add_zoom_insets` for a figure of your own |
| **Animation** | `animate_sweep`, `animate`, `animate_frames`, `Animator`, `AnimationResult` |
| **Animation → encoding** | `frames_to_gif`, `frames_to_mp4`, `ffmpeg_available`, `AnimPreset`, `PRESETS` |
| **Figure assembly** | `panel_labels`, `set_palette`, `palette_context`, `palette_colors`, `PALETTES` |
| **Cartographies** | `batch_carto`, `CartoSpec`, `DeltaSpec`, `RegionSpec`, `EquilibreSpec`, `CARTO_KEY` |
| **Domain regions** | `plot_domains`, `domain_segments`, `Domain`, `DomainSpan` |
| **Bar charts** | `plot_bars`, `plot_bar_comparison`, `bar_data`, `bar_data_from_frame`, `Split`, `BarData`, `BarResult` |
| **PDF reports** | `pdf_report`, `contact_sheet`, `ReportSection`, `PdfReportSpec`, `PAGE_SIZES`; `batch_plot(..., pdf_report=...)` |

---

## Development

```
tools/cfd-plot/
├── pyproject.toml            # package metadata + ruff / mypy / pytest config
├── 00_DOC/
│   ├── generer_figures.py    # regenerates every picture in this README
│   └── FIGURES/              # the pictures (versioned)
├── 01_EXEMPLE/
│   ├── demo_plotting.py      # runnable tutorial, notebook-cell style
│   └── demo_animation.py     # animation walkthrough (GIF / MP4)
├── src/cfd_plot/
│   ├── __init__.py           # public API (grouped by topic — not alphabetical)
│   ├── mpl_template.py       # style, figure lifecycle, 1D, annotations, export
│   ├── field2d.py            # 2D scalar renderers + interpolation
│   ├── vector2d.py           # quiver / streamplot
│   ├── composite2d.py        # scalar + vector in one call
│   ├── batch.py              # dictionary-driven batch plotting
│   ├── prep.py               # long table → grid, slicing, masking
│   ├── _grid.py              # internal coordinate/cmap validators
│   ├── fonts/  styles/       # package data (TeX Gyre, 3 .mplstyle)
│   ├── layout.py             # panel labels
│   ├── palettes.py           # named colour cycles
│   ├── anim/                 # GIF / MP4 (encode → engine → sweep)
│   └── pdf/                  # reports (pages → sheet → assemble → bookmarks)
└── tests/
    ├── test_*.py
    ├── anim/
    ├── pdf/
    └── E2E_MULTIPLE_PLOTTING/   # batch driver + CSV fixtures
```

```bash
pytest                              # 590 tests
pytest --mpl                        # + compare figures against tests/baseline/
ruff check . && ruff format --check .
mypy src
python3 00_DOC/generer_figures.py   # rebuild the README pictures
```

### Image regression tests

`tests/test_images.py` renders 21 figures and compares them pixel-wise against
`tests/baseline/`, via [pytest-mpl](https://pytest-mpl.readthedocs.io). The rest
of the suite checks *structure* — a call returns a `Line2D`, limits match, a
colorbar exists — and is structurally blind to what the figure looks like, which
is the one thing this package exists to control.

- `pytest` alone builds the figures but **does not compare** them. That is
  pytest-mpl's design: you need `--mpl` to opt into comparison.
- After an *intended* visual change, regenerate and **look at the diffs**
  before committing:

  ```bash
  pytest tests/test_images.py --mpl-generate-path=tests/baseline
  ```

  A baseline nobody eyeballed is worse than no baseline: it locks in the
  regression.

The `tolerance=2` (RMS) was calibrated, not guessed. Injecting one deliberate
regression — `plot_line`'s white marker fill turned red — gives RMS 8.6–23.6 on
the affected tests, while an unchanged rerun gives < 0.01. At the tolerance of
20 originally tried, that regression slipped past 16 of the 18 tests unnoticed.
If you raise it, redo that experiment.

Note that pytest-mpl applies `style="classic"` by default, which would pin a
style this package never produces; the tests override it with `style="default"`
and establish the house profile themselves.

Every figure in this README is produced by `00_DOC/generer_figures.py`, one function per
section. **When you add a public helper, add a panel there too** — that is what keeps the
documentation honest.

Known debt, tracked in [`TODO.md`](TODO.md): mypy runs at `check_untyped_defs` level rather
than `strict` (the sibling packages are strict), and `ruff format` has never been applied to
this codebase.

---

## Troubleshooting

| Symptom | Cause | Fix |
|:---|:---|:---|
| `sync_axes_limits` leaves a panel unsynced | that panel's only data is a reference line / span — those are ignored by design | plot the real data, or set the limits by hand |
| `ModuleNotFoundError: No module named 'pandas'` on `import cfd_plot` | pandas is a hard dependency | `pip install pandas` |
| `ModuleNotFoundError: No module named 'scipy'` | `interpolate_field2d` needs SciPy | `pip install -e ".[interp]"` |
| `AttributeError: 'tuple' object has no attribute 'cmap'` | the 2D helpers return `(artist, colorbar)` | unpack: `artist, cbar = plot_pcolormesh(...)` |
| Shared colorbar does not match the panels | panels normalised independently | pass the same `vmin`/`vmax` everywhere and `colorbar=False` |
| `ValueError: field must be 3D` from `extract_slice2d` | it slices a 3D volume, not a 2D plane | index the 2D array directly, or pass an `(nx, ny, nz)` array |
| `KeyError: compare_flight_points[...] missing flight-point keys` | each compare entry must pin every active key | add the missing keys (the sweep variable is excluded) |
| The figure count follows the model's discretisation — one directory per alpha on every other polar | up to 1.2.0, `values` in `flight_point_dict` / `sweep_dict` were informational: the loops always walked every value the table holds | fixed — upgrade; declared `values` now restrict the directory levels, while the polar drawn against that sweep still shows every point |
| Fonts look wrong / fall back to DejaVu | bundled fonts not registered | `register_fonts()`; check `src/cfd_plot/fonts/` was installed as package data |
| EMF export silently produces SVG | Inkscape not on `PATH` | install Inkscape, or export SVG/PDF |
| Image tests pass but never catch anything | `pytest` without `--mpl` builds figures without comparing | run `pytest --mpl` |
| `ValueError: Invalid RGBA argument: 'inherit'` | pre-1.1.0 `make_legend` under a style where `legend.edgecolor = "inherit"` (e.g. Matplotlib's `classic`) | fixed — upgrade |
| Title overlaps the subtitle | `set_subtitle` called before `set_title` | call `set_title` first |
| `AttributeError: 'Figure' object has no attribute 'get_layout_engine'` from `batch_compare_flight_points` or a folded sheet | Matplotlib older than 3.6 — typically one *provided* by the machine (module, container, site install) rather than the one `pyproject.toml` asked for | fixed — upgrade cfd-plot (the layout calls go through `cfd_plot._compat`, which speaks both APIs); `python -c "import matplotlib; print(matplotlib.__version__)"` tells you what you are actually running |
| Anything raised inside `matplotlib/_mathtext.py` (`font.load_char`, a missing glyph) from `batch_carto` and not from `batch_plot` | Matplotlib hands a string to its **mathtext** engine as soon as it holds one `$` — the parts outside the maths included. A cartography heading composes `×`, `−` and `Δ` next to a `$C_N$`, so those glyphs are asked of the *math* font, and a font stack that cannot serve them takes the figure down. Your own `symbol` strings are unaffected, which is why the same script draws curves fine | fixed — upgrade cfd-plot: it renders a probe once per font stack and falls back to `x`, `-` and `Delta` when that fails, with one warning naming the fontset. `CFD_PLOT_ASCII_TEXT=1` forces the ASCII form, `=0` forbids it |
| `FigureCanvasAgg is non-interactive`, no window in Spyder / Jupyter / IPython | pre-1.1.0 `batch.py` called `matplotlib.use("Agg")` at import, so `import cfd_plot` forced a headless backend on the whole session | fixed — upgrade, then **restart the kernel** (the old backend is sticky in a running one) |
| `RuntimeError: the figure was resized mid-capture` | `set_size_inches` (or a helper that resizes) called inside the capture loop | size the figure before the first `capture()` |
| `ValueError: nothing was captured` | the loop never reached `capture()` — an empty iterable, or every frame hit a `continue` | check the loop actually yields frames |
| Animation colours flicker | a per-frame palette — you are not going through `cfd_plot.anim` | use `frames_to_gif`, which builds one palette for the sequence |
| The animation shakes or the axes jump | axis limits left to autoscale inside the loop | set the limits before the first capture, or let `animate_sweep` lock them |
| GIF too large for GitHub (~10 MB) | `slides`/`report` preset on a long sequence | `preset="readme"`, or `max_colors=64`, a lower `fps`, a smaller `width_px` — or emit MP4 |
| `RuntimeError: MP4 export requires ffmpeg` | ffmpeg not on `PATH` | `apt install ffmpeg` / `brew install ffmpeg`, or export GIF |
| GIF plays at the wrong speed | GIF delays are stored in centiseconds; an fps that does not divide 100 gets rounded | use 10, 20, 25 or 50 fps (all shipped presets already do) |
