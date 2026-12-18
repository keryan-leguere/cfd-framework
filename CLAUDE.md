# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.


<!-- vim-markdown-toc GFM -->

* [NEW](#new)
* [What this is](#what-this-is)
* [Environment setup](#environment-setup)
* [Core CLI commands (`bin/`)](#core-cli-commands-bin)
* [Architecture](#architecture)
    * [Case directory convention](#case-directory-convention)
    * [`config.yaml` shape](#configyaml-shape)
* [Adding a new CFD solver adapter](#adding-a-new-cfd-solver-adapter)
* [Standalone Python subprojects](#standalone-python-subprojects)
* [Testing the Bash framework](#testing-the-bash-framework)
* [Documentation](#documentation)

<!-- vim-markdown-toc -->

## NEW
## What this is

A solver-agnostic Bash framework for managing, launching, and post-processing parametric CFD
(Computational Fluid Dynamics) studies (OpenFOAM today, mock adapter for testing, more solvers planned).
Core framework code is Bash; several standalone Python tools live under `tools/`.
Comments, docs, and CLI messages are largely in French; code identifiers mix
French (`cfd_charger`, `adapt_lancer_calcul`) and English.

## Environment setup

The framework is driven entirely through the `CFD_FRAMEWORK` env var and `bin/` on `PATH`:

```bash
export CFD_FRAMEWORK="$(pwd)"
export PATH="$CFD_FRAMEWORK/bin:$PATH"
```

All `bin/*` entry points self-resolve `CFD_FRAMEWORK` from their own path if the var isn't already set,
so they also work when invoked with an absolute/relative path without prior exports.

`gestion_config.sh` requires `yq` (`pip install yq`) to be installed — it hard-exits if missing.

## Core CLI commands (`bin/`)

- `cfd-creer --name CASE` — scaffold a new case from `templates/TEMPLATE_CASE_DEFAULT`, sets up a
  tmuxifier session (`tmuxifier-layouts/cfd-case.session.sh`). `--layout-only` reconnects to an existing case.
- `cfd-run --adaptateur {OF|mock} [--in-place] [--dry-run] [--name CASE]` — launch a single case
  through `scripts/lancement/wrapper_commande_lancement.sh`.
- `cfd-run-parametrique --config CONFIG` — drive a parametric study defined in `config.yaml`, via
  `scripts/lancement/lancement_parametrique_yaml.sh`.
- `cfd-run-parametrique` also has a strong-scaling sibling script:
  `scripts/lancement/lancement_scalabilite_forte.sh`.
- `cfd-archiver [--un-safe|--force|--append] SRC DEST` — archive/move a run's results.
- `cfd-archivage-cas` — archives an entire case directory (handles symlinks; see
  `scripts/archivage/archivage_cas.sh`).
- `cfd-clean-config [--force] DIR` — remove stale timestamped run directories under a config.
- `cfd-move` — relocate case/result directories.
- `cfd-post`, `cfd-post-parametrique` — post-processing entry points.
- `cfd-exec` — generic execution wrapper.

Adapter selection priority (highest to lowest): `--adaptateur` CLI flag → `$CFD_ADAPTATEUR` env var →
`adaptateur:` key in `config.yaml` → default `OF`.

## Architecture

Four layers, each only depending on the layer below:

```
bin/*                                   CLI entry points (thin wrappers, resolve CFD_FRAMEWORK, exec into scripts/)
  → scripts/lancement/, scripts/archivage/   orchestration ("wrapper" scripts: parse args, load config, drive the run)
      → lib/*.sh                            reusable Bash libraries (no solver knowledge)
      → adaptateurs/*.sh                    solver-specific adapters, invoked through a common interface
          → actual solver binaries (foamRun, mock, future SU2/Fluent/...)
```

- **`lib/format.sh`** — logging/UI primitives used everywhere: `_info/_warn/_error/_result/_debug/_note`,
  `die`, hierarchical headers (`h1`/`h2`/`h3`, auto-numbered, reset with `reset_counters`), progress bars
  (`progres_init`/`progres_update`/`progres_done`), tables (`tableau_init`/`tableau_add`/`tableau_print`),
  interactive prompts (`confirmer`, `choisir_option`). Auto-detects TTY for color; respects `VERBOSE`
  (0-2), `NO_COLOR`, `FORCE_COLOR`.
- **`lib/gestion_config.sh`** — loads/validates `config.yaml` (`cfg_charger`, `cfg_obtenir_valeur`,
  `cfg_obtenir_valeur_cascade` for cas→config→global fallback, `cfg_lister_cas`, `cfg_expander_cas` for
  parameter-loop expansion, `cfg_valider_schema`). Requires `yq`.
- **`lib/substitution_params.sh`** — substitutes `@param@`-style tags in `.org` template files
  (`param_substituer_tout`, `param_valider_template`).
- **`lib/gestion_timestamps.sh`** — generates/parses the `ADAPTER_VERSION_NAME_TIMESTAMP` run directory
  naming scheme (`ts_generer`, format `YYYYMMDD_HHMMSS`).
- **`lib/utils.sh`** — generic helpers (`util_copier_recursif`, `util_obtenir_taille`).
- **`adaptateurs/interface.sh`** — the contract every adapter implements: `adapt_nom`, `adapt_version`,
  `adapt_description`, `adapt_verifier_installation`, `adapt_preparer_entree`, `adapt_lancer_calcul`,
  `adapt_liste_elements_a_copier`. `adaptateurs/OF.sh` (OpenFOAM) and `adaptateurs/mock.sh` (no
  dependencies, for framework dev/CI) implement it; new solvers go here without touching callers.

### Case directory convention

Every case (created by `cfd-creer`) follows a fixed numbered layout that scripts assume exists:

```
CASE/
├── 01_MAILLAGE/            mesh files
├── 02_PARAMS/              config.yaml + per-configuration dirs, each with a template/ of .org files
├── 03_DECOMPOSITION/       domain decomposition
├── 04_CONDITION_INITIALE/  initial conditions
├── 08_RESULTAT/            archived results (mirrors 02_PARAMS/ structure)
├── 09_POST_TRAITEMENT/     DATA/ and FIGURE/ output of post-processing
└── 10_SCRIPT/              LANCEMENT_CALCUL/ and POST_TRAITEMENT/ custom scripts
```

A launched run creates a timestamped directory inside the relevant `02_PARAMS/<CONFIG>/`, named
`ADAPTER_VERSION_NAME_TIMESTAMP` (e.g. `OF_V13_ALPHA_5_20260131_143052`), containing `LOG/` and
`.metadata.yaml`. Never edit these run directories by hand — treat them as generated/append-only.

### `config.yaml` shape

```yaml
etude:
  nom: "STUDY_NAME"
adaptateur: "OF"          # or "mock"
configurations:
  BASELINE:
    cas:
      - nom: "CASE_1"
        parametres: { angle_attaque: 0.0, reynolds: 6e6 }
```

## Adding a new CFD solver adapter

Create `adaptateurs/<name>.sh` sourcing `adaptateurs/interface.sh` and implementing all `adapt_*`
functions from the interface (see `adaptateurs/OF.sh` / `mock.sh` for reference implementations). Do
not modify the common interface itself or hardcode paths inside an adapter.

## Standalone Python subprojects

These are independent packages (own `pyproject.toml`, own venv/deps) nested inside the repo — they are
not part of the Bash framework's runtime:

- **`tools/cfd-perf/`** — answers "how many CPUs should I launch on?" for steady RANS runs.
  `cfd-perf run STUDY.yaml [--figure F.png]`, plus `check` (validate a study), `example`
  (copy a runnable example), `shim` (see below), and `capture` (automate pilot capture — see
  below). One YAML file
  per study; the only real input is a set of pilot measurements. Layout: `00_DOC/` (illustrated
  docs, FR), `src/cfd_perf/{core,data,capture,engine,report,cli}/`, plus two **package-data**
  dirs shipped inside the package so a plain `pip install` is self-sufficient:
  `src/cfd_perf/01_EXEMPLE/` (ready-to-run example) and `src/cfd_perf/ADAPTATEUR/`
  (solver-agnostic bash capture adapters) — both located via `src/cfd_perf/paths.py`, never
  relative to the repo. Targets **Python 3.9+** (`src/cfd_perf/_compat.py` holds the only
  version shim); has no dependency on `$CFD_FRAMEWORK`. Terminal report and CLI are
  Rich **in French** and deliberately avoid bold (styles centralised in
  `src/cfd_perf/report/theme.py`, `CFD_PERF_GRAS=1` restores it); figures (also French)
  render via the `cfd-plot` package when installed, falling back to plain Matplotlib. See
  `tools/cfd-perf/00_DOC/01_MODELE.md`
  for the scaling model (`fit_model` → `ScalingModel`, `recommend` → `Recommendation`).
    - **Broken console script** (`cfd-perf shim`, `src/cfd_perf/cli/shim.py`, README §3.7):
      pip bakes `sys.executable` into the console script, which is wrong wherever that path
      isn't valid — Python served from an Apptainer/Singularity `.sif` via `module load`
      (pip runs *inside* the image and records a container-internal path), a moved venv, or
      an interpreter path over the kernel's 127-byte `#!` limit. `shim` writes an
      interpreter-free bash launcher (`exec "${CFD_PERF_PYTHON:-python3}" -m cfd_perf "$@"`)
      into `~/bin` and reports every `cfd-perf` on `$PATH` with its shebang status, since a
      dead script in `~/.local/bin` will shadow the launcher. `python -m cfd_perf` is always
      the zero-install equivalent; `01_EXEMPLE/RUN_EXEMPLE.sh` falls back to it on its own.
    - **Pilot capture** (`cfd-perf capture`, `00_DOC/05_CAPTURE_PILOTE.md`): two-phase
      submit→collect. `capture --coeurs "N…" --adaptateur X [--queue Q]` submits one run per
      core count via a bash adapter (a shipped one, a path to your own script, or
      `$CFD_PERF_ADAPTATEUR_DIR`; mirrors the framework
      `adaptateurs/` contract but self-contained — `interface.sh`/`mock.sh`/`OF.sh`); `capture
      --collect` reads finished runs, extracts time/iters/RAM (peak RAM = SLURM `MaxRSS ×
      NTasks`), auto-detects the machine (`hotes.yaml` fallback), writes a validated `ETUDE.yaml`,
      and recommends. Python side under `src/cfd_perf/capture/` (`BashAdapter`, `machine_detect`,
      `manifest`, `study_writer`, `orchestrator`). Test with `--adaptateur mock` (no solver/SLURM).
- **`tools/cfd-atm/`** — atmosphere model as a "block": maps an altitude (geometric/geopotential/
  pressure) + a temperature model (`ISA`, `ISA±ΔT`, custom `T(H)` profile) to the air state (p, T, ρ),
  derived quantities (speed of sound, Sutherland viscosity, θ/δ/σ ratios), every equivalent altitude,
  and — from one speed input — all flight-mechanics airspeeds (Mach, Vc/CAS, EAS, TAS) in subsonic
  **and** supersonic (Rayleigh pitot). `cfd-atm point …` (Rich FR report, aero units first with SI),
  `cfd-atm diagramme` (iso-Vc / iso-TAS figures), `cfd-atm example`. Layout mirrors cfd-perf:
  `00_DOC/` (FR docs — `01_MODELE_ATMOSPHERE.md`, `02_GRANDEURS_VITESSE.md`), `01_EXEMPLE/`
  (`tracer_iso_vitesses.py` + `profil_T_custom.yaml`), `src/cfd_atm/{core,report,cli}/`. Figures use
  the `cfd-plot` package when installed, else plain Matplotlib. Core is
  pure NumPy (no SciPy): custom profiles integrate hydrostatic equilibrium; the supersonic Mach
  inversion is a hand-rolled bisection. Key physics note documented in `02_GRANDEURS_VITESSE.md`:
  on a Mach–zp chart iso-Vc are temperature-invariant (only iso-TAS move with ΔT); the geometric-
  altitude diagram (A) is where the temperature model shifts the iso-Vc curves.
- **`tools/cfd-nozzle/`** — quasi-1D toolbox for convergent-divergent (de Laval) nozzles. Answers
  "which regime does this nozzle run in, what does it deliver, and what contour should I draw?".
  Layout mirrors cfd-atm: `00_DOC/` (FR docs `01_MODELE_QUASI_1D.md`, `02_CHOCS_ET_DETENTES.md`,
  `03_REGIMES_ET_PERFORMANCES.md`, `04_GEOMETRIES.md` + `generer_figures.py`),
  `src/cfd_nozzle/{core,data,report,cli}/`, and `src/cfd_nozzle/01_EXEMPLE/` shipped as
  **package data** (located via `paths.py`, copied by `cfd-nozzle example`). Dual CLI front-end:
  flag subcommands (`iso`, `choc`, `oblique`, `detente`, `tuyere`, `geometrie`, `moc`) plus
  `run`/`check` on a YAML case file (`data/case.py`). Core is pure NumPy (no SciPy):
  `core/numerics.py` holds the only root finder. Notable design points, all documented and tested:
    - **Performance uses the Sutton decomposition** (`00_DOC/03`): `c* = η_c*·√(R·T0)/Γ`,
      `ṁ = p0·At/c*`, `F = Cf·p0·At`, `Isp = Cf·c*/g0`. The original script applied η_c* twice
      contradictorily (ṁ×η *and* c*×η), breaking `c* ≡ p0·At/ṁ` by η²; the invariant is now a test.
    - **MOC** (`core/moc.py`) does planar **and** axisymmetric (δ = 0/1 source term), via the
      inverse method (kernel → exit characteristic → Goursat region → wall streamline). The
      expansion fan **must** be graded, `θ_i = θ_max·(i/n)^3` (`FAN_EXPONENT`): a uniform fan is
      singular at the sonic corner (x_axis ∝ θ^(1/3)) and refining it diverges outright in
      axisymmetric. Validated envelope: M_exit ≤ 4 axisymmetric, ≤ 5 planar (γ = 1.4), checked
      against ε = A/A*(M_exit) to < 0.03 %; outside it a RuntimeError says so.
    - `rao_angles` θe correction had an inherited sign error (a shorter bell must end *less*
      aligned, so θn and θe move together) — fixed and tested.
  Terminal report is Rich **in French** and avoids bold (`report/theme.py`, `CFD_NOZZLE_GRAS=1`
  restores it); figures use `cfd-plot` when installed, else plain Matplotlib.
- **`tools/cfd-plot-digitizer/`** — **not a Python package**: a dependency-free browser app that
  recovers numeric data from a picture of a plot (paper figure, scanned report, vendor chart). Runs by
  opening `index.html` in a browser — no server, no install, no network — because the target is an
  air-gapped workstation. `cfd-plot-digitizer.html` at the root is the same app inlined into one
  254 ko file (built by `outils/construire_autonome.py`) and is **committed**, so it can be copied
  to a stick with nothing else — which also means it can go stale: rebuild after touching any
  source, and `construire_autonome.py --verifier` exits 1 when it has drifted. Layout mirrors the other tools:
  `00_DOC/` (FR docs — `01_CALIBRATION.md`, `02_DETECTION_COULEUR.md`, `03_EXPORT_ET_PROJET.md`),
  `app/js/` (`00_base` → `70_vignettes` are DOM-free and unit-tested, `90_main` holds all UI wiring),
  `exemples/`, `outils/`, `tests/`. UI, comments and docs are French, like cfd-perf/atm/nozzle.
    - **No ES modules anywhere.** Firefox gives a `file://` page an opaque origin and refuses
      `import`, so scripts load as classic `<script>` tags onto a `CFDD` namespace. Same reason the
      demo figure is embedded as a data URL in the generated `app/js/80_exemple.js` (regenerate with
      `outils/generer_exemple_embarque.py`): an `<img>` read from a sibling file taints the canvas and
      kills `getImageData`, hence all detection.
    - **Headline feature — pick a colour, get the curve.** Matching uses CIE L\*a\*b\* with *two*
      tolerances, chroma and lightness, kept separate on purpose: anti-aliasing moves lightness far
      more than hue, and for a black/grey curve a\* and b\* are zero on both sides so only lightness
      discriminates. Then a scan of the mask takes the *centre* of each contiguous run.
    - **Line-type filtering** (`25_trait.js`) separates curves that share a colour — the black-and-white
      plate case, where nothing else can. It is structural, not colorimetric: connected components
      (8-connectivity, or an oblique 1 px line fragments into one component per pixel and reads as
      dotted), sorted into continu/tirets/pointillé. Both thresholds are *relative*: "continuous"
      is judged against the tracé's total span — never against the longest component present, or a
      dotted-only plate would crown its longest dot a solid line — and the dot/dash frontier scales
      with the measured stroke thickness. `comblerLacunes` then bridges a dashed curve's gaps by
      interpolation, capped so a real interruption is never spanned; stats keep detected and
      interpolated points distinct.
    - **Axis calibration is half-automated.** `15_cadre.js` finds the plot frame from ink
      profiles: an axis line dominates its column/row profile, a curve contributes one or two
      pixels per column. Thresholds are doubled — dominate the profile *and* cover 35 % of the
      inked extent — so a bare scatter cannot crown its densest column a border. A plate with only
      two spines gives one peak per direction, and *which* border it is cannot be assumed (calling
      the x-axis the top edge folds the frame onto a line): its position within the ink decides,
      and the found line's own extent supplies the opposite border. Measured against the three
      matplotlib fixtures: all four sides within 2 px, and the calibration derived from them within
      0.6 % of the perfect one. X1 and Y1 are linked to the origin corner by default (three markers
      to place, not four) and every marker position is typeable as well as clickable.
    - **Every detection setting carries an SVG thumbnail** (`70_vignettes.js` — DOM-free strings,
      so they are unit-tested like anything else). The `<select>` stays the source of truth: the
      thumbnail sets it and dispatches `change`, since assigning `.value` fires nothing on its own;
      duplicating each setting's logic across both controls would have guaranteed drift. Tests
      assert every option in `index.html` has a drawing, and that no SVG contains `</script`, which
      would break the single-file build.
    - **Per-series marker** — shape and size, not only colour — and a **drag-select eraser**. The
      hollow shapes (ring, cross, plus) exist because a filled 2 px dot on a 2 px trace is
      invisible, precisely where you are aiming.
    - **Export is a card list**, each card carrying a summary, a use and three lines of real output,
      all in `40_export.js` (`DESCRIPTIONS`) — the module knows what it emits. The `separateur`
      flag that hides the irrelevant control is *verified*, by rendering every format twice with
      two separators, not merely declared.
    - **`csv-grille` export** resamples every series onto one shared x by linear interpolation, since
      separately digitized curves never share abscissae. It never extrapolates (blank outside a
      series' own range) and it *refuses* folded curves — a polar has two y per x, and interpolating
      it would silently average its branches. The test for foldedness is the length of monotone runs,
      not the count of direction reversals: a clean fold has exactly one reversal, which any
      noise tolerance would swallow.
    - Three traps, all documented and tested: a **polar** `Cz(Cx)` is a lying arc, so column scanning
      averages its two branches into a wrong curve — switch `orientation` to rows; a **legend**
      contains segments of the exact curve colour that no tolerance can reject — hence rectangular
      **exclusion zones** (forgetting one moved the log-plot error from 0.03 % to 1.9 decades); and
      where the curve runs *parallel* to the scan direction the error rises to 1–2 px instead of
      0.1–0.5 px.
    - Series points are stored in **pixel** coordinates, never physical units, so fixing a mistyped
      axis value re-derives every series without re-picking anything.
    - Tests: `node tests/executer.js` (172, about a second) **or** open `tests/index.html` in a
      browser — same files, and the 14 file-reading integration tests disable themselves there. Ten
      of them digitize real matplotlib figures and compare against the data that drew them, measuring
      distance to the reference curve in axis-normalised coordinates (a vertical gap would just be
      measuring the local slope). `outils/verifier_navigateur.sh` screenshots a real browser.
- **`tools/cfd-stats/`** — automatic convergence analysis/statistics for CFD time-series (`cfd-stats` CLI).
- **`tools/slurm-utils/`** — Slurm command aliases, priority explorer, queue recommender (`slurm-utils` CLI).
- **`tools/paraview/`** — ParaView automation scripts (state replay + snapshotting, VTM/VTI conversion).
- **`tools/cfd-plot/`** — a Matplotlib wrapper package (import name `cfd_plot`) providing styled
  figure helpers (`use_style`, `plot_line`, `plot_with_band`, `plot_bar`, `save_figure`, etc.) across
  three profiles (`notebook`/`slides`/`paper`), a dict-driven `batch.py` for multi-source curve
  comparisons (CFD/analytics/experimental data across flight points), a `cfd_plot.anim` submodule
  (GIF/MP4 — an MP4-only animation is **streamed** as raw RGBA into ffmpeg, `Mp4Stream`, no PNG per
  frame; ffmpeg found via `$CFD_PLOT_FFMPEG` → `PATH` → the `imageio-ffmpeg` wheel; time-driven pieces
  `timeline` (frame instants from duration/speed, holds inserted *exactly*), `PathReveal` (ghost/trail/
  interpolated head, 2-D or 3-D) and the `animate_path` one-liner with events and a 3-D orbit), a
  `cfd_plot.axes3d` module (`true_proportions`, `tidy_axes3d` — no minor ticks, white panes, ticks
  ∝ side length — and `fit_box3d`/`bbox3d`, because Matplotlib draws any 3-D box in a *square* and
  `bbox_inches="tight"` returns that whole square; `bbox3d` skips labels of out-of-view ticks, which
  3-D leaves at astronomical positions, measures each `Text3D` at its *projected* position — outside
  `draw` it holds its data x, y as its 2-D position, metres read as pixels — and skips those
  `axlim_clip` hides) and a `cfd_plot.pdf` one (multipage reports, contact sheets; clickable outline needs the
  optional `pypdf`). `batch_plot` also takes `clean=` (wipe the generated tree first —
  `cfd_plot.cleanup`, which refuses `/`, `$HOME`, a top-level dir and a repo root) and `fold=`
  (bonus sheets gathering siblings: `FoldSpec(kind="y")` puts every Y of one condition on one
  sheet beside them, `kind="context"` puts one Y across conditions under `<POLAR>/FOLD/` as
  panels or, `layout="overlay"`, on one axes under `FOLD_OVERLAY/` where colour reads the
  condition and marker/linestyle the source; families larger than `max_panels` split into
  numbered sheets rather than shrinking).
  **`values` in `flight_point_dict` / `sweep_dict` restrict the loops** — they were
  informational before, and the enumeration always walked every value in the table, so a model
  called finely for a smooth polar turned each of its hundred alphas into a directory on every
  *other* polar. A key in both dicts is handled by the sweep machinery but keeps the `values`
  written on the flight-point entry; on a sweep they say where it is **pinned**, never what the
  abscissa shows. A declared value no row holds is named in a warning rather than costing a
  directory that silently never appears.
  A sweep entry may carry **`zoom`** (`cfd_plot/zoom.py`, `ZoomSpec`): an x range shown as an
  extra figure beside the full one (`<Y>_vs_<X>_ZOOM_<name>`, `mode="figure"`, the default), as an
  inset on it (`"inset"`), or both; y fitted inside the range. Insets are added *after*
  `on_before_save` and copy every data-coordinate line/fill, so they magnify what ships; `loc="auto"`
  scores the inset's whole footprint (ticks + title) on a 5×5 grid against resampled data, places
  several insets *jointly* (never on a magnified region or on each other), shrinks before giving up,
  and leaves an invisible reserve rectangle so legend `loc="best"` avoids them. Folds and compare
  figures ignore zooms.
  **`flight_point_dict` is optional**: `{}` means no flight point (one figure per polar, titles
  without empty brackets); `None` keeps only the `DEFAULT_FLIGHT_POINT_KEYS` the tables hold.
  `batch_compare_flight_points` refuses zero keys (identical panels). A curve holding several rows
  per abscissa warns, naming the undeclared columns that split them (`_columns_splitting_abscissa`).
  `batch_compare_flight_points` syncs its panels by default (`sync_axes="both"`, `None` to opt
  out) — only the panels carrying data, and *before* `on_before_save`, like a folded sheet, so a
  hook's own limits are the last word. `on_before_save` takes one callable **or a sequence**
  (`HookChain`, a frozen dataclass so it pickles whenever its hooks do), run in order on every
  figure — the same on `batch_carto` and the compare figures.
  `cfd_plot.carto` (`batch_carto`, `CartoSpec`) is the same loop one dimension wider: one
  figure per **pair** of sweeps (every other sweep pinned as a directory, like `batch_plot`),
  one panel per configuration, drawn as `plot_contourf` + black `plot_contour` + `clabel`.
  Panels share their level *values* by default, so a band means the same thing in every panel —
  and must then agree on `cmap`/`levels`, since one colorbar cannot describe two (it raises,
  naming `shared_scale=False` as the way out). A `"CARTO"` sub-dict on a `y_axis_dict` or
  `configuration_dict` entry overrides the drawing options; it is metadata, so the same
  `configuration_dict` still drives `batch_plot`. Rows are pivoted, never interpolated: an
  unrun cell stays a hole, and two rows in one cell is an error naming the unpinned column.
  With exactly two configurations, `delta=True` / `"relative"` (`DeltaSpec`) adds a third panel,
  `conf2 - conf1` (the first entry is the reference): diverging colormap, scale symmetric about
  zero with an odd level count so a boundary lands on zero, its own colorbar (the field's spans
  the field panels only), `bound=` to pin the range across a study. Both sources are
  interpolated onto one fine grid over the sweep range they *share* — the intersection, never
  the union — before subtracting, so different steps still compare (`grid="exact"` restores the
  cell-by-cell subtraction and its refusal); interpolation and subtraction commute, so the
  smoothing invents nothing, but a hole widens by one coarse cell. A zero reference in relative
  mode is a hole, not an infinity.
  A blank cell says *which* blank it is (`RegionSpec`, `EquilibreSpec`): an `Equilibre` column
  reading `NON` is picked up without being asked, hatched under a "non équilibrable" message and
  dropped from the field — so it leaves the colour scale and the delta too — while cells the
  study never ran are outlined and hatched with a message of your own — crossed against
  dotted, never a mirror image. Whole cells, not the half-cells a contour at 0.5 would give,
  since `contourf` blanks a cell on one missing corner (drawn with `corner_mask=False` so the
  fill agrees); a seam cell touching both zones goes to the un-trimmable one, never to both;
  the zones sit *behind* the field with only the message on top; and the delta panel carries
  both zones (either source's un-trimmable nodes, resampled) and is padded to the field
  panels' extent like they pad each other. Turning the zones on also pads short panels to the
  figure's extent, so two maps of one quantity always share their axes. `panel_title` / `suptitle` / `subtitle` (and `DeltaSpec.title`)
  take a template or a callable; a panel's template can name any key of its `configuration_dict`
  entry (`{masse}`, `{CDG}`), an unknown field is left verbatim so LaTeX braces survive, and the
  resolution happens in the parent so a lambda costs no worker.
  `cfd_plot.domains` (`plot_domains`) shades and names the regions a curve crosses from a
  per-point integer column (`iDomain`): runs of equal consecutive values, cut halfway between
  the samples that disagree, a hole in the column left blank rather than shaded through, and
  palette colours keyed on the *value* so a regime keeps its colour on a figure where a
  neighbouring regime is absent. Names that would collide are **measured and staggered**
  (`label_overlap="stagger"`, or `"hide"` / `"ignore"`): the widest regions keep the first
  row, the narrow ones climb with a leader (an annotation pinned in points, so it survives
  the layout engine), and the title pad is remembered on the axes so `cfd_plot.set_title`
  called *after* `plot_domains` still clears the rows — `ax.set_title` resets its pad.
  A configuration entry may also carry the caller's own keys (`masse`, `maillage`): only
  keywords Matplotlib recognises (asked of `ArtistInspector(Line2D)`) reach `plot_line`, with
  `style` as the never-filtered escape hatch. Matplotlib parses a whole string as **mathtext**
  as soon as it holds one `$`, so a heading mixing `×`/`−`/`Δ` with a `$C_N$` asks the *math*
  font for those glyphs and dies on a stack that lacks them (the Spyder/IDE case, where
  `batch_plot` still works): `mathtext_safe` renders a probe once per font stack and falls back
  to ASCII, `CFD_PLOT_ASCII_TEXT` forces either way. Layout calls go through `cfd_plot._compat`
  (`figure_set_layout_pad` / `figure_disable_layout`), which also speaks the pre-3.6 Matplotlib
  API — a cluster often *provides* a Matplotlib older than the declared floor.
  `cfd_plot.bars` (`plot_bars`, `plot_bar_comparison`) draws **breakdowns against a Total**:
  series side by side, a category split into components (`Split(value, {part: fraction})` or an
  absolute `{part: value}` dict) stacked in darker/lighter tints of the series colour (never the
  colour itself, kept for undivided bars), each bar's % of its series' Total above it, Total
  last behind a dotted rule (`show_total=False` keeps it as denominator), `sort=`; the Total is
  **always given, never computed** (CFD total ≠ Σ parts — refused if missing). Comparison adds a
  delta panel vs a reference series (relative/absolute, symmetric axis, zero reference = hole).
  Input as nested dicts or a long DataFrame (`bar_data_from_frame`). `plot_bar` is unchanged.
  SciPy is optional (`.[interp]`) and now only serves `interpolate_field2d`.
  `cfd-perf`, `cfd-atm` and `cfd-nozzle` import it *optionally* via their
  `report/_plotting_lib.py` and fall back to plain Matplotlib when it is absent, so they stay
  deployable on their own; `cfd-dispersion` **requires** it for every figure (its calculation
  still runs without it). Note: pandas is a hard dependency (`__init__` re-exports `batch`).
  mypy runs here at `check_untyped_defs` level, not `strict` like the other packages — see TODO.md.
  The former `cfd_plot.dispersion` submodule was extracted into `tools/cfd-dispersion` and rebuilt
  on OpenTURNS; it is gone from here, with no shim.
- **`tools/cfd-dispersion/`** — dispersion laws, Monte-Carlo draws, validation and dispersed polars,
  built on **OpenTURNS** (no SciPy). Input is your law table, `{coeff: {Biais_Type, Biais_M,
  Biais_ET, FE_Type, FE_M, FE_ET}}`. French API and docs, like cfd-perf/atm/nozzle. Layout:
  `00_DOC/` (FR docs 01–05 + `generer_figures.py`), `src/cfd_dispersion/{core,report,figures,cli}/`,
  `batch.py`, and `01_EXEMPLE/` shipped as package data (located via `paths.py`, with its own
  README and five runnable scripts covering every feature). `00_DOC/05_BRANCHER_SON_MODELE.md` is
  the practical one: the law dict, the model function skeleton, the output **column contract**
  (`<coeff>_Biais` / `<coeff>_FE` / `<coeff>`, or a `colonnes=` mapping), the `tirages` dict keyed
  by `(y_key, sweep_key)`, and `batch_plot`'s four dictionaries spelled out key by key.
    - **Two model shapes are accepted** (`core/tableau.py`). Flat columns, or the shape a real
      house model actually has: `plan_croise(Mach=L_MACH, alpha=L_ALPHA, …)` for the crossed call
      plan, and one wide table back carrying flight point, coefficients, arbitrary metadata and the
      **dicts themselves** — `DICT_TIRAGE`, `DICT_LAW_DISPERSION`. `lire_sortie_modele(df)` flattens
      the draw, numbers *distinct* draws by content, and re-reads the laws from the table (refusing
      a table whose rows disagree). Dict columns survive a CSV round-trip: they come back as JSON or
      Python `repr` strings and both are parsed.
    - **The crossing trap, guarded.** A crossed call applies the same draw at every sweep point, so
      each drawn value appears once per alpha. Validating that as-is leaves *D* unchanged but
      inflates n by the sweep length, tightening the threshold by √k: 500 conforming draws pass at
      p = 0.61 and are rejected at p = 8e-7 once crossed over 13 points. Hence
      `unique_par=("tirage",)` on `valider_lot` / `figures_par_pdv`, and
      `validation.verifier_redondance`, which *refuses* a massively redundant group and names the
      remedy — the symptom of the mistake is a rejection, i.e. exactly what the user came for and
      has no reason to doubt. It tests the full component tuple, so a degenerate law (constant by
      construction) never trips it.
    - **`ET` is a half-range, not a standard deviation** — `σ = ET/2` for the Gaussian families.
      This is the single most expensive mistake the model allows, it is invisible on a curve, and
      it is what `core/validation.py` exists to catch. The six families map onto `ot.Dirac`,
      `ot.Uniform`, `ot.Normal` and `ot.TruncatedNormal`; a test pins them against 400 000 draws of
      the old SciPy implementation so the port cannot have quietly changed the physics.
    - **Two OpenTURNS traps, both handled**: `Normal.getRange()` returns a *finite* numerical range
      (≈ M ± 7.65 σ), not the support — so `support()` returns ±inf for type 4, and `plage_utile()`
      is what figures use; and `getSample(n)` returns `(n, 1)`, which broadcasts against a `(npts,)`
      sweep into a plausible-looking wrong `(n, npts)`. One helper, `core/alea.vers_numpy`, flattens
      *and* copies (the raw view is read-only).
    - **Reproducibility is global.** OpenTURNS has no per-call generator, so there is no `rng=` but a
      `graine=`; `core/alea.graine_temporaire` restores the prior state so a seed never costs the
      caller theirs.
    - **Validation is three ordered checks** — support, then moments (against OpenTURNS' *exact*
      truncated moments, not `ET/2`), then Kolmogorov–Smirnov. Each catches what the others miss: a
      truncated law drawn as a full Gaussian passes KS at p = 0.13 but fails support; a bimodal law
      with identical moments and support fails only KS. `valider_lot` corrects for multiplicity
      (Šidák): without it a wholly conforming 12-point × 4-component study comes out clean 3 times
      in 20, with it 19 times in 20.
    - **`superposer_dispersion`** overlays a theoretical band, the per-draw curves, a min/max fill in
      the series' own tint, ±1/2/3σ lines labelled *on* the curve, and a box naming the law. The σ
      labels compute their angle in *display* coordinates and must be placed last, after anything
      that can move the limits. `batch.py`'s `HookDispersion` plugs all of it into
      `cfd_plot.batch_plot`'s `on_before_save`; it is a module-level class, not a closure, because
      `batch_plot` silently drops to `n_jobs=1` when its hook is not picklable.
    - **`hook_dispersion_tableau(df_disperse)` is the short way onto `batch_plot`**: the
      `configuration_dict` carries the *reference* table (the model run once with a neutral draw),
      the hook carries the *dispersed* one, and nothing is pre-shaped. Per figure it reads the
      flight point and the quantity off the `BatchPlotContext` (`y_spec["col_name"]`, not the key)
      and slices the dispersed table **with `batch_plot`'s own filter** — strict equality on the
      flight-point keys and the fixed sweeps — so the subset provably matches the drawn curve, with
      no tolerance to tune. The nominal is read back off the axes and handed to
      `superposer_depuis_tableau` as a two-column DataFrame, so `nominal_depuis_tableau` checks the
      band sits on the draws' abscissa rather than beside it. Three deliberate refusals: a missing
      flight-point *column* (every figure would otherwise get every draw), and a flight point absent
      from the dispersed table — raised on the *first* figure, because two hundred undecorated
      figures read as a model without dispersion (`absent="ignorer"` for a deliberately partial
      study); several labelled curves with no `serie=`. Fold sheets (`fold=`) follow one rule —
      **panels are decorated, overlays are not**: `kind="context"` (one panel per flight point)
      and `kind="y"` (one panel per quantity) each give the hook its own axes and its own
      context per panel, so they slice exactly like an ordinary figure, while
      `layout="overlay"` stacks the whole family on one axes under relabelled curves and is
      left untouched. Compare panels are decorated one call each, for the same reason. On a
      sheet `batch_plot` legends only the first panel when they share labels, so the hook
      passes `legende_=False` where there is no legend to refresh — each panel still carries
      its own parameter box, which is where its own numbers live.
      `lois=` adds the prescribed band over the obtained cloud, which is the only place a model
      dispersing more than asked shows up. `01_EXEMPLE/09_batch_plot_dispersion.py` is the runnable
      version, and README §10.1 the documented one.
    - **`tirer_lot` returns `list[Tirage]`**, not a DataFrame — the shape a model consumes, one
      `DICT_DISP_DRAWN` per element, so the caller just loops. `tableau_des_tirages(lot)` flattens
      it back to the `<coeff>_Biais` / `<coeff>_FE` table (and `tirer_tableau` does both at once),
      which is what CSV, `describe()` and `valider_lot` want. Each draw carries its `numero` in the
      lot, the lot's `graine` and the plan; a lone `tirer()` has `numero=None`. Drawing the lot in
      one go is the only thing a declared correlation and the LHS/Sobol plans can act on — a loop
      over `tirer(lois, graine=graine + i)` gives n independent MC draws and nothing more.
    - **The law of the dispersed coefficient** (`core/combinaison.py`, `loi_combinee`) is what the
      third panel of every draw figure now shows — a computed density, not a histogram. Exact
      whenever the reconstruction relation is affine in (biais, FE) at a fixed nominal
      (`ot.LinearCombinationDistribution` over the two component laws, whatever their families);
      otherwise a 20 000-point LHS smoothed by `ot.KernelSmoothing`. Affinity is **measured**, not
      assumed — three evaluations to extract `(a, b, cst)`, three more to check they hold — so a
      non-affine house convention falls back instead of producing an "exact" law that is exactly
      wrong. Degenerate components fold into the constant rather than entering as Dirac masses.
      A combined law exists **at one point only** (FE multiplies the nominal), so a swept nominal
      is reduced to one abscissa and the figure says which.
    - **`figures_tirage_par_pdv` (`figures/par_pdv.py`) walks the flight points** of a model output
      table and writes, per flight point and per draw, one figure per coefficient plus the matrix —
      returning an *inventory* DataFrame (flight point, draw, figure, file) and closing figures as
      it goes. It reuses `batch_plot`'s **conventions** — the `flight_point_dict` shape, one
      directory per *varying* key, `save_name`/`label`/`unit` — but not the function: its
      `on_before_save` hook fires on a figure it has already built (one axes, one curve per source,
      a sweep on x), and draw figures have no sweep, no curve and three panels. Three deliberate
      behaviours: `max_tirages=15` per flight point (400 draws would mean 400 figures nobody
      reads); the nominal is looked up in the column named like the coefficient, then
      `<coeff>_nominal`, and only if **constant** over the flight point — a varying column is a
      dispersed output, and taking it would centre the law on the draw it is meant to judge; and
      `n_jobs` (process pool on the **default** start method — `fork` on Linux, like
      `batch_plot`; picklability checked up front like `batch_plot`'s hook) because a
      single figure costs ~0.5 s to write — the house font is vectorised glyph by glyph.
      `01_EXEMPLE/sortie_modele.py` is a **hard-coded example of the model output table** (4 flight
      points × 100 draws = 400 rows, one lot replayed at every flight point) that later examples
      build on.
    - **Both walkers take `batch_plot`'s three CLI arguments**, transliterated: `verbeux`
      (`verbose` — the plan panel, the flight-point loop tables, then a Rich progress bar naming
      the flight point and draw in flight), `rapport` (`report`, default **True** — the files
      written, grouped by flight point, with sizes) and `a_blanc` (`dry_run` — enumerate and write
      nothing, cleaning included). The rendering lives in `report/parcours.py`, and the dry run
      composes filenames through the same `_Travail.fichiers_prevus()` the real run uses, so
      `a_blanc=True` provably says what a real run would write (asserted).
    - **`relations={"CN": "-CZ", "CA": "CX1 + CX2"}` gives a law to an output the model does not
      disperse** (`core/relation.py`). The law table covers what the model *consumes*, the output
      table what it *produces*; when the gap is linear, each target gets **both** its laws, derived
      from its sources', plus its drawn components, derived from the row's draw — so it is plotted
      like a declared coefficient, and the model-vs-calcul check then covers the **relation
      itself**. The split differs between the two components: at a fixed nominal a convention is
      `α·Biais + β·FE + cst` (measured, via `decomposition_affine`), so the bias weights are the
      `aᵢ` and the scale-factor weights are **shares**, `aᵢ·cᵢ/c_cible` — hence laws derived **per
      flight point**, from the sources' nominals read out of `reference=`. One term and no constant
      (`CN = -CZ`) is the exception: shares are 1, no nominal is needed, and the law **stays in its
      family** (a `LoiDispersion` with the same type and `ET`); several terms leave the six
      families for a `LoiDerivee` over `ot.LinearCombinationDistribution`. The constant offset is
      chosen so a **neutral draw stays neutral**, and the whole derivation is replayed against the
      relation on fictitious draws before use. Three refusals: a multi-term relation without its
      sources' nominals; a relation that disagrees with the reference's own target column (every
      derived law of that flight point would be wrong, silently); a non-affine convention or a
      correlated law set. `LoiComposante` (a Protocol in `core/loi.py`) is what lets figures,
      validation and the terminal report treat both kinds alike; `LoiCoefficient.en_table()` is the
      inverse of `charger_lois` and **refuses** a derived law, since no `(type, M, ET)` describes a
      combination. In the histogram walker the target's components — which the model never returns
      — are **recomposed** from its sources' with the same weights. `coefficients=` replaces the
      default list (laws + relation targets), `coefficients_en_plus=` adds to it.
      `01_EXEMPLE/sortie_modele_relations.py` + `10_relations.py` are the runnable version.
    - **The nominal comes from a second table, and the model gets checked.** `reference=` on the
      walker is the same model run once with a neutral draw (`tirage_neutre` — `FE = 1` for
      `biais + FE·c`, `FE = 0` for the percentage form, *resolved* from the relation rather than
      hard-coded, since one-versus-zero would null or double a whole study's baseline); its
      `<coeff>` columns are the nominals. The main table's `<coeff>` is therefore the model's
      **dispersed output**, and `figure_tirage(disperse_modele=…)` marks it beside the value the
      package recomputes as `convention(nominal, biais, FE)`, stating whether they agree
      (`comparer_au_modele` / `AccordModele`, relative tolerance 1e-6 against the nominal's scale;
      the parameter box turns red on disagreement, and the walker's inventory carries `calcul`,
      `modele`, `ecart`, `accord`). It is the only check in the package aimed at the *model* rather
      than the draw, and it catches the three silent ones: a different convention on either side,
      a reference the model never saw, dispersion applied somewhere else than assumed.
    - **The polar utilities are table-first too.** `superposer_depuis_tableau(ax, df, x=, y=,
      reference=)` does the grouping (`courbes_par_tirage`), reads the reference curve from a
      DataFrame of the same shape (`nominal_depuis_tableau`, which refuses an abscissa that is not
      the draws') and calls `superposer_dispersion` — fan, min/max fill, darker dispersed mean,
      ±kσ labelled on the curve. Omitting `reference` falls back to the mean of the draws, which is
      right only while the laws are centred: the band then centres on itself and the bias vanishes,
      so it is documented as a trap rather than a default. The band actually drawn now comes back in
      `artistes["objet_bande"]` whether it is theoretical or built from the cloud
      (`bande_depuis_courbes`, in `core/bande.py`, which takes curves you already have), and
      `resume_dispersion` reduces any band to the four numbers a report copies — largest envelope
      and where, max σ, mean-vs-nominal gap. Those three lines are in the parameter box, and the
      fill's legend label carries the headline percentage.
    - **`figures_histogramme_par_pdv` (`figures/histogramme.py`) is the ensemble view**: one figure
      per (flight point × coefficient) over **all** the draws — the realised histogram of the biais,
      of the FE, and of the coefficient the model returned, each against the law that prescribed it
      (the third panel against the *combined* law, which is where a model dispersing more than asked
      shows up). It shares the flight-point plumbing with `figures_tirage_par_pdv` (`_repartir` now
      takes the worker function) and the density panel with `figure_comparaison`
      (`figures/densite.py::tracer_densite_realisee`, law optional). It is also where the
      laws-vs-outputs mismatch pays off: a coefficient with **no laws but an output column still
      gets its histogram**, which the per-draw figure cannot do. It refuses a **crossed** table —
      several rows per draw would mix the sweep into the histogram — naming the column that
      discriminates the duplicated rows.
    - **The law table and the output columns need not name the same coefficients**, and the two
      directions differ. A `CX0` the model *consumes* has laws but no output column: it keeps its
      two component panels — those laws depend on no nominal — and its third says what is missing.
      A `CA` the model *returns* without laws is not plotted by default (the walk follows the laws);
      named in `coefficients=` it still gets a figure — no law means no draw, but there remains a
      nominal and the value the model returned, hence an écart to read. Only a name that is neither
      a law nor a column is refused. An **ambiguous reference** — two `CN`
      values for what `points_de_vol` calls one flight point — also raises, naming the columns that
      would disambiguate, rather than picking one or silently dropping the nominal.
    - **The built-in `CONVENTIONS` are module-level functions, not lambdas**, so a `Tirage` — and
      anything carrying one — survives `pickle`. Before that, `pickle.dumps(tirer_lot(...))` failed,
      which quietly cost a `multiprocessing.Pool` the draws it was being handed and dropped
      `batch_plot` to one core.
    - **The draw figures draw and write in one call.** `figure_tirage(..., chemin=)` and
      `figure_tirage_matrice(..., chemin=)` save through `enregistrer` — **SVG** by default — and
      return `FigureTirage` (`figure`, `axes`, `fichiers`, `coefficients`); the matrix returns a
      *list*, paginating at `MAX_COEFFICIENTS_PAR_FIGURE` = 4 coefficients and numbering files
      `_01`, `_02`… beyond that. Every density panel carries ±1/2/3 σ reference lines
      (`cfd_plot.add_reference_lines`, wrapped as `lignes_reference`) drawn at the law's *exact* σ
      and only where they fall inside the axis, labelled at the foot of the line because the top of
      the panel belongs to the parameter box and the legend; the coefficient panel adds a secondary
      top axis in **% deviation from nominal**. `figure_comparaison`'s third panel overlays the same
      prescribed combined law on the realised histogram, which is where an ET-vs-σ error becomes
      visible on the delivered quantity (±15 % prescribed against ±30 % obtained).
    - **Every figure goes through cfd-plot**, primitive by primitive (`figures/_base.py`, asserted
      by `test_base.py::TestToutPasseParCfdPlot`) — the format of a deliverable is defined there and
      nowhere else. Hence the exported `style` / `nouvelle_figure` / `tracer_ligne` / `enregistrer`.
      `enregistrer` exists because `cfd_plot.save_figure` composes filenames with
      `Path.with_suffix`: a base name as ordinary as `CN_Mach0.85` loses its `.85`, and a whole
      series of flight points silently overwrites one file. It appends a dummy suffix first.

- **`tools/cfd-validation/`** — code-verification helpers (Fortran 77 / C) whose output is
  *traceable evidence*, not just "tests pass": Rich FR terminal report (no bold,
  `CFD_VALIDATION_GRAS=1`), full text log, CSV/JSON, `cfd-plot` paper figures. Restarted from
  scratch on 2026-11-14 (the former f2py table-readback package is gone from the working tree,
  still in git at `ffa03b60`). Report rigour targets DO-178C / ECSS-E-ST-40C & Q-ST-80C /
  NASA-STD-7009A / IEEE 29119-3; `00_DOC/01_PRINCIPE.md` maps each requirement to the piece that
  answers it (section numbers only where certain — DO-178C §11.13–11.16). Layers `core` (NumPy
  only) → `data` → `engine` → `report` → `cli`, AST-enforced (`tests/test_architecture.py`);
  `integration.py` is the façade outside the layers. mypy strict. First control (then table reading, table bounds and table interpolation, below):
    - **Integration test** — `valider_integration(reference, test, entrees=, sorties=, …)` /
      `cfd-validation integration REF TEST --config X.yaml` (exit 0 conform, 1 input error,
      2 non-conform). Rows are paired **on input values** by default (order may differ;
      missing/extra rows reported; duplicated keys paired in order and flagged), or by position
      with inputs *checked* (diverging pairs are not compared); with no inputs declared (outputs
      only) position is the only mode — unchecked, warned about, no attribution nor figures 04–06. Criterion
      `|t − r| ≤ atol + rtol·|r|`, reference is the oracle; NaN==NaN is identical, NaN vs number
      is `NON_FINI` with **infinite margin**. Per value: Δ, rel, **ULP** (`core/ecarts.py` maps
      floats to `2⁶³ ± magnitude` so −0/+0 share a key), **margin = Δ/tolerance**. Every
      tolerance carries origin (default/declared) + justification; defaults are flagged as
      unjustified. **Attribution**: per input, failure rate per level (≤ 12 distinct values, else
      8 quantile bins) + Cramér's V; rows missing from the test count as failures (a crash is the
      most localised failure). Pieces: `integration.log` (complete, written last with SHA-256 of
      every other piece, trailing spaces stripped), `resume.json`, `lignes.csv`, `ecarts.csv`,
      `FIGURES/` (`01_synthese_sorties` one row per output, `02` 12 panels/page, `03` CDF 7
      curves/page, `04_marges_<k>_<sortie>` only for failing outputs by default — `<k>` is the
      output rank so CN/Cn don't collide on case-insensitive disks —, `05`/`06` inputs sorted by
      `ResultatIntegration.entrees_par_pertinence()`; margin on symlog axis linear in [−1, 1];
      tick labels are *pure* mathtext
      because TeX Gyre Termes lacks Unicode superscripts — tests run figures with
      `UserWarning` as error to catch missing glyphs — deprecations excluded, since
      pyparsing ≥ 3.3's `PyparsingDeprecationWarning` is *also* a `UserWarning` and matplotlib 3.9,
      the last on Python 3.9, raises it on every mathtext render). Scales to 10 inputs × 15 outputs
      (`tests/test_grande_table.py`): the terminal row table keeps the inputs that fit, most
      failure-linked first, and names the hidden ones; the log widens itself
      (`largeur_journal`) so nothing is cropped. Content SHA-256 of both tables via
      `pd.util.hash_pandas_object`. CSV read back exactly (`float_precision="round_trip"`
      before pandas 3, default after). Example (moved to `tests/EXEMPLE_INTEGRATION/`, test fixtures,
      not copied by `cfd-validation exemple`, which copies **only** `MODELE_AERO/` into DEST, default `.`):
      `01_test_integration.py` (dummy aero
      model, 462 cases, scenarios identique / arrondi / regression), `02_grande_table.py`
      (10 inputs × 15 outputs incl. CN/Cn and CM/Cm, 3 000 cases, regression tied to
      `braquage_profondeur ≥ 15`), `INTEGRATION.yaml`,
      `RUN_EXEMPLE.sh` (uses `python -m cfd_validation`).
    - **Table-reading test** (second control) — `valider_lecture_tables(tables, evaluer, defauts,
      combinaisons=…, sortie=…)` (`00_DOC/03_LECTURE_TABLES.md`): calls the code on every node of
      every table (1D…5D) and compares the value it read — a **probe** written in the Fortran right
      after each table lookup — to the table itself (the oracle, read from the COMMON the BLOCK DATA
      fills, never a separate copy). `TableReference(nom, valeurs, axes={col: grille}, sonde,
      vers_entrees=, fixes=, rtol/atol/justification)`; default criterion bit-for-bit (weights are
      exactly 0/1 on a node), declared tolerances flagged as such. **Orientation = declaration order**
      (axes in Fortran index order, shape checked, a permutation suggested on mismatch — a *square*
      table cannot be checked by shape, the values reveal a transposition). Nodes walked in Fortran
      memory order (first index fastest = `DATA` order). Point built as `defauts` → `fixes` → table
      columns (directly when named like an input, else `vers_entrees(df_axes) -> {input: values}`,
      the inverse relation; an axis that is not an input without it is refused). `combinaisons`:
      every node replayed for the product of the values of inputs the table neither drives nor
      fixes (combination 0 = defaults); `BilanTable.dependances()` names the input whose failure rate varies across its values (over the full product, combination 0 excluded — a default outside the combined values would otherwise get a rate of its own), else "lecture fausse". Proven on the real compiled code with 3 injected Fortran faults (wrong grid for CY; CX probe after the propulsion increment — passes at defaults, caught only by combinations as « dépend de ipropu »; DM/DN swapped at the 5D call). A NaN probe = NON_FINI.
      **Computed axes** (user request: inverting arg.table → arg.input is often too painful, the
      model computes the axis with `if`s) — `TableReference(dependances={"eta_tab":
      Dependance(entrees=("eta", "mach"), relation=f | sonde="col", libres=, bornes={"eta": (lo,
      hi)}, tolerance=, points_balayage=65)})`: declare what the axis depends on (the **direct**
      relation in Python, or a probe where the code returns the axis it computed — the latter trusts
      the code's computation, only the reading is judged; both behaviours tested), and
      `core/resolution.resoudre(f(x, index), cibles, bornes, depart, tolerance)` finds the inputs
      for every point (nodes, faces, cell points, polars) — `engine/dependances.py`, called from
      `injection.piloter(..., evaluer)`. **Multiple solutions rule: closest to the model defaults**
      (distance in fractions of the search bounds): 1 eq/1 unknown = scan (65 pts) + nearest
      bracket + bisection to adjacent floats (discontinuities → unresolved, residual check); k×k =
      damped Newton (FD Jacobian, pinv) from defaults then a start grid for unresolved points only;
      more unknowns than equations = move k at a time (each subset, closest kept), the rest at
      default, Newton on all as fallback. Default libres = entrees not piloted/fixed; the other
      entrees are **held** (piloted at their value, so combinations skip them); axes sharing libres
      form one system. Unresolved points → `ErreurTable` naming distinct axis values (never silently
      skipped). `resume.json` key `axes_calcules` (not `dependances`, taken by combination
      attribution); report « eta_tab = f(eta, mach) (résolu) »; inspection details. Example
      `tables_modele.declarer_dczr_dependance` (`alpha_rad = alpha / DEG`, outside
      `declarer_tables`): **bit-exact** on the 49 nodes where the inverse needed rtol 1e-12; DCMG by
      dependance hits the φA = −180° cut (1050/5250 refused) — polar singularities stay
      `vers_entrees`' job. Doc `00_DOC/03_LECTURE_TABLES.md` §4. Tests `tests/test_dependances.py`
      (fake code with `if`s, relation & probe forms, the three table tests, polars).
      **N/TX/T tables** (user request: the format of their real code) — `TableReference.depuis_ntx(nom,
      nt, tx, valeurs, axes=…, **kw)`: `NT(K)` points per parameter, `TX(K, J)` grids with the
      **parameter as first index** (row padded past `NT(K)`, ignored), `T(N1…Nn)` values (exact dims, or
      larger: `T[:N1, …]` read); mismatched counts / `NT(K)` past `TX` or `T` refused and named; a grid
      read as a column fails `TableReference`'s monotonicity check. **Reading conditions** (user
      request: a table valid only on an input range, the range counterpart of `fixes`) —
      `TableReference(conditions={"mach": "> 0.8"})` or a list (AND), comparisons `> >= < <= == !=`
      to a number, parsed without `eval` (`core/conditions.py`); judged on the **injected point**
      (`engine/injection.dans_condition`, `Appel.dans_condition`): points outside are called but
      **not judged** — removed from `resultats`, counted `n_hors_condition` (all three engines,
      `resume.json` `conditions`/`hors_condition`, report « lue si … — N nœuds hors condition »); a
      bounds face left empty becomes `HORS_CONDITION` and joins `non_testees`; polars drop curves
      entirely outside (`courbes_hors_condition`) and hatch the conditioned abscissa (« Hors
      condition », `Polaire.domaine_condition`, consigne label hidden on that side); a condition on an
      input the table does not drive must hold at its injected value, else refused (« fixer … dans
      fixes »); combinations outside the condition are simply masked. Tests: `tests/test_conditions.py`.
      **Absolute-value axes** (user request: many real tables are in |α|, |β|, |δm|, declared once) —
      `TableReference(absolus=("alpha", "beta", "dm"))`: axis named like the input, grid ≥ 0 (refused
      otherwise); `engine/injection.deplier_absolus` repeats every point for each sign combination (`+`,
      `−alpha`, `−beta`, `−alpha −beta`…, first axis fastest, `0.0 − x`, a zero node has no mirror) and
      signs the axis column **before** injection (`vers_entrees` gets the signed value); the oracle stays
      on |x|; results gain a `miroir` column (axes keep table coordinates), `Combinable.echecs_par_miroir`
      → `resume.json` `miroirs` and report `lignes_absolus` (« le résultat dépend du côté joué » = ABS
      forgotten). Min side of a grid starting at 0 is implied `inatteignable` (`consignes_axe`; a single
      consigne string then means the max side; an explicit min other than inatteignable refused); a grid
      starting above 0 keeps its min face, clamped at 0. Polars along an absolute axis run −max…+max
      (`Polaire.miroir`): negative half tinted `ZONE_MIROIR` « Miroir : lue en |β| », symmetry axis
      dash-dot at 0, image nodes hollow (source `miroir`), out-of-bounds zones mirrored (centre band when
      the grid starts above 0); as a condition, `Polaires(noeuds=)` accepts opposites of nodes. Bounds
      figure ranks points by (face, point), not position. Absolute **and** unit-converted (table in |β| degrees, code in radians, user request): axis `beta_deg` declared absolute + `vers_entrees` = `radians` of the already-signed column, justified rtol 1e-12 — `tables_modele.declarer_dcxb_radians` (outside `declarer_tables`), proven on the compiled Fortran behind a radians→degrees wrapper. Tests: `tests/test_absolus.py`.
      Layers: `core/noeuds.py`, `data/tables.py`, `engine/lecture_tables.py`,
      `report/lecture_tables.py` (coordinates of a failing point in **one** column so 5D fits 80
      cols; one justification footnote per distinct tolerance), `report/figures_tables.py` (one
      panel per table, 6/page: x = node rank, y = value, blue dots = table, vermilion crosses = code
      for all combinations, ring = out of tolerance, triangle = probe not reached, thin lines at
      changes of the slowest axis; crosses always on top and smaller than the dots so each keeps a blue
      rim — user request: the crosses must stay visible on dense tables —, only distinct (node, value)
      pairs drawn, > 2000 markers rasterized; **SVG only** by default, `FORMATS_TABLES`, user request),
      façade `lecture_tables.py`. Pieces: `TABLES/`, `RESULTATS/` (`valeur_TAB`, `valeur_CODE`,
      `ecart`, `ulp`, `marge`, `statut`, `conforme`, reals written shortest-exact — `0.3`, not `0.29999999999999999`, same double; `data/lecture.ecrire_csv`, all four controls, `tests/test_ecriture_csv.py`), `FIGURES/`, `resume.json`,
      `lecture_tables.log` (SHA-256 of the others). Tests: `tests/test_lecture_tables.py` (fake
      Python "code", no compiler, incl. 5D).
    - **Table-bounds test** (third control) — `valider_bornes_tables(tables, evaluer, defauts, ecart=0.10,
      ecarts=, consigne_defaut="sature")` (`00_DOC/04_BORNES_TABLES.md`): beyond each table's bounds,
      does the code saturate or extrapolate as the declared **consigne** says? Consigne lives in
      `TableReference(bornes={"alpha": "extrapole", "alphat": ("inatteignable", "extrapole")})`
      (`sature` / `extrapole` / `inatteignable` — a side no input can reach, e.g. alphaT < 0 from
      acos, declared, not tested, reported), so one declaration serves both table tests. Points: one
      **face** per axis and side (user decisions: faces only, no corners; no IERR-flag check), the axis
      at `ecart × (max − min)` beyond the bound (fraction of the *span*: « 10 % of the bound » means
      nothing for α ∈ [−20, 20]), the other axes on all their nodes. Oracle `core/bornes.interpoler`:
      multilinear with a per-axis-per-side rule (t clamped or left outside [0, 1]), checked against an
      exact multilinear function. Every face is also compared to *both* consignes → **observé**
      (sature / extrapole / indiscernable when the last cell is flat / ni l'un ni l'autre / sonde non
      atteinte): failures read « attendu sature, observé extrapole ». Default tolerance: bit-for-bit
      on saturated faces, rtol 1e-12 on extrapolated ones (oracle may order operations differently);
      a table's declared tolerance wins. `engine/injection.py` (`piloter`: defaults → fixes → table
      columns / `vers_entrees`) is now shared with the reading test; `report/lecture_tables.
      ecrire_journal_rich` is the shared journal writer. Layers: `core/bornes.py`,
      `engine/bornes_tables.py`, `report/bornes_tables.py`, `report/figures_bornes.py` (x = points face
      after face, face labels `alpha+ E` in vermilion when failing; blue = expected, grey rings = the
      *other* consigne, crosses on top — crosses landing on grey rings = wrong consigne), façade
      `bornes_tables.py`. Pieces: `RESULTATS/` (`valeur_ATTENDUE/SATURATION/EXTRAPOLATION/CODE`),
      `FIGURES/synthese_bornes*.svg`, `resume.json` (recap-compatible `tables[]` keys),
      `bornes_tables.log`. Proven on the real code with an injected `CHERCH` fault (upper side ignores
      the consigne): the 7 extrapolated upper faces fail « observé sature » while the reading test
      stays conforme. Tests: `tests/test_bornes_tables.py`.
    - **Table-interpolation test** (fourth control) + **polars** — `valider_interpolation_tables(tables,
      evaluer, defauts, fractions=(¼,½,¾), centres=True, polaires=, libelles=, superposer=True, n_jobs=)`
      (`00_DOC/05_INTERPOLATION_TABLES.md`): between nodes, does the code return the table's
      **multilinear** interpolation? Groups: one per axis (axis at each fraction of each cell, other
      axes on all nodes) + `centres` (every cell centre, all axes at ½ — the only place a missing cross
      term shows: a sum of 1D interpolations is exact whenever one axis sits on its lower node). CSV
      carries `maille` in 1-based Fortran indices (`3-4`, centres `2-3 4-5`). Oracle =
      `core/bornes.interpoler`; **observé** = linéaire / palier (code equals a cell corner) /
      indiscernable / ni l'un ni l'autre / sonde non atteinte; default tolerance rtol 1e-12. The
      evaluator call is now shared by all table tests (`engine/injection.appeler`). **Polars** (user
      request, qualitative, no verdict — they show all three table tests at once): per table and
      abscissa, the code called densely (`core/mailles.abscisses_polaire`: nodes, 7 pts/cell, 10 %
      beyond each bound except `inatteignable` sides) for every condition (other axes on nodes),
      drawn by **`cfd_plot.batch_plot`** (`report/figures_polaires.py`): sources `code` (vermilion
      line) and `table` (blue dots), abscissa in `sweep_dict`, other axes in `flight_point_dict`
      (1D tables get a dummy constant key, batch_plot needs one), `fold` overlay (`FoldSpec(kind=
      "context", layout="overlay", over=(axis,), folder="SUPERPOSITION")`) for the superposed sheet, plus
      (user request, `cote_a_cote=True`, script `--sans-cote-a-cote`) a `layout="subplot"` fold under
      `COTE_A_COTE/` (one panel per condition value, ≤ 3 cols, ≤ 9 panels/sheet, shared scales, bold
      suptitle + grey per-panel conditions); **every code curve is labelled in the right margin** (user
      requests: colour-blind / B&W print, legend kept; then labels moved off the plot area) by
      `_etiqueter` — « Code », or the condition value on the overlay — facing the curve's last
      visible point with a thin leader (`annotate`, text at axes x = 1 + 6 pt, y in data + a point
      offset, so layout resizing keeps it aligned), close ends spread ≥ one text line apart in
      order; returns the labels' width in points so the overlay legend sits beyond them
      (`bbox_transform` + `ScaledTranslation`); measure with `Text.get_window_extent` — the
      annotation's own extent includes the leader; it forces `ax.get_xlim()/get_ylim()` first since
      autoscale is lazy and `transData` is stale otherwise;
      hook `HabillagePolaire` (frozen dataclass → picklable, `n_jobs` keeps its pool) greys the
      out-of-bounds zones with the declared consigne (« Saturé » / « Extrapolé », under the curves), draws a light major + dotted minor grid, rebuilds legends and French titles (capitalised — user request, also on the 01/02 synthesis figures; header on every polar = bold black title « X vs. Y » + grey non-bold subtitle with the conditions — user preference for all figure titles); call
      wrapped in `mpl.rc_context()` since batch_plot's `use_style` is global. `data/polaires.Polaires`
      (abscisses, noeuds kept when the axis is a condition, superposer) restricts them; > 200 curves
      is refused (a 5D table at defaults would be 3 125) — a guard, `courbes_max=` (exported `COURBES_MAX`,
      script `--courbes-max N`) raises it. `tracer_polaires_tables` draws them alone.
      Proven on the real code with two injected Fortran faults: `CHERCH` T = 0 in-grid (palier) —
      2D/1D tables pass tests 1–2, only test 3 catches them (DCMG caught everywhere: the polar
      round trip lands just under nodes); `INTE2D` without cross term — CL passes tests 1–2, fails
      32/36 centres. Tests: `tests/test_interpolation_tables.py`.
    - **Formulas test** (fifth control, user request: « vérifier que les formules attendues sont
      celles codées ») — `valider_formules(formules, evaluer, points, symetries=, domaine=)`
      (`00_DOC/06_FORMULES.md`): `Formule(nom, sortie, attendu=lambda d: …, expression=, famille=,
      rtol/atol/justification)` — `attendu` gets the evaluator's whole frame (inputs, outputs, **probes**)
      and is the oracle, written from the spec; `Symetrie(nom, transformation={col: −1} | callable,
      parites={out: ±1}, fixes=)` checks `s(S·x) = p·s(x)` with a second call at the mirror (`0.0 − x`,
      no −0). Default tolerance bit-for-bit (`TOLERANCE_FORMULE`/`_SYMETRIE`); one control per formula
      and per (symmetry, output); failures **attributed** to inputs via the integration test's
      discretisation + Cramér's V (≥ 0.3, `Dependance(entree, v, niveau, taux, taux_ailleurs)`); a NaN
      probe against a finite output is NON_FINI. Points: `core/tirage.tirer_points(bornes, n, graine=)`,
      Latin hypercube, int bounds = balanced ints. Layers `core/tirage.py`, `data/formules.py`,
      `engine/formules.py`, `report/formules.py` (sections like the table tests; failing point shown by
      its linked inputs only), `report/figures_formules.py` (`01_synthese` stacked identical/tolerated/
      failed bars per control + max ULP; `02_marges`; `03_echec_<k>` vs each input — **bit-for-bit
      controls are drawn in signed ULP**, symlog, since their margin is infinite at the first
      discrepancy; > 1000 markers rasterized), façade `formules.py` (`RESULTATS/<NN>_<ascii name>.csv`
      via `nom_fichier`, `POINTS.csv`, `resume.json` with `controles[]`, `formules.log`). Model side:
      `VALIDATION/formules_modele.py` (byte-identical in production, the file to rewrite for another
      code): CX/CY/CZ reconstruction from probes, Cl/Cm/Cn transport written with `ULREF = 1/LREF`
      like AERINI (bit-exact on 4000 points; dividing gives ≤ 128 ULP), lateral (β, yg, δn; yref = 0)
      and longitudinal (α, zg; δm = δn = 0, zref = 0 — DCMG couples α and β) symmetries with a
      justified `1e-14 + 1e-12·|r|` (mirror cell weights 1 − t: ≤ 4.4e-16 measured), points in
      `BORNES` + `DOMAINE_INIT` (init args vary too). Script `VALIDATION/04_FORMULES/04_formules.py`
      (`--points`, `--graine`, `--defaut` = ΔCX_prop added twice with Cm/Cn re-transported → only CX
      fails, attributed to ipropu V = 1), `VAL-FOR-04`; the integration test became **06**
      (`06_INTEGRATION/06_integration.py`, `VAL-INT-06`, user request — first 05, then swapped with dispersion). Proven on two compiled Fortran
      faults (`test_formules_faute_fortran_detectee`): Cn transport sign → Cn formula only (still odd);
      `VG(5) = ABS(DN)` → lateral Cm symmetry only (probes reproduce the wrong read). `recapituler.py`
      reads `controles[]` (`k/n contrôles, N points`). Tests: `tests/test_formules.py` (fake code).
    - **`01_EXEMPLE/MODELE_AERO/`** — a real Fortran 77 code wrapped for Python, the bench
      the validation runs on (package data, explicit globs in `pyproject.toml`; the built `*.so`
      and `SORTIE/` are never shipped nor copied by `cfd-validation exemple`). The user retypes this
      by hand on an **air-gapped machine**: short files, no cleverness in what they must write; a
      test bounds the length of the wrapper files. `DOC/CARTE_MENTALE_A3.pdf` is the one-page A3 map
      (source `DOC/carte_mentale_a3.html`, rebuilt with headless Chrome — command in its header;
      update it when a file or a command it names changes).
      **`SOURCES/`** holds **all the physics** (user decision: damping, forces and flight domain moved
      out of Python into the fictitious Fortran). `aero_dim.inc` (COMMON /AERTAB/, /AERTB5/…, per-axis
      consignes `ISATU`/`IEXTR`), `aero_probe.inc` (/PROBE/ `VALID_TAB_*`, /PRBDSP/ `VALID_DSP_*`),
      `aero_tables.f` (BLOCK DATA, **generated** by `OUTILS/generer_tables.py`, `--verifier`),
      `aero_interp.f` (bilinear + generic `INTETX` on N/TX/T tables, ND ≤ 6; weights `(1−T)`/`T` so nodes
      come back bit-exact), `aero_modele.f`: `ENTRY AERINI(XREF,YREF,ZREF,LREF,SREF)`, `AERCFG(BIAICX)`,
      `AERDSP(12 biases/factors)`, `AERCAL(MACH, ALPHA, BETA, XG, YG, ZG, IPROPU, DM, DN, P, Q, R, ALPHAP,
      BETAP, VIT, PDYN → CX…CN, CLP, CMQ, CMAP, CNR, CNBP, FX…MZ, IDOMAI, IERR)`. `CL, CM, CN` are **static**; `FX…MZ` use the totals
      with damping (user decision). IERR: 1 not initialised (init entries have no return code),
      2 out of grid, 3 ipropu, 4 speed ≤ 0. 15 tables: six 2D, five 1D damping, 1D propulsion ΔCX on a
      narrower grid, `TDCZR` (α in radians), `TDCXB` (|β|, read only for Mach > 0.8), 5D `TDCMG` in polar
      angles (N/TX/T, 6×5×5×7×5). Sources must stay **ASCII**. No Makefile, no Fortran tests (user
      decision).
      **`PYTHON/`** — root: `construire.sh` (one `python -m numpy.f2py -c`, no `--backend`; the bare command
      unless `FC`/`FFLAGS` are set — forcing `--fcompiler`/`--opt` broke the link on the user's machine;
      writes `<NOM>.compilation.log`), `modele_f2py.py` (`ModeleF2py`, generic: argument names parsed from
      f2py docstrings, init phases re-called when their args change, probes reset to NaN, `lire("bloc.var")`,
      `BORNES`/`COMBINAISONS` machinery; knows nothing of dispersions — a test greps it), `calcul_yaml.py`
      (YAML flight points → CSV, either layer). Then three directories (user design):
      `1_ELEMENTAIRE/modele_aero_elementaire.py` (`ModeleAeroElementaire`, ~70 lines, configuration only: name,
      version, module, phases, probes, `FICHIER_DEFAUTS`, `FICHIER_CALCUL`, `DISPERSIONS`;
      `calcul_aero_elementaire(df, n_tirage=None, *, graine, methode, csv)` in Fortran args) — **what
      `VALIDATION/` calls**; `2_SURCOUCHE/modele_aero.py` (`ModeleAero`) has the **standard form, the same for every
      code** (user decision): 19 inputs `Mach, Altitude_m, alpha_deg, beta_deg, DL, DM, DN, P_deg, Q_deg, R_deg,
      alpha_point, beta_point, xcdg, ycdg, zcdg, iPropu, PP1–PP3` (CDG in **m from the nose, FRD**, `xcdg` < 0), 26
      outputs `CA CN CY Cl Cm Cn`, the **5 dampings `Clp CYr Cmq CNq Cnr`** (user definition: roll by P, side force
      and yaw by R, normal force and pitch by Q), `Cmap Cnbp`, `*_tot`, `Fx…Mz`, `iDomai` (moments at the
      CDG), then elementary columns prefixed **`elem_`**. Per code only `X_NEZ` (nose in the Fortran frame, 4.9),
      `DOMAINES`, `ETATS`, `PARAMETRES_IGNORES`, `SORTIES_NULLES` (here `CYr`, `CNq`: not in the fictitious Fortran,
      returned 0 and said on screen), `vers_elementaire`, `vers_sorties`; atmosphere by **cfd-atm** — **what
      `CARACTERISTIQUE_MODELE/` calls**. Both classes take `verbose=True` (constructor or call):
      `cfd_validation.SuiviCalcul` (`report/suivi_calcul.py`, `report/banniere.py`) prints the ASCII-art name + version
      once per model, the plan, a progress bar and the domain/error tally; tests and loops pass `verbose=False`.
      `3_DONNEES/` (`defauts_init.yaml`, one section per init phase;
      `defauts_calcul.yaml`, per AERCAL arg `{defaut, min, max, combinaisons}`, `combinaisons: non` = never
      discretised; `lois_dispersion.yaml`).
      **`OUTILS/`**: `charger_modele.py` (`charger_modele(path) -> Modele`, standalone, real path or link: reload on
      content change, several same-named models side by side, never touches the caller's `sys.modules`);
      `generer_tout.py` writes the nine files of a new code from the compiled module
      (`--module --calcul --init --lois --nom`), one `generer_*.py` per file (without options: rewrites the
      file in place identically — shipped files are drift-tested; `--ecraser` needed to replace a differing
      one), templates in `OUTILS/gabarits/`, `verifier_modele.py` (three directories vs compiled module; exit
      1 names what is missing), `generer_libelles.py`, `domaines_validite.py` (valid domain per AERCAL arg),
      `inspecter_modele.py`. `CMakeLists.txt` is only a front door over the scripts (`cmake.sh CIBLE`;
      `FC`/`FFLAGS` passed only when given).
      **`VALIDATION/`**: one directory per test + `RUN_VALIDATION.sh` (each test runs in its own directory,
      pieces in `<TEST>/SORTIE/RUN_VALIDATION/`, then `recapituler.py` → `SORTIE/RECAP.txt`; exit 0
      conform, 1 usage error, 2 non-conform). To rewrite for another code: `tables_modele.py` (15 tables,
      consignes, polars, labels), `formules_modele.py` (50 controls: 26 formulas bit-for-bit, 24 symmetry;
      forces' mirrors use `atol` 1e-10, coefficient × pdyn·sref), `dispersion_modele.py`,
      `06_INTEGRATION/REFERENCE/*.csv`. `--combinaisons [N] [VAR=N]` on tests 01–03 reads
      `defauts_calcul.yaml`; an odd level keeps the default in the product, which attribution needs.
      `VALIDATION_PRODUCTION/` is the **deliverable copy** without the `--defaut` options, kept in sync by
      hand (tests compare tables, launcher, and byte-identical shared files).
    - **Call volume** — every call of the three table tests is kept in memory (1–2 GB per million): test 03
      with `--combinaisons 3` asks for 7.7 million. There is **no cap** (user decision, a guard was removed);
      run these suites one heavy process at a time, under a memory limit.
    - **Dispersions** (`00_DOC/08_DISPERSIONS.md`; student-rocket project). Biases and factors are drawn
      **outside the model** (cfd-dispersion) and passed to AERDSP; AERCAL applies `c' = B + F·c` right
      after each table read, bracketed by two probes: `VALID_DSP_<C>_NOM` (the **nominal** just before —
      not necessarily the table value) and `VALID_DSP_<C>`. All the handling is in the package, the
      scripts keep one line (user decision): `Dispersions(yaml)` (`data/dispersion.py`,
      `engine/dispersion.py`; cfd-dispersion imported lazily) reads laws + `arg_biais` (null = factor only)
      / `arg_fe`, `completer` (adds the neutral draw, computed from the convention, never written),
      `croiser(df, n, graine=, methode=)` (draw outer loop, same lot at every row, column `tirage`),
      `vers_cfd_dispersion` (renames `bcx…` to `<C>_Biais/_FE`, on demand, no duplicated columns),
      `Dispersions(None)` = model without dispersion. `valider_dispersion(dispersions, evaluer,
      points_de_vol, …)` = test 05: C1 drawn laws (Šidák), C2 laws **applied** ((B, F) identified per draw
      by least squares on the probes), C3 identified = drawn, C4 response bit-for-bit, C5 delivered
      quantity vs `loi_combinee`, C6 neutral draw changes nothing + nominal independent of the draw.
      Flight points must read every coefficient, non-zero and varying (refused otherwise). With `tables=` and
      `defauts=`, dispersed polars (`engine/polaires_dispersion.py`, no verdict): test 03's polars with the
      fan of the first `n_polaires` draws through cfd-dispersion's hook (`serie=` is the curve **label**,
      not the config key); side-by-side panels get a common `ylim` *before* the hook since batch_plot syncs
      limits before hooks. A code compiled with FMA misses C4 by 1 ULP: declare `rtol=2.3e-16`. In the
      symmetries of test 04, the biases that break them are pinned to 0 — a bias is an asymmetry.
    - **Inspection page** (user request: two goals — a support to *look at* the model, then an
      official deliverable on an imposed template, still to do; HTML inspection first, generic) —
      `ecrire_inspection(tables, chemin, lois=, libelles=, verifications=, metadonnees=, date=)`
      (`inspection.py` façade, `00_DOC/07_INSPECTION.md`): **one self-contained HTML file**, no
      network, classic `<script>`s on a `CFDI` namespace (Firefox refuses `import` in `file://`),
      data inlined as JSON with every `<` written `\u003c`; `date=` makes it byte-reproducible.
      Not a control, nothing judged. Per table: 1D cut (abscissa, one curve per node of a second
      axis, other axes on node sliders or free interpolated values; beyond bounds ±10 % with the
      *declared* consigne — `inatteignable`/undeclared sides never extended; `absolus` axes
      mirrored; reading conditions hatch the abscissa / fade curves « (non lue) » / warn on a fixed
      axis; dispersion band ±kσ or support), coloured numeric grid (click → cut), details (axes,
      consignes, inversion, tolerance, SHA-256, checks). View state lives in the URL hash
      (`#page=table&t=CX&bande=2&p.mach=0.95`) → headless-Chrome screenshots. Layers:
      `core/lois.py` (the six cfd-dispersion law families without OpenTURNS — σ declared = ET/2 vs
      the truncated law's own σ, support, density; matched against OpenTURNS when installed),
      `core/singularites.py` (« nœuds à regarder »: residual vs the neighbours' line, scaled by the
      axis median residual floored at 1e-4 × range, **min over axes** — a typo deviates in every
      direction, a transonic bump only along Mach; measured on the 10 tables: 1 false positive,
      ×10 and sign flips found 8/10; border nodes judged by other axes only, corners never),
      `data/lois.py` (dict or YAML `{convention, lois}`, `arg_biais/arg_fe/table` keys),
      `data/verifications.py` (any `resume.json`; table tests recognised by content —
      lecture failing nodes from `RESULTATS/<T>.csv` `noeud` column, bornes faces, interpolation
      groups; each result tied to its table version by `sha256_table` = `empreinte_table`, shown ≠
      when different), `engine/inspection.py` (strict JSON, Fortran order), `report/inspection.py`
      (assembly, mathtext → HTML), `report/inspection_web/` (package data; JS `00`–`40` DOM-free,
      `90_main.js` UI). The page's interpolation is the bounds oracle's, checked against
      `core/bornes.interpoler` via node (`tests/inspection_js/executer.js --oracle`). Example:
      `OUTILS/inspecter_modele.py` (CMake target `inspection`, → `SORTIE/INSPECTION/`, reads the last
      campaign's `<TEST>/SORTIE/RUN_VALIDATION` by default). Tests: `tests/test_inspection.py`,
      `node tests/inspection_js/executer.js`, `test_modele_aero.py::test_inspection_du_modele`.
    - **`01_EXEMPLE/MODELE_AERO/CARACTERISTIQUE_MODELE/`** (user request: the student rocket's
      « carte d'identité », a *functional* validation — does the model describe a rocket that is
      stable, trims, manoeuvres?). `caracteriser.py [--rapide] [--sections A…J] [--vehicule Y]
      [--sortie D] [--sans-cao] [--jobs N]` → `SORTIE/<section>/` (SVG+PNG), `CARTE_IDENTITE.html`,
      `RESUME.txt` (no PDF: the report is composed in the site; the script's own PDF was dropped, user request). **Calls `calcul_aero` only, imports
      nothing from `VALIDATION/`** (user rule: validation checks the code, this looks at the rocket).
      Non-aero data in `vehicule.yaml` (configurations mass/CDG mm/inertia/ipropu, `gouvernes`
      stops, `structure.nz_max`, `propulsion`, `maquette` read with cfd-trajcast conventions +
      `x_modele`, `etude` grids): every section optional — missing data is a **warning** and the
      script goes on without the dependent figures (tested with a YAML reduced to mass + CDG).
      **`vehicule.yaml`, figures and site are in FRD with the origin at the nose** (user rule: x < 0 along
      the body); the same frame as `calcul_aero`, mm → m aside (a positive `xg_mm` is dropped with a
      warning). **Any model can be plugged in** (`INTERFACE.md`, runnable `EXEMPLE_EXTERNE/`): `--modele DIR |
      file.py:function` or the YAML's `modele:` section, one function df → df of the standard form
      (`carac/modele.py`); `carac/aero.py::NOMS` is the only map to the internal short names.
      `carac/contrat.py` checks the conventions on the model's *answers* before any computation (forces vs
      coefficients, moment transport when the CDG moves 1 cm, damping in rad and L/2V, row order) and names
      the likely mistake; exit 2, `--controler` runs it alone, `--passer-outre` continues, `--tolerance T`
      widens the relative 1e-4 (a *constant* ratio like 1,001 × is a sref/lref mismatch, not rounding).
      **Everything is written for a complete model** (user rule: the Fortran and tables are fictitious and
      incomplete): all 13 coefficients go through B and C and the site, `modele.coefficients_en_plus` adds
      more (required then, `<nom>_en_plus` save names), and a quantity that is all-zero or all-NaN is named
      in the bilan (« identiquement nul, sans figure », `Atelier._vides`) instead of plotted; the
      short-period and yaw modes include `CNq` / `CYr`. **Drawn nose-left** everywhere (user convention: `silhouette.dessiner` inverts x, the stability diagram's position axis too).
      Vocabulary (user request): braquage *en tangage* / *en lacet*, never profondeur/direction.
      Sections: A identity sheet + `idomai`
      strips; B all coefficients + Cz/Cx/finesse vs α, vs β at `etude.alpha_derapage`, vs M (`03_MACH`, CA0,
      transonic zoom), M × α maps (+ delta); `Cn` saves as `Cn_lacet` (CN/Cn collide on case-insensitive
      disks, refused by `_vides`); C control surfaces, all coefficients vs δm and δn (δn has
      no effect on Cn in this model — warned; α polars **folded by δm**, multiples of 5° within the
      stop, only for quantities δm measurably moves — here Cm alone, the others named in the bilan;
      an `Encart` pushes a legend of > 5 entries outside the axes); D CNα/Cmα/foyer/margins/route stability/x_CP +
      stability diagram, the CAD silhouette with CDG and foyer **inset top right** of moment/stability
      figures (`habillage.Encart`, y top raised so data stay under it); E trim (δm_eq…finesse_eq vs
      α_eq and vs δm_eq, nz_eq, trimmed polar with iso-finesse, δm_eq map cropped two α steps above
      the last trim); F nz_eq max map (M × Z, nz admissible as a white iso-line named in the
      subtitle — its stroke goes through `habillage._effets_contour`: before Matplotlib 3.8 a
      `ContourSet` has no `.set`/`.set_path_effects`, the effects go on `cs.collections`), limits, level flight maps; G incidence/yaw/roll modes, maps, pole locus; H drag,
      thrust excess, finesse max, Breguet map, glide, Δv; I dispersed polars (cfd-dispersion hook).
      Everything through `batch_plot`/`batch_carto` + picklable hooks (`carac/habillage.py`,
      `carac/entete.py`: French titles, `M = 0,95` legends, crossed config × altitude legends
      **factorised** into colour = condition + linestyle = configuration). Map rules: round shared
      levels (`specs.niveaux`), diverging scale only when the field changes sign, dotted = out of
      the model's domain (`Equilibre="HORS"` treated as ok-but-blank), cross-hatched = not
      trimmable, legend of the hatches in a grey subtitle (`SousTitreCarte`, which also shortens a
      colourbar label taller than its bar — after `fig.draw_without_rendering()`, constrained layout
      has not placed it at hook time). « Max within the stop » quantities (nz_eq max, α_eq max,
      finesse max) are interpolated **at the exact stop** (`equilibre.a_la_butee`), else they step by
      one α grid step and the iso-lines staircase. Hand-made sheets (`carac/planches.py`) disable
      the paper style's layout engine; margins then go through the **gridspec** — the placeholder
      engine left behind makes `subplots_adjust` a no-op. Tests: `tests/test_caracteristique_modele.py`
      (hand cases + quick end-to-end runs, skipped without the built module).
      **Comparing models** (user request; plan `00_PLAN.md` §6, README « Comparer plusieurs modèles ») —
      `vehicule.yaml` `comparaison: {modeles: {V2: DIR}, donnees: propres | reference, reference: NAME}` or
      `--comparer [NAME=]DIR …` (`--sans-comparaison` ignores the section); without it outputs are unchanged.
      `carac/comparaison.py`: each model gets its own full `Atelier(figures=False)` on the **reference's** grids
      and trajectory; `Atelier.traces` keeps every family's arguments, families of the same name are merged
      (one source per model, one mass configuration at a time) and redrawn by the same `_courbes`/`_cartes` into
      `SORTIE/COMPARAISON/<CONF>/` (delta map panel with two models). Coefficients of a model with another
      lref/sref are **converted** (`convertir`, `EXPOSANTS`), after its contract check; a model that fails to
      load or to conform is dropped with a warning, the reference is still produced. Gaps are measured only at
      points both models compute (others counted in `seuls`); families on a computed abscissa (δm_eq, nz_eq)
      are drawn, not measured. `ECARTS.csv`, `COMPARAISON.txt`, `COMPARAISON.html` (same page engine, key
      `comparaison` in the data, hash `etat=`/`mod=`, sources named `"<CONF> · <model>"`; `09_SITE_ANALYSE.md` §5).
      `--servir` serves both sites, `/COMPARAISON/api/…` calling the right model. Two external models with
      same-named neighbour modules are isolated (`modele._importer_isole`).
      **Trajectory type** (`vehicule.yaml` `trajectoire:`, `carac/trajectoire.py`, a standalone copy of cfd-doe's
      table, tested against it): an unconsumed coefficient and the figures of its driving variable are not
      made (`Trajectoire.garder/active/tangage/lacet`, said in the bilan « Sans objet en … »).
      **Trim** (`carac/equilibre.py`, rewritten; user: « trouver le braquage tel que Cl + Cm + Cn = 0 », read as **each**
      consumed moment zero at once, never their algebraic sum): `resoudre_braquages(moments, n, grilles)` — per-axis
      grid scan, root nearest zero deflection, Illinois refinement (a jump is not a root), then Newton on the coupled
      axes; `equilibrer` re-calls the model and `Equilibre = OUI` iff every re-read |moment| ≤ `etude.tolerance_equilibre`
      (1e-6); `blocage` names the others; an ineffective control against a non-zero moment is warned about. Stops =
      `max |δ|/butée` over the controls. `E_EQUILIBRE/points_equilibres_<CONF>.csv`, family `07_EN_DERAPAGE`.
      **Altitude / PP1–PP3 effects** (`Atelier._effet`): families `05_`/`06_` and `07_PPk`/`08_PPk`, only the
      coefficients that change; when the model depends on altitude (`Aero.depend_de_l_altitude` returns the names), trim,
      derivatives and modes are redone per altitude (`_groupes`, `_par_altitude`). `pp1..3` per configuration or
      `etude.pp1`. **Out of domain** is judged only by `Aero.dans_domaine` (column `dans_domaine`): number 0 unless
      `modele.domaines` names it; a declared `modele.hors_domaine` list decides alone. `equilibrer` marks such points
      `Equilibre = HORS` (never a trim, even with finite moments). Every `etude` grid is `{de, a, pas}` or a list; the hard-coded
      incidences became keys (`alpha_braquage`, `alpha_lacet`, `braquage_polaires`, `alpha_equilibre`…). A curve of ≤ 15
      points (`POINTS_MARQUES`) keeps cfd-plot's default markers, in the site too. `DOC/CARTE_IDENTITE_A3.pdf` is the
      two-sided A3 (use / inner workings; source `carte_identite_a3.html`, command in its header): update it when a
      YAML key, option or the trim algorithm changes.
      **Analysis site** (user request: « comme pour la validation logicielle, un site internet en full
      html/css/js ») — `SORTIE/CARTE_IDENTITE.html`, written by default; `--site-seul` computes and writes
      only it (30 s, no figure), `--sans-site` skips it. The page engine is in the package
      (`ecrire_caracterisation`, `report/caracterisation.py` + `report/caracterisation_web/`,
      `00_DOC/09_SITE_ANALYSE.md`; reuses the inspection page's `00_base`/`20_echelle`, `CFDI` namespace,
      classic scripts), `carac/site.py` only builds the data: `Registre` **records each family where
      `_courbes`/`_cartes` draw it** (hooks translated: `Reperes`, `Butees`, `IsoCarte`, `Domaines`,
      `IsoFinesse`), so a new figure family shows up by itself; two calls on the same folder and tables
      merge. Views: overview, flight point (Mach/altitude/α sliders), curves (superpose a condition,
      config toggle, delta, drag zoom, values, CSV/SVG), maps (shared scale, delta, custom iso, two cuts
      at the clicked point), CDG/foyers, poles, dispersion fan (value or deviation from nominal). View
      state in the hash. Quantity buttons are **grouped** (`specs.GROUPES`: statiques / amortissements /
      temporels / axes aéro; `gg=` shows one group), all-zero ones greyed with their reason. **Report figures
      are filtered per view** (user request: links must match): `Registre.figures` parses the batch_plot
      folders `<save_name>_<value>` into `cond`, `exporter` makes paths relative to the site, and
      `CFDI.figuresDeLaVue` keeps those of the quantity and displayed conditions, compared to the
      hundredth like the folders round (superposition sheets lack their superposed key); thumbnails.
      User additions live in a separate **user state** (`50_notes.js`: per-view comments keyed on the hash
      minus framing, numbered **pins** on curves and maps, report basket, computed additions) in
      `localStorage`, and in `SORTIE/ANNOTATIONS.json` when served. **PDF export** (`60_rapport.js`):
      editable cover, contents, one transition page per section, one view per A4 page re-rendered by the UI
      at page width without controls, with its comment and pins; the browser prints (`@page A4`). The cover has a colour
      band and the CAD in true isometric view (`silhouette.isometrie` → `isometrie` data URL, optional).
      **`--servir` / `--servir-seul [--port N]`** (`carac/serveur.py`, stdlib `ThreadingHTTPServer` on
      127.0.0.1, model calls serialised, POST needs `application/json` so cross-site forms can't):
      `api/etat`, `api/calcul` (`{conf, fixes, points, colonnes}` → columns; neutral → configuration →
      fixes → points; `x_cp`, `dCm_dm` on demand), `api/annotations`. Families straight from the model
      carry a `recette` (constant inputs per source, `site._recette`), so the site adds a condition value
      (e.g. Mach 0.87, over the family's whole grid, marked `*`) or a curve from 19 hand-typed inputs
      (`70_calcul.js`). In `file://` the panel says which command to run. Silhouette painter order is
      far-to-near seen from y < 0 (`silhouette.ordre_peintre`); trajcast `constats` and any CAD read error
      become warnings. Tests: `tests/test_caracterisation.py`, `node tests/caracterisation_js/executer.js`
      (31), server/registry tests in `tests/test_caracteristique_modele.py`.
    - **Carte d'identité: noisy/slow models, browser-free PDF, home-made figures** (user requests; plan `00_PLAN.md` §7) —
      `modele.verbose: non` / `--silencieux` (`--verbose` wins): `carac/silence.py` redirects file
      **descriptors** 1/2 (a Fortran PRINT ignores `redirect_stdout`) to `SORTIE/MODELE.log`, tail shown on failure.
      ETA per phase (`carac/avancement.py`): the sections are first *rehearsed* with a fictitious model to count
      points and figures (no history kept), the pace is measured on the real one; big calls are split.
      **PDF without the browser** (Firefox on RHEL 9 prints a blank page, "invalid file descriptor"; not reproduced
      here): the site describes each view as data (`80_description.js`), `carac/rendu.py` redraws it with cfd-plot,
      `carac/rapport.py` writes the A4 PDF with `PdfPages` — `POST api/rapport` → `SORTIE/RAPPORT.pdf`,
      `POST api/figure` (svg/png/pdf), or `RAPPORT.json` + `--rapport` from a `file://` site (no model needed).
      One drawing at a time under a lock (Matplotlib's style is global); site characters missing from TeX
      Gyre Termes go through `rendu.ABSENTS`. "Créer une figure" per section (`75_creer.js`, `#page=creer&s=`): a
      creation is an ordinary family kept in the user state (`creations`). Clipboard buttons for values and image
      under every view. **Palettes**: `report/palettes.py` is the single source (site tints + the Matplotlib *name*
      the figures use — cfd-plot needs a hashable cmap); `pal=`/`pac=` in the hash, `figures: {courbes, cartes}`
      in `vehicule.yaml`; overlays are recoloured per *condition label* (`entete._recolorer`), since the colour
      cycle repeats past its length. Without the section, figures are unchanged.
    - **Carte d'identité: multi-range trim, aero-axis nz, control sheets, panels, drawing on the cover** (user
      requests; plan `00_PLAN.md` §8). `Cx`/`Cy_aero`/`Cz` are the **aerodynamic-frame** coefficients from CA, CY,
      CN with α *and* β (`aero.axes_aerodynamiques`); `nz = q·S·Cz_eq/(m·g0)` everywhere (nz max, palier, gains) —
      it used CN before, wrong at incidence. Cm(α) may cross zero several times (pitch-up, fin stall, transonic,
      CDG near the AC…): `equilibre.plages` finds every held α range, `rompre` inserts a NaN row between ranges
      (keeping the flight-point keys and constant model inputs, so the site's recipe still works) and families are
      drawn with cfd-plot's new **`keep_order`** config key (table order, NaN breaks the line); `croisements` lists
      every zero crossing → `croisements_Cm_<CONF>.csv`, `plages_equilibre_<CONF>.csv`, bilan line, warning.
      `etude.plage_equilibre: principale` keeps the range holding the α closest to 0 (others → `blocage` « hors de la
      plage principale »); the discarded ranges are kept by the **Atelier** (`_plages_toutes`, keyed by id + identity
      check), never in `DataFrame.attrs` — pandas compares attrs in `concat` and a DataFrame there raised.
      `figures.coupes: {col: [lo, hi]}` bounds a column on every family where it is an axis or condition
      (`Atelier._couper`; an unused cut is warned « sans effet »). Control sheets `E_EQUILIBRE/08_CONTROLE/<CONF>/
      controle_M_<M>` (`planches.controle_equilibre`: Cm, CN, δm_eq vs α stacked, crossings ringed, reference lines;
      site genre **`controle`**); names replace "." by "p" since `save_figure` would cut `1.5`. Hooks:
      `habillage.IsoPression` (dashed iso-q∞ on M × Z maps — nz max ∝ q∞), `habillage.ValeurA` (marks every curve
      at nz = 1 with a value cartouche right of the axes), both translated by `site.Registre` (`iso_q`, `valeur_x`).
      Site: `panneaux` (`pan=`, `v.<col>=`, shared y, report mosaic), cuts `cde/ca/cyde/cya`, `pp=1`, `q=0`, nz = 1
      tables. Cover: `site.image_plans` (profile/front/top at one scale, dimensions, CDGs, table) via
      `silhouette.VUES`/`projeter`, in the site print and `rapport._garde`. Tests include an end-to-end pitch-up
      external model (`test_pitch_up_deux_plages_plage_principale_de_bout_en_bout`).
      The **yaw AC** (`x_foyer_route`, `marge_route`: CYβ/Cnβ, where the side force acts) follows the trajectory
      like any other quantity (`Trajectoire.montre`, needs Y and n): a 3DOF has none on the stability diagram, the
      site's diagram/table/point page, nor the terminal's « efforts appliqués » line (the contract still checks it).
      **PDF navigation without pypdf** (user request; air-gapped machine): `carac/navigation_pdf.py` appends an
      *incremental update* to Matplotlib's PDF (new catalog with `/Outlines` + `/PageMode /UseOutlines`, new
      versions of the TOC pages with `/Link` → `/Dest [page /Fit]`, xref with `/Prev`), reading objects through the
      classic xref only; an xref stream / encrypted / already-updated file raises `ErreurNavigation` and
      `rapport._naviguer` warns, keeping the PDF. Bookmarks: garde, sommaire, sections with their views; the TOC
      records one rectangle per line (`_Document.liens`). A page then has two versions in the file — count pages
      by the last version (`tests::_objets_pdf`). The browser-print TOC uses `#rapport-<i>[-<j>]` anchors.
    - **Carte d'identité: captions, margin vs incidence, flight points, Word** (user requests; plan `00_PLAN.md` §9) —
      `carac/parametres.py` writes under **every** figure the CDG moments are taken at and all constant model inputs,
      *read from the plotted tables* (hook `habillage.Pied`, site `25_pied.js`, PDF, Word; a test compares the two
      input lists). `mdx_cp = −(x_CP − x_G)/L = −Cm/CN` (calibres, positive behind the CDG) leads the CP figures.
      The static margin at α = 0 is one centred slope (never an average); `stabilite.marge_locale` gives the local
      one, MS(α) and x_F(α), any controls held — NaN where |∂CN/∂α| < 5 % of its maximum at that flight point —,
      plus the M × α map (`D/06`) and the margin at trim (`E/09`); `etude.pas_derivee` is the half-step.
      `configurations.<C>.points_de_vol` (`{nom, mach, altitude}` or `[M, Z]`) → section **J** (polars/trim at those
      points only, *not* a Mach × altitude product: on the site one condition `point`, `site._par_point`), stars on
      M × Z maps, lines on M × α, warning when off the maps or out of domain; nz max there uses `atteignable` (exact
      stop), never the last α node. `figures.isolignes` / `figures.echelles` per quantity; site keys `iso isoc ecb ech
      eca bandes pv`. Site colours are CSS: always go through `rendu.couleur_mpl` (Matplotlib rejects `rgb(…)`).
      The report is grouped by section (`groupesRapport`, `rapport.sections` = manual order). `55_orthographe.js`
      only *proposes* (typography, accents, doubled words; no dictionary). **Word**: `carac/word.py` writes the .docx
      with zipfile + XML only (no python-docx; docx2python merely reads) — heading styles, SEQ captions, TOC/PAGEREF
      fields, native tables, 300 dpi PNG; byte-reproducible; `POST api/word`, `--rapport X.json --format pdf docx`.
      Check it by converting with `soffice` **with `LD_LIBRARY_PATH` unset** (it silently writes nothing otherwise).
- **`tools/cfd-doe/`** — CFD design of experiments. Phase 1 (done): reduce the input domain
  (`alpha, beta, DL, DM, DN`, degrees) to the **sub-domains actually worth computing**, from the
  trajectory type and the vehicle's symmetries; phase 2 (done): fill them — `cfd-doe remplir`. CLI `cfd-doe domaine ETUDE.yaml | --traj … --sym … --alpha
  BAS HAUT … [--verbose]`, `remplir REMPLISSAGE.yaml`, `check`, `exemple`. Theory in `00_DOC/01_BASE_AERO.md` (strict conversion of
  `BASE.txt`, kept alongside). Layout `src/cfd_doe/{core,data,engine,report,cli}/`, layer rule
  enforced by `tests/test_architecture.py`; `01_EXEMPLE/` is package data. Rich FR, no bold
  (`CFD_DOE_GRAS=1`), table laid out to fit 80 columns. Key points:
    - **Trajectory types (Freeman)** in `data/trajectoires.py`: a variable is active iff the type
      consumes the effort it drives (N←α, Y←β, m←δm, n←δn, l←δl); inactive ones pinned to 0.
      `3DOF_MASSE_PONCTUELLE` and `3DOF_TANGAGE` are distinct types.
    - **Frame choice** (`repere: auto`): polar (αt, φa) with mixed-frame deflections
      (DMB, DNB) when the geometry has rotation order ≥ 3 or is a body of revolution and both
      α, β are active; Cartesian otherwise (only V/H mirrors and 180° rotation are expressible
      there, and a forced Cartesian cruciform reports what it loses).
    - **Fundamental domain as strata** (`core/domaine_fondamental.py`): sign-flip groups split
      recursively on the first flipped variable (`v > 0` with the sub-group, `v = 0` with the
      whole group); in polar, φa arcs are folded into the D_N sector, mirror planes halve
      (δl, δnB), and the αt = 0 axis gets D_N acting on body-frame deflections (a `Secteur`
      constraint for N ≥ 3). Open bounds matter: `]0;20]` keeps plane points from being counted
      twice. All cartesian sign conventions live in `data/geometries.py` — the one file to edit if
      the user's deflection conventions differ.
    - **`--verbose`** prints the *démarche* (trajectory → frame → group → stratification tree →
      gluing) before the table, each leaf ending `→ #k`. It is written *during* `reduire`
      (`engine/demarche.py`, `Reduction.demarche`) from the optional `journal=` of
      `stratifier_signes` / `fusionner` — never recomputed — and `numeroteur` raises if a leaf
      does not fall in exactly one sub-domain, so story and table cannot drift silently.
    - **Plane flight in polar** (`2DOF`/`3DOF_TANGAGE`/`4DOF`, or a custom yaw type): `auto`
      stays Cartesian, but `--repere polaire` is accepted (user request: a downstream code that
      tabulates in (αt, φa) to use the cruciform rotation). φa takes only the flight-plane
      directions (`engine/reduction.py::vol_plan`, `_polaire_plan`), each folded into the sector
      (`representant_phia`: α < 0 → φa = 0 by the 180° rotation for a cruciform, → φa = 60° for 3
      fins). Only symmetries that keep the plane act, so `ordre_groupe` is the Cartesian group seen
      on the free variables (2, not 8). On the axis with one free lateral deflection, only the
      line-preserving elements act (`_apex_plan`). It yields the **same points** as Cartesian,
      renamed — `tests/test_reduction.py::test_vol_plan_polaire_un_representant_par_orbite`.
      `core/symetrie.restreindre` now joins merged names (`miroir H ≡ rotation 180°`).
    - **`cfd-doe domaine --figures [DIR]`** (`report/figures_domaine.py`): two qualitative paper
      figures, the study reduced in **both** frames whatever it retains, Cartesian row above polar:
      `domaine_reperes` (plane (α, β): computed part hatched, deduced grey, symmetry planes dashed,
      lettered pieces with a key saying *all* deflections inside vs *only part* on planes/axis) and
      `domaine_braquages` (deflection plane per letter, convex clipping of box ∩ disk ∩ sector, all
      vector). **SVG by default** (`FORMATS_DOMAINE`, `--formats` overrides). The figure font lacks `∈`: texts say « dans ». A test asserts no missing glyph.
    - **`01_EXEMPLE/completer_table.py`** (package data, copied by `cfd-doe exemple`) is a
      *standalone* script — pandas/numpy/yaml/rich, **no `cfd_doe` import** (enforced in
      `test_architecture.py`) — that fills a results DataFrame up to a full product grid
      ("square" table) by symmetry: each missing node takes `s_g · C(g·x)` from a computed
      image. The group and the coefficient signs come from the export's `symetries` key
      (`engine/reduction.py::symetries_exportees`, signs in `data/geometries.py`:
      `COEFFICIENT_DE`, `COEFFICIENTS_HORS_PAV`), so no sign convention is duplicated. Polar
      αt = 0 is special: φa is a convention there, so nodes are brought back to φa = 0 by
      rotating deflections and (CN, CY)/(Cm, Cn) (§3.2) and bilinearly — or, at the disk rim,
      triangularly — interpolated when the image falls between nodes (flagged in `origine`).
      `domaine=` widens the target beyond the sub-domains' envelope. `exemple_completion.py`
      builds a dummy DOE from a symmetric analytic model and validates every deduced row
      against it (`tests/test_completion.py`). Needs the `[table]` extra (pandas).
    - **`01_EXEMPLE/domaine_calcul.py`** (user request, same standalone rule — numpy/pandas/
      matplotlib, `cfd_plot` optional, no `cfd_doe` import, asserted): given a df, the PDV list
      and the QOIs, the domain is the **product grid** of each PDV's levels (`niveaux=` to widen
      it, `groupes=` for categorical columns — one domain each, same levels, never interpolated
      across). `figures_domaine` writes **SVG only** (user request): `01_synthese_pdv` (stacked
      calculé/partiel/manquant per level), `02_matrice_paires` (corner plot, % computed per cell
      marginalised over the other PDV, empty cells hatched, computed frontier thick), `03_coupes_
      <x>_<y>_NN` (one vignette per combination of the other PDV, only incomplete ones by default,
      `filtre=`, `max_pages=`; interpolable cells = 4 corners computed). `completer_domaine` fills
      the grid by **1-D sweeps per axis** (Jacobi: estimates averaged over the axes, so order-free),
      priority interpolation → linear extrapolation → constant (a constant averaged with an exact
      line breaks multilinear exactness — the bug the tests caught); exact for any multilinear
      field whatever the holes, and equal to the multilinear interpolant of a computed sub-product.
      `origine`/`passe` (+ per-QOI when holes differ), metadata copied, integers kept `Int64`.
      Duplicate rows on a node are refused, naming the columns that separate them.
      `tests/test_domaine_calcul.py`; `--demo DIR` runs a 5D case.
    - **`00_DOC/02_REMPLISSAGE.md`** documents phase 2 before any code exists: filling methods
      from full factorial to adaptive/multi-fidelity designs, each with its *hypothesis* and its
      run count on one worked example (double symmetry, 5 angles, 8 Mach, one 3-level engine
      parameter: 81 000 raw → 20 688 full factorial in the sub-domains → 624 order-1 build-up →
      ~360 space-filling). Exact counts are **orbit counts** produced by
      `00_DOC/compter_remplissage.py`, which asserts they equal the grid nodes falling in
      cfd-doe's sub-domains; the space-filling/adaptive figures are flagged as rules of thumb.
      Its six figures (`00_DOC/FIGURES/remplissage_*.png`) come from `00_DOC/generer_figures.py`,
      drawn through `cfd_plot` (install it editable first — it is not a cfd-doe dependency) and
      reading their numbers from `compter_remplissage.py`, never hard-coded.
    - **`cfd-doe remplir REMPLISSAGE.yaml [-v] [--retenu P] [--repere R] [--sortie D]`** fills
      the sub-domains. The file names any number of plans (`type:` factoriel, etoile,
      decomposition, composite_centre, box_behnken, grille_creuse, lhs, halton, adaptatif,
      multi_fidelite), all built and compared; `retenu` goes to `doe.csv` (**tab-separated**,
      columns id/role/table/sous_domaine/[fidelite]/mach/params/variables, plus engine-frame
      alpha/beta/DM/DN in polar). Layers: `core/plans.py` (pure generators on the unit box),
      `core/expression.py` (AST-whitelisted `exclure` conditions, no `eval`),
      `data/remplissage.py` (YAML → `Remplissage`, unknown keys refused), `engine/remplissage.py`
      (`remplir` → `PlanDOE` with role calcul/controle/test, tables and the *démarche*),
      `report/remplissage.py` (Rich) and `report/figures.py` (cfd-plot, optional: without it the
      report and CSV are still written). Three placement rules, each tested: grid plans **filter**
      nodes outside the sub-domains (their images are other grid nodes); structured plans **fold**
      each point onto its representative (`Contexte.replier`) — a half-fraction composite design
      is *not* closed under the vehicle's symmetries because the engine factor never flips, and
      filtering it silently dropped a third of the design; drawn plans sample inside the strata
      with rejection on the disk constraint. A structured plan's deflection box is inscribed in
      the disk. One file serves both frames: other-frame `niveaux` are ignored with a note,
      effect names are aliased (DM ↔ DMB), and `exclure` sees both frames' variables. Grid counts
      reproduce `00_DOC/02_REMPLISSAGE.md` exactly (`tests/test_remplissage.py`).
      `core/plans.py` generators are checked against **pyDOE3** (dev extra only, never a package
      dependency; `tests/test_oracle_pydoe3.py`, skipped without it): Box-Behnken, CCF composite,
      half-fraction (vs `fracfact`, resolution via `fracfact_aliasing`), raw Sobol and Halton
      bit for bit, Smolyak *counts* only — pyDOE3's `doe_sparse_grid` is not a Smolyak grid
      beyond level 1.
      Figures must also draw on **Matplotlib < 3.7 without font fallback** (user's E2E run):
      figure legends go through `report/figures._legende_bas` (`loc="outside lower center"`,
      else anchored under the figure — `tests/test_matplotlib_ancien.py` simulates the old
      `ValueError`), and figure thousands use U+00A0, never U+202F (missing from TeX Gyre
      Termes). `tests/conftest.py` checks every `savefig` in the suite against the *primary*
      font's charmap, since Matplotlib ≥ 3.6 silently falls back and hides the warning.
      Plan types also include `sobol` (Joe–Kuo directions, Gray order, digital shift — prefer
      powers of 2) and `krigeage`: each point placed where the *prior* kriging variance is
      largest given the points already placed **and all their symmetry images** (fixed
      `portee`, so buildable before any run; candidates filtered by `exclure` per condition).
    - **Figures are paper-ready** (`report/figures.py`, cfd-plot `paper` profile, PNG 300 dpi
      + PDF, `sortie.formats`): every panel carries the zone background — computed (blue),
      deduced by symmetry (hatched, labelled with the symmetry on exact slices), out of domain
      (cross-hatched), symmetry planes dashed, planes that are sub-domains on their own drawn
      thick. Hatching is baked into an up-sampled raster, **not** `contourf(hatches=…)`, which
      draws wrong polygons for holed masks (square minus disk). The zone raster is a vectorised
      re-implementation of `Contexte.placer`/`replier` — same order (images, then the αt = 0
      axis rule on each image) — and a test checks it node-for-node against the engine in both
      frames.
    - **`engine/reconstruction.py`** turns a plan's CFD results into **one square table per
      coefficient** on the reference grid over the full (symmetric) domain: grid plans read
      nodes + images (multilinear between coarser levels); star/decomposition sum anchored
      terms `± C(x restricted to the term's factors)` stored in `PlanDOE.termes`
      (cut-HDMR); composite/Box-Behnken a degree-2 Legendre LS; sparse grid the exact Smolyak
      polynomial space; drawn plans ordinary kriging (`core/metamodeles.py`, Matérn 5/2,
      anisotropic ML ranges, smallest nugget that factorises; `portees_communes=True` shares
      ranges across coefficients, ~6× faster); multi-fidelity BF kriging + kriged HF − BF gap.
      Every model sees each run's images (sign-flipped coefficients), so tables are exactly
      symmetric; nodes removed by `exclure` stay NaN for every method. `controle`/`test`
      points give `Tables.ecarts`, the only error measurable for real. `lot_suivant` proposes
      the next adaptive batch (max variance, ranges re-estimated on results). Cartesian only.
    - **`01_EXEMPLE/reconstruire_tables.py`** runs the whole chain with a fictitious CFD (an
      aero model *averaged over the study's symmetry group*, so exactly symmetric whatever the
      geometry): results file written and re-read, tables per plan, error at check points vs
      true error on the grid, simulated adaptive batches, `precision_cout` and `coupes_<COEF>`
      figures. `executer_exemples.py` runs it on the rocket and on `01_EXEMPLE/CAS/` (missile
      3DOF pitch, aircraft 5DOF single plane, shell of revolution forced Cartesian, drone with
      no symmetry, 3-fin rocket). Findings worth knowing: order-1 check points predict the
      table error; metamodel test points are optimistic (×2–4, they avoid the borders);
      structured plans break under `exclure` (rank-deficient polynomial, reported); the
      kriging design beats LHS at ~70 % of the runs. `00_DOC/02_REMPLISSAGE.md` §11 reports
      these numbers; `generer_figures.py` regenerates figures 7–8 through the script.
    - **CSV node coordinates** go through `data/format.nombre_csv` (rounded to
      `DECIMALES_NOEUD` = 9 decimals, the same rounding as the node keys `_CLE`, written with
      `repr`) in `doe.csv`, `ecrire_mesures` and `ecrire_tables`. The former `.10g` cut
      non-round levels past 10 (`42,4264068712` → `42,42640687`), so a re-read point missed its
      node and the table came out full of holes (`test_niveaux_non_ronds_relus_sur_leurs_noeuds`).
    - **`02_PRESENTATION_FUSEE_3DOF/`** (outside `src/`, not package data): a student-rocket
      deck (3DOF pitch, X fins with `DM = √2/4·(δ1 − δ2 − δ3 + δ4)`, 9 deflections, 344 runs,
      **fictitious** values) built by the real chain — `generer_donnees.py` (DOE → invented
      CFD → `lire_mesures`/`reconstruire` → `DONNEES/tables_carrees.csv` +
      `increment_dzca.csv` ΔzCA(M, z) from cfd-atm), `tracer_base_aero.py` (model-agnostic:
      two DataFrames, column names as parameters, every plot through cfd-plot `batch_plot`/
      `batch_carto`/`ZoomSpec`/`FoldSpec` + one picklable `Habillage` hook; `Table3D` /
      `lire_increment` are the simulator's read). **Non-converged nodes** (all coefficients
      exactly 0 — not one: CN = Cm = 0 is the expected value at α = 0, DM = 0) are set to NaN
      before plotting (`Options.non_converge`, `--garder-zeros`), listed in `non_converges.csv`:
      curves break, maps hatch « non convergé », derivatives/equilibrium never use a fake zero.
      The `.pptx`/`.pdf` are edited by hand (user has no Node.js: no deck build step);
      `bash construire.sh` regenerates data + figures (`PLANCHES/`); `SORTIE/` is ignored.
    - **Phase 3 (`cfd-doe vol VOL.yaml`, `00_DOC/04_VOL.md`)**: domain from a lot of
      trajectories read through cfd-trajcast (`data/lot.py` is the only module importing it,
      lazily). Mask = vertices of visited grid cells (+ margin), folded by part 1's symmetries,
      written as `masque.csv` + a ready `REMPLISSAGE_VOL.yaml` (one factorial plan per
      `fidelite` level, plus every plan of `plans:`; `retenu:` picks `doe.csv`, default the
      widest level). NPR-like inputs are **crossed** `parametres` known only by their bounds
      (`{de, a, n}` / `{de, a, pas}` / list; uniform: every node at every level), never read
      from the trajectory. Under a mask, structured plans are built per Mach in the box of that
      Mach's mask nodes and non-admitted points snapped to the nearest mask node (counted in the
      warnings); `remplir` always writes `plans.csv` (calcul/contrôle/test/total, BF/HF,
      precision, warnings). Reports held-out-shot coverage, margin choice, mesh cost in
      full-configuration equivalents, and each **scenario** (one CSV file) held out against the
      others. `comparaison.csv` opens with the **naive Cartesian box** (active variables over
      the lot's ranges at the grid step × Mach × crossed params). **Cascade**
      (`engine/cascade.py` reads comparaison/cout/plans CSVs, nothing recomputed;
      `report/cascade.py` → `CASCADE.xlsx` + log-bar figure): naive box → symmetries → visited
      cells → margin → mask → fine level → each filling method, each with its hypothesis.
      `03_E2E_VOL/` runs CSV → lot → analysis, then vol → part 1 → part 2 for **two cases**
      (`CAS_POLAIRE` cruciform polar, `CAS_CARTESIEN` vertical mirror only) → synthesis with
      the cascade (`executer_e2e.py --cas`, `LIRE_LES_RESULTATS.md` explains every figure;
      `test_e2e_vol.py` runs a reduced plan list).
      The former `tools/cfd-traj` package was absorbed here and in cfd-trajcast, then deleted.
    - The **orbit test** (`tests/test_reduction.py`) is the guarantee: every grid point's full
      orbit has exactly one image in the sub-domains (polar N = 1, 2, 3, 4, 6; Cartesian over all
      trajectories × geometries). The document's counts (45/78/144/265 §5.3, 63/33 §5.4, 4 200
      §7.4) are reproduced.
- **`tools/cfd-trajcast/`** — rocket flight simulation (trajectory + attitude) + CAD → conference
  video (3D render with chase camera, animated telemetry, titles, MP4). **Linux only**, pip only
  (no Blender app), Python ≥ 3.9 (verified on 3.9, 3.12 and 3.13 + bpy). Built milestone by milestone (J0–J6, all done);
  **each milestone ends with a qualitative review**: `python 02_CONTROLE/generer_controle.py
  --jalon Jn` writes images to `02_CONTROLE/Jn/` (git-ignored except `MANIFESTE.txt`). Done: J0
  (offscreen spike, `00_DOC/04_RENDU_HORS_ECRAN.md`), J1 (conventions, reading, `check`), J2
  (first MP4: `Film`, chase camera, `rendre`/`image`/`diagnostic`) and J3 (multi-view layouts and
  sequence, `sol`/`embarquee` cameras, telemetry panel, titles/banners/logo —
  `00_DOC/03_CAMERA_ET_VIDEO.md`, example `01_EXEMPLE/CONFIG_MULTIVUES.yaml`).
  Layers `core` (NumPy only) → `data` → `engine` → `report` → `cli`, AST-enforced; heavy libs
  confined to one module each (`tests/test_architecture.py`: pyvista → `engine/rendu/pyvista_.py`,
  matplotlib → `engine/telemetrie.py`, trimesh/cascadio → `data/maquette.py`, imageio_ffmpeg/PIL →
  `engine/encodage.py`, PIL also → `engine/montage.py`). mypy strict. Key points:
    - **One internal convention, applied at read time**: ENU local (m), body FRD, Hamilton
      quaternion `(w,x,y,z)` body→ENU. Inputs *declare* theirs (`repere` ENU/NED, quaternion
      `ordre`/`sens`, Euler `sequence` — upper = intrinsic, lower = extrinsic, all 12 —, body
      FRD/FLU, units). **Attitude is mandatory** (quaternion or Euler): no attitude →
      `ErreurAttitude`; it is never derived from velocity (user decision).
    - **Default checks assume no flight profile** (user decision: some trajectories have no
      ascent) — no "it must climb", no ground. The nose/velocity coherence check is **opt-in**
      (`check --coherence`, `verifier(..., coherence=True)`): median nose/velocity angle on the
      ascent > 20° → alert, and the conversion is *replayed* under the other conventions
      (`convertir(brut, decl)`) to name the one that would make the flight coherent.
    - `core/vol_reference.py` is an **analytic** flight (straight powered line, then ballistic;
      nose along velocity, 90°/s roll) — the example ships it as ENU+quaternion and NED+Euler,
      and every reader must land on the exact values.
    - **CAD** (`data/maquette.py`): STEP via cascadio (extra `[step]`), which converts to metres
      — `unite` is then only a check against the STEP's own `LENGTH_UNIT`; meshes need `unite`.
      `axe_nez`/`axe_haut` map CAD axes to FRD; `origine` (base, centre_volume, or a point in the
      file's unit) is the point the trajectory tracks. `longueur_imposee` scales a reduced model
      (the shipped `01_EXEMPLE/MAQUETTE/Aim9.stp` is 38.1 mm long, nose at x = 0 → `axe_nez: "-X"`).
    - **Rendering** (`engine/`): `planifier` turns trajectory + `ConfigVideo` + view into a
      `Plan` (one row per frame: flight time, pose, camera); `Scene` holds what doesn't change;
      a `Moteur` (Protocol; `MoteurPyVista` today, bpy later) only draws. **Floating origin**:
      every frame is translated so the rocket sits at (0,0,0) — a camera is just an offset.
      The chase camera follows the *route* (smoothed horizontal velocity), never the attitude,
      so roll doesn't spin the image. `Film.image(t)` plans from t0 to t because the camera
      smoothing depends on history. The geometric test (`tests/test_rendu.py`) compares the
      rendered silhouette bbox with the pinhole projection of the vertices (±2.5 px, GPU or
      llvmpipe alike) — it fails on a conjugated quaternion.
    - **Multi-view** (J3): `core/disposition.py` turns a `Disposition` (unique / incrustation /
      grille / libre, plus a `telemetrie` strip) into ordered pixel `Case`s with even sizes; each
      view is rendered at its case size (`MoteurPyVista` keeps one Plotter per size). The `Plan`
      carries one camera track per view, one layout per `sequence` step and per-frame crossfade
      weights; `_Atelier` (engine/pipeline.py) composes: views → telemetry → paste → blend →
      `Habillage` overlays (Pillow text drawn once as RGBA layers, opacity varied per frame).
      `Film.image(t)` must use the **full** video's duration and flight range for overlays and
      the panel axis, and `recaler` recomputes camera tracks after snapping the last frame to t.
      Telemetry acceleration is *kinematic* (1 g in free fall), documented as such. The panel
      shows **any** quantity (`data/configuration.Grandeur`, 1–8 rows): a computed one
      (`CALCULEES`: altitude, vitesse, mach, acceleration, incidence_totale) or any numeric column
      of the trajectory (`Trajectoire.donnees` keeps *all* of them, attitude included) with
      label/unit text/factor/decimals/colour/axis range. Labels are shown verbatim and shrunk to
      the space the widest value of their row leaves.
    - **`ensemble` view** (user request): a fixed-camera "macro" view of the whole flight in a
      graduated **NED** box (Nord/Est/Bas, Bas negative above ground) — grey full path, orange
      flown path, ground track, named events, and the rocket **enlarged** (factor printed in the
      view, `echelle_ensemble`). It does not use the floating origin (absolute NED coords; no
      `PisteCamera`, `Plan.ensembles` instead). `cadre_ensemble` fits the 8 corners of the
      *rounded* tick box exactly, not a bounding sphere. True proportions are kept: a near-
      vertical flight gets a tall cell (`01_EXEMPLE/CONFIG_ENSEMBLE.yaml`), never stretched axes.
      Title defaults to the **top** (`montage.position_titre`) — centred, it hid the rocket —
      and is centred on the main view, not on the whole frame.
    - **J4**: `style` section with presets (`sobre` = the J2–J3 look and the default, so old
      files render unchanged; `conference` = sky gradient, procedural seamless terrain texture
      (`engine/textures.py`, FFT-filtered noise), sun light, PBR-ish rocket, smoke trail). The
      trail is a tube from the nozzle whose last point is the *current* instant (the path is
      sampled at 60 Hz, i.e. metres behind at 300 m/s), widening and fading with age;
      `trainee.jusqu_a` takes a time or an **event name**. Depth peeling is enabled with a trail:
      PBR + translucency otherwise leaves ghost fins. Cameras `orbite` (world-frame azimuth,
      °/s of video) and `images_cles` (route-frame, smoothstep between keys, shortest-arc azimuth).
      Slow motion (`video.ralentis`, `core/temps.py`): playback speed per *flight* interval with
      linear ramps, flight time integrated frame by frame. `01_EXEMPLE/vol_virage.csv` (70° turn)
      is what actually exercises route smoothing (`test_poursuite_lisse_le_virage`).
    - **J4b (user feedback: flared jets, several phases, colour, genericity)**: `propulsion` section
      — nozzles (FRD), radius, **phases** bounded by times or event names, each with a `Jet`
      (flame and/or smoke; presets `JETS`: fusee_poudre, fusee_liquide, postcombustion, reacteur,
      panne…). Geometry is NumPy in `engine/jets.py`: flame = unlit surface of revolution that
      flares then closes, white core, Mach diamonds, deterministic flicker; smoke = world-frame
      tube whose radius grows with **distance behind the nozzle** (cone) and age, fades in behind
      the flame, keeps the jet of its *emission* phase. `style.trainee` is legacy (converted to a
      smoke-only phase) and no longer on in `conference`. `core/manoeuvres.py` is a point-mass
      flight generator (lift n·g, thrust, V² drag, bank/heading/slope controllers) used by
      `01_EXEMPLE/SCENARIOS/generer_scenarios.py` (aircraft STL built by hand — trimesh's convex
      hull and fix_normals need SciPy, which is not a dependency). Genericity: cameras frame
      `Maquette.taille` (max of length/span), `style.sol.altitude`, aircraft telemetry
      (facteur_de_charge, cap, pente, Euler angles), events from a CSV, event names in
      `sequence`. Under EGL only SSAA anti-aliases (FXAA silently falls back, MSAA does nothing);
      Phong material by default because PBR without an environment map goes black when backlit.
    - **J5**: `trajectoire: {source: rocketpy, script, fonction}` runs the user's script (cwd =
      its folder) and reads the returned `Flight` by **attribute access only** (`data/rocketpy_.py`
      never imports RocketPy, which needs Python ≥ 3.10; extra `[rocketpy]` is marker-gated).
      RocketPy conventions, verified on a real sim: ENU, `z` is ASL (minus `env.elevation`),
      quaternion e0..e3 body→inertial, body `z` = nose → FRD by cyclic permutation
      (x_FRD=z, y_FRD=x, z_FRD=y). Events: rail exit, burnout, apogee, parachutes, impact; Flight
      Functions sampled as columns under their RocketPy names. Disk cache (`data/cache.py`,
      `.npz` keyed by SHA-256 of every input + lib versions, `$CFD_TRAJCAST_CACHE`, `0` disables)
      for STEP tessellation and RocketPy flights (key includes input files of the script's folder;
      `--sans-cache` otherwise). **Parallel render** (`-j`, default `-2` = all cores but one, `Film.rendre(processus=)`): the plan is
      computed once, frames depend only on their index, so contiguous chunks are rendered+encoded
      in `spawn` worker processes (EGL does not survive fork) and joined with ffmpeg concat
      `-c copy` (`encodage.concatener`); test compares serial vs parallel frame by frame. On this
      8-core iGPU laptop the gain is modest (CPU-bound: x264 `medium` ≈ 140 ms·core per 1080p
      frame) — numbers in `00_DOC/06_ROCKETPY_ET_PERFORMANCE.md`. Also `video.de`/`video.a`
      (time or event name), `cfd-trajcast exporter` (trajectory → CSV in internal conventions).
      User decision: examples and scenarios always use the supplied Aim9 CAD, aircraft
      trajectories included (the procedural aircraft STL is gone).
    - **J6** (`00_DOC/07_4K_NUIT_BLENDER.md`): 4K works unchanged (every overlay is sized in
      fractions of the image height). `nuit` style preset: stars, bloom (`lueur`), flame light
      (`eclairage.jets`), dark overview. Stars use a **transparent render + NumPy sky composite**
      (`engine/effets.composer_ciel`; alpha is premultiplied coverage) — depth-buffer readback was
      126 ms/frame at 4K and does not mark the background. Optional **Blender engine**
      (`moteur: {type: blender, rendu: eevee|cycles}`, `engine/rendu/blender.py`, factory
      `engine/rendu/creer_moteur`): bpy wheels pin one Python (bpy 5.x = 3.13 only, extra
      `[blender]`); the wheel's TBB must be preloaded (`RTLD_GLOBAL`) or `import bpy` fails on a
      TBB symbol from the older system lib. Blender renders the 3D on a transparent film and
      shares sky/stars/bloom with PyVista; `ensemble` views stay on PyVista. Event banners now
      move below the title while it shows (`Habillage._eviter_titre`). `00_DOC/02_CONFIGURATION.md`
      is the full YAML key reference, enforced by `tests/test_doc_configuration.py` (AST of every
      `_cles(...)` set). CI: `cfd-trajcast` job in `.github/workflows/ci.yml` (3.9 + 3.12, EGL
      then xvfb fallback, `diagnostic` must pass so render tests cannot silently skip, preview
      MP4 artefact).
    - **Standalone overview** (user request: the `ensemble` view on its own): `VueEnsemble`
      (`engine/ensemble.py`, exported at top level; `cfd-trajcast ensemble CONFIG [--video]`,
      example `01_EXEMPLE/vue_ensemble.py`). `.svg()` writes the whole flight as an **SVG with no
      3D engine** (`engine/schema_ensemble.py`, pure NumPy + SVG text, ~0.1 s): same camera
      (`cadre_ensemble`), same graded box (`core/camera.boite_ensemble`, now shared with the
      PyVista engine) and colours (`scene.THEMES_ENSEMBLE`); `core/camera.projeter` is tested
      against VTK's `WorldToDisplay` (< 0.01 px). Rocket drawn by painter's algorithm (STL
      winding is not trusted), poses default to events thinned on screen, image cropped to its
      content (true proportions). `.rendre()` is a one-view `Film` over the **whole** flight
      (`video.de/a` ignored), telemetry as a right band; a right-corner logo moves left there.
    - **Paper figure and render-free video of the overview** (`engine/figure_ensemble.py`, the only
      module importing `cfd_plot`/`mpl_toolkits`; `VueEnsemble.figure()` / `.animer()`;
      `cfd-trajcast ensemble CONFIG` now writes PDF+SVG+PNG, `--video --sans-rendu` the animated
      figure, `--schema` the old dependency-free SVG — also the automatic fallback without
      cfd-plot). Plotted as x = Est, y = Nord, z = Bas with z **inverted**: (Est, Nord, Haut)
      displayed is right-handed — Nord on x would mirror the flight (tested). Ortho by default,
      true proportions, `--largeur-cm` is the final width *including* the legend (3 passes of
      `fit_box3d` + `bbox3d`). Events get an Okabe-Ito colour + marker shape and live in the
      legend with their instant; default poses closer than one model length are dropped; numbers
      French (thin space, U+2212, decimal comma); no title (the terminal prints a proposed
      caption). The animation reuses `instants_de_vol` (video config, ralentis) and
      `fit_box3d(ax)` zoom-only since the frame size is imposed. `00_DOC/08_FIGURE_ET_ANIMATION.md`.
    - **`repere: ned | ned_local`** (default `ned_local`, user request) on an `ensemble` view:
      `ned_local` shifts only the vertical origin to the start point (Bas = 0 at departure, N/E
      untouched), axes stay classic NED ("Bas local (m)"). `core/camera.origine_ensemble` /
      `ned_ensemble` / `boite_ensemble(origine=, plan=)`; honoured by PyVista, the SVG schema and
      the figure. **`plan: auto | sol | <Bas m>`**: the horizontal plane **is the box floor**
      (`haut[2] == sol`) — `auto` = the flight's lowest point, never above the flight. The box is
      tight (5 % margin, ticks are the round values *inside* it), no longer rounded out to the grid
      step. The enlarged rocket slides along its own axis (`glisser_sur_plan`) so its tail rests on
      the plane at lift-off; the GUI does not slide it (its frames sit at the CDG).
    - **Overview layout** (user feedback: tiny trajectory beside the legend, event dots hiding the
      rocket, blurry full screen). Axis numbers/titles are our own artist
      (`engine/artistes_ensemble.Graduations`): Matplotlib's 3-D pads scale with the box spans, so
      "Bas (m)" drifted centimetres away on long flights. `_mettre_en_page` sizes the box first and
      puts the legend right or below, whichever leaves the bigger box; `--hauteur-max-cm` (1.7 ×
      width) makes a near-vertical flight narrower rather than a full page. Event markers are small,
      offset, with a thin leader, placed by `engine/etiquettes.placer` away from the rocket's
      silhouette at every event (shared by figure, PyVista decor and SVG). Default `part_fusee`
      0.15. Auto video format shrinks width *or* height (`taille_naturelle`); text scale is
      `decor_ensemble.unite` (max of height/1080 and width/1920). **PNG dpi** goes through
      `figure_ensemble.dpi_png` (≥ 600, raised until the image fills 3840 × 2160 one way, ≤ 1200):
      300 dpi on 12 cm was 1417 px, hence the blur — `video.resolution` never applied to it.
      Measure text inside `cp.style_context("paper")`, or the font differs from the written one.
    - **Interactive GUI** (`cfd-trajcast gui [CONFIG]`, `00_DOC/09_INTERFACE.md`, milestones G0–G6,
      control `02_CONTROLE/generer_controle.py --jalon G`): PyQt5 (wheel; PyQt4 is impossible on
      Python 3.9), extra `[gui]` = PyQt5 + pyvistaqt (+ local cfd-plot). New layer `gui/` (same level as
      `cli`, the only one importing PyQt5/qtpy; `cli` may import it, lazily). All logic is Qt-free and
      tested headless: `core/reperes_locaux.py` (FRD, NED local, aero frame with α = atan2(w,u),
      β = asin(v/V) from v_air = v_ground − wind, kinematic frame), `data/vent.py` + `data/cdg.py`
      (YAML sections `vent` — `vz: haut|bas` **mandatory**, `sens: vers|depuis` — and `cdg` — 1 column
      along the axis or 3 in CAD axes, `reference: nez|culot|origine`), `engine/etat_vol.py`
      (`EtatVol`: every CSV column + computed series; a CSV column named like a computed one gets
      the key `"<nom> (fichier)"`; trajectory positions **are** the CDG: vertices placed by
      `pos + R·e·(s − cdg)`), `engine/vue3d_mpl.py` (`VueMpl`, any `Figure`), `engine/courbes.py`,
      `engine/rendu/pyvista_interactif.py` (`VueVtk`, double-click to seek). **Zoom** (`zoomer`,
      `cadrer_engin`, `vue_entiere`, `suivre_engin`, same contract on both views): in Matplotlib it
      narrows the axis *limits* — longest side first, so a near-vertical flight seen up close gets a
      cubic box (refit via `fit_box3d`, cached per box shape) — keeping one scale on all axes; the wheel zooms
      toward the flight point under the cursor and one least-squares step keeps it there exactly
      (ortho is linear); Matplotlib's own right-drag zoom is disabled (it can stretch one axis);
      overflow is clipped with `axlim_clip` on Matplotlib ≥ 3.10 only, the ground polygon by hand. Hard-won traps:
      (1) an OpenFOAM `LD_LIBRARY_PATH` makes the loader mix system Qt with the wheel's Qt
      (abort) → `gui/_qt.preparer_qt()` preloads the wheel's Qt libs with RTLD_GLOBAL before any
      PyQt5 import; (2) with PyQt5 installed, **pyplot picks the Qt backend by itself** and
      loaded Qt into figure/video commands → `engine` never uses pyplot (`Figure` +
      `FigureCanvasAgg`), the CLI sets `MPLBACKEND=Agg` except for `gui`, `tests/conftest.py`
      too; (3) VTK in Qt under XWayland ran at 2 fps until `vblank_mode=0`. VTK is only offered
      after a subprocess probe (`python -m cfd_trajcast.gui.sonde_vtk`; broken OpenGL kills the
      process), video export runs in a subprocess (`gui/tache_video.py` via QProcess, cancel =
      kill). Qt tests run `offscreen` with QSettings redirected (NativeFormat too — otherwise
      they write to the user's `~/.config`; asserted). mypy: three PyQt5-stub error codes are
      disabled for `cfd_trajcast.gui.*` only.
    - **Wind figures** (`cfd-trajcast vent CONFIG [--instants N|t,…|evt] [--sens vers|depuis]
      [--video]`, `VueVent` in `engine/vue_vent.py`, `00_DOC/10_FIGURES_VENT.md`, control jalon
      `V`): needs a `vent:` section (exit 1 otherwise) and cfd-plot (no fallback). A **Nord/Est
      rose** (polar, N up, E right, clockwise azimuth) with the horizontal wind as an arrow and the
      whole-flight hodograph in grey, synchronised with the **vertical profile = altitude vs time**
      (user choice). Static figure: one rose per instant (default: events) under a shared profile,
      instant number/colour/marker repeated on both; roses per row = what the width fits
      (`DIAMETRE_MIN`), six at most. Video (`animation_vent`, no 3D render): big rose + revealed
      profile + state text, instants from the `video` section like `VueEnsemble.animer`. Both directions are
      always written: the arrow's, then the opposite ("vers 016°" / "vient de 196°"). `--sens
      depuis` flips the *display* only (met. convention); the YAML `vent.sens` still governs reading.
      One **common radius** for every rose; wind interpolated **per component**, never on the angle
      (`core/vent_polaire.py`, NumPy). Close events share one top label (`_grouper_evenements`).
    - **Lots of trajectories** (`cfd-trajcast lot` / `analyser`, `00_DOC/11_LOTS_DE_TRAJECTOIRES.md`):
      flight conditions only (no position/attitude; rendering still requires attitude). Core
      install needs no render libs (`[rendu]` extra, lazy `__init__`). One CSV per scenario,
      shots concatenated (`tirs_concatenes: true`, new shot when time decreases); dt, αt, φa
      (cfd-doe convention), q̄ from the standard atmosphere — altitude kept, no Reynolds.
      Figures `02_mach_altitude` / `03_incidence_mach` shade **impulse classes** (cells ranked
      by q̄·dt, cumulated to 50/90/99 % — relative to the lot, so readable when q̄ is high
      everywhere) with absolute iso-q̄ contours, not a q̄ colour scale.
    - J0 findings that bind later milestones: OSMesa is **not** in the VTK wheel (crashes) → EGL,
      then EGL llvmpipe, then xvfb (without `DISPLAY` the engine sets
      `VTK_DEFAULT_OPENGL_WINDOW=vtkEGLRenderWindow` itself — `WAYLAND_DISPLAY` must not count,
      VTK only speaks X or EGL); imageio-ffmpeg silently resizes
      1080 → 1088 unless `macro_block_size=1`; encoding, not rendering, is the bottleneck.

- **`tools/installation/installer_lanceurs.py`** — not a package: a stdlib-only (3.9+) script run
  after every `pip install` with the same `python3`. It rewrites every `tools/*` console script
  to `#!/usr/bin/env python3` (pip bakes `sys.executable` and has no option or post-install hook;
  setuptools rewrites any hand-written `#!…python` too), but only when the `python3` on `PATH`
  imports the package (`--forcer` overrides), and never touches a non-pip script. It also
  generates **static** bash completion: each CLI's argparse parser is captured by intercepting
  `parse_args` (run with `--help`, since `cfd-stats` prints help on an empty line without parsing)
  and turned into `~/.local/share/cfd-framework/completion.bash`, sourced from one marked
  `~/.bashrc` line. Tests: `pytest tools/installation` (real bash runs the completion).

Each of these (except `cfd-plot-digitizer`, which is a browser app with no build step at all) has
its own `pyproject.toml` (setuptools, `src/` layout, Python ≥3.9) with a `dev` extra
(`pytest`, `ruff`, `mypy`/`pytest-cov`). There is no workspace tool, no lockfile and no
`requirements.txt` anywhere: you `cd` into a package, install it editable into a venv, and run the
tools directly. Install and test one in isolation, e.g.:

```bash
cd tools/cfd-perf && pip install -e ".[dev]" && pytest
cd tools/cfd-plot && pip install -e ".[dev]" && pytest
```

`tools/cfd-plot` also has an end-to-end fixture/example generator at
`tests/E2E_MULTIPLE_PLOTTING/run_batch_plot.py`.

## Testing the Bash framework

Tests are plain Bash scripts under `tests/`, run directly (no test runner/framework) with
`CFD_FRAMEWORK` exported and `CFD_ADAPTATEUR=mock` so no real solver is needed:

```bash
export CFD_FRAMEWORK="$(pwd)"
bash tests/test_sprint1_2.sh          # end-to-end test
bash tests/lib/test_format.sh         # per-library tests (test_gestion_config.sh, test_utils.sh, ...)
```

`tests/exemple_cas/` and `tests/fixtures/` hold fixture case directories used by these scripts. The
`mock` adapter (`adaptateurs/mock.sh`) exists specifically to make these tests solver-independent —
use it for any new framework-level test rather than requiring a real OpenFOAM install.

## Documentation

Full docs (bilingual FR/EN, MkDocs Material) live in `docs/docs/`, built via `docs/mkdocs.yml`.
`docs/site/` is the generated static output (git-ignored upstream conventionally, though currently
tracked here) — don't hand-edit it, regenerate with `mkdocs build` from `docs/`. Source-of-truth pages:
`docs/docs/architecture/overview.md`, `docs/docs/adapters/overview.md`, `docs/docs/api/format.md`,
`docs/docs/guide/workflow.md`.
