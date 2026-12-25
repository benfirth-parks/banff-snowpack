"""The column model's hourly loop, compiled (ADR-545; owner's eighth list, 2026-12-23): ``fastcol.c`` run from
``column.simulate`` in place of the Python loop, with the same numbers to the last bit. ``run_at`` reads a
run on the way for the regional map (ADR-750).

The Python code in ``column.py`` and ``process.py`` stays the reference and is what runs whenever this module cannot
vouch for the compiled copy. ``run`` returns None, and the caller steps the column in Python, when:

- the reference has changed since the C file was checked against it: ``REFERENCE_SHA`` is the hash of the source of
  every reference function (``reference_functions``), taken from the live objects, so an edited rule on a branch and a
  function replaced at run time by an experiment script both turn the compiled version off;
- the model is another family's (story, scorecard: any extension other than none or exactly ``ProcessExt``);
- there is no C compiler, the build fails, or the built library fails its self-test against numpy and scipy or its
  first run on this computer against the Python version (``_prove``);
- the hour's weather has a gap, or the solver reports a problem (the Python version then raises its own error);
- ``SNOWAGENT_FASTCOL=off``.

Exactness: numpy's array ``exp`` differs from the C library's in the last bit on some processors, and scipy's LAPACK
build may differ from any copy of the algorithm, so the C code calls numpy's own ``exp`` loop and scipy's own
``dgtsv`` through their function pointers. It is built without fused multiply-adds.

After changing a rule: change ``fastcol.c`` to match, run ``python scripts/check_fastcol.py`` (random genomes on built
cases, bit for bit) and ``tests/unit/test_fastcol.py``, then set ``REFERENCE_SHA`` to ``reference_sha()``. Until
then everything still works, at the Python version's speed.
"""

from __future__ import annotations

import copy
import ctypes
import hashlib
import inspect
import logging
import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

SOURCE = Path(__file__).with_name("fastcol.c")
REFERENCE_SHA = "fdf8954dbd855d65"
CFLAGS = ("-O3", "-std=c11", "-fPIC", "-shared", "-ffp-contract=off", "-fno-builtin")
CLASSES = ("PP", "DF", "RG", "FC", "DH", "SH", "MF", "MFcr", "IF")  # the C file's enum
ROWS = ("dz", "ice", "water", "T", "hard0", "rho0", "age", "fac", "dhp", "rnd", "wet_h", "frz", "new", "gbar",
        "bond", "frho", "fage")

# Genes read as they are (a missing one is an error, as in Python), and those with the reference's own default.
GENES = ("col_ground_temp_c", "col_sensor_add_m", "storm_gap_h", "col_albedo_old", "col_albedo_fresh",
         "col_albedo_decay_days", "col_turb_base", "col_turb_wind", "col_lw_offset_wm2", "col_conductivity_mult",
         "col_water_hold_frac", "col_crust_water_frac", "col_viscosity_mult", "col_destructive_mult",
         "col_max_density_kg_m3", "col_facet_gradient_k_m", "col_facet_hours", "col_dh_gradient_k_m",
         "col_dh_hours", "col_round_hours", "col_pp_hours", "col_df_hours", "col_temp_coeff",
         "col_sh_max_wind_ms", "col_sh_destroy_wind_ms", "col_sh_growth_m_h")
GENE_DEFAULTS = {"col_bond_settle": 0.0, "col_bond_exp": 0.18, "col_bond_ref_new": 1.0, "col_bond_ref_rg": 1.0,
                 "col_bond_ref_fc": 1.0, "col_bond_ref_dh": 1.0,
                 "col_cond_fc_mult": 1.0, "col_cond_dh_mult": 1.0, "col_facet_visc_mult": 1.0,
                 "col_facet_visc_cold": 0.0, "col_pit_visc_mult": 1.0, "col_pit_destructive_mult": 1.0,
                 "col_albedo_refresh_mm": 0.0, "col_df_facet_frac": 1.0, "col_df_max_days": 0.0,
                 "col_df_old_fac": 0.5, "col_slow_facet_frac": 1.0, "col_slow_facet_mult": 10.0,
                 "proc_crust_facet_mult": 0.0, "proc_boost_pack_tmax_c": 1.0, "proc_st_albedo_old": 0.0,
                 "proc_st_turb_b": 0.0, "proc_st_warm_c": 1.0, "proc_st_facet_mult": 1.0, "proc_st_round_mult": 0.0,
                 "col_deep_visc_mult": 1.0, "col_deep_visc_from_m": 1.3, "col_dh_size_fac": 0.0,
                 "col_mf_facet_mult": 1.0, "col_mf_resist_tmin_c": -99.0, "col_slow_dh_frac": 1.0,
                 "col_slow_dh_mult": 3.0, "col_slow_dh_hours": 0.0, "proc_crust_base_mult": 0.0,
                 "proc_crust_base_frac": 0.15}
PROCESS_GENES = ("proc_facet_peak_c", "proc_facet_peak_width_k", "proc_facet_density_max", "proc_crust_boost_below",
                 "proc_crust_boost_above", "proc_wet_facet_mult", "proc_nsf_depth_m", "proc_nsf_gradient_k_m",
                 "proc_nsf_hours", "proc_nsf_max_density", "proc_sh_best_wind_ms", "proc_sh_calm_frac",
                 "proc_sh_vapour_ref_hpa", "proc_drift_wind_ms", "proc_slab_density_kg_m3", "proc_ground_cool_frac",
                 "proc_cg_rain_mm", "proc_cg_warm_h", "proc_cg_sun_wm2", "proc_cg_sun_days", "proc_facet_excess_cap")
COLUMN_CONSTANTS = ("LF", "C_ICE", "G", "EPS_SNOW", "SIGMA", "DT", "MAX_DZ_TOP", "MAX_ELEMENTS", "MIN_DZ",
                    "WET_MF_H", "OLD_SNOW_F2", "GRAD_AVG_H", "SH_MIN_BURIED_M", "TURB_Z_M")
PROCESS_CONSTANTS = ("PACK_DEPTH_M", "GROUND_E_FOLD_M", "GROUND_AVG_H", "HARD_MELT_RHO", "SPELL_END_H")
SWITCHES = ("process", "on_kinetics", "on_crust", "on_wet", "on_surface", "on_hoar", "on_wind", "on_ground",
            "on_round", "on_crustgate", "on_duration", "melt_brake", "melt_refreeze", "dh_base_on", "old_facets_on",
            "persist_on", "facet_visc_pit", "slow_where", "crust_facet_lower", "st_warm_all", "sum_compensated",
            "surface_joint", "tidy_keep", "deep_visc_pit", "slow_dh_on")
BASE_LIMITS = ("col_dh_base_m", "col_dh_base_frac")
PARAMS = (*GENES, *GENE_DEFAULTS, *PROCESS_GENES, *COLUMN_CONSTANTS, *PROCESS_CONSTANTS, *SWITCHES, *BASE_LIMITS)
SLOW_WHERE = {"rounded": 1, "lower": 2, "lower_or_new": 3}  # anything else: everywhere


# --------------------------------------------------------------------------------------------- the reference


def reference_functions() -> tuple:
    """Every live function and class whose code ``fastcol.c`` repeats or whose hooks it relies on being empty."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process as pr

    c, e, p, s = cm.Column, cm.ColumnExt, pr.ProcessExt, pr.Spell
    return (cm.run_hours, cm.begin_run, cm.conductivity, cm.element_conductivity, cm.sat_vapour_hpa,
            cm.dew_point_ice_c, cm.stable_factor, cm._surface_temperature, cm._surface_joint,
            cm._heat_system, cm._conduct, cm._phase, cm._percolate, cm._melt_top,
            cm._settle, cm._metamorphism, cm.grain_changes, cm.dh_allowed, cm._set, cm._tidy, cm.new_snow_density,
            cm.snow_fraction, c.append, c.keep, c.merge, c.hs.fget, c.rho.fget,
            e.precip, e.snow_share, e.weather, e.ground_temp, e.before_snowfall, e.metamorphism, e.after_step,
            e.hoar_growth, p.__init__, p.precip, p.snow_share, p.weather, p.ground_temp, p.ground_shift, p.slow_dh, p.start, p.before_snowfall,
            p.metamorphism, p.warm_upper, p.crust_facets, p.hard_refreeze, p.gate, p.after_step, p.hoar_growth,
            pr.jennings_snow_share, s.__init__, s.update, s.opens)


def reference_sha() -> str:
    from snowagent.lab.agents import column as cm

    h = hashlib.sha256(repr(sorted(cm._BASE.items())).encode())
    for f in reference_functions():
        h.update(inspect.getsource(f).encode() + b"\0")
    return h.hexdigest()[:16]


_checked: tuple | None = None
_match = False


def reference_unchanged() -> bool:
    """Whether the live reference code is the code the C file was checked against (hashed again only when one of the
    function objects was replaced)."""
    global _checked, _match
    now = reference_functions()
    if _checked is None or any(a is not b for a, b in zip(now, _checked, strict=True)):
        try:
            _match = reference_sha() == REFERENCE_SHA
        except (OSError, TypeError):  # no source to read
            _match = False
        _checked = now
        if not _match:
            log.warning("column model rules differ from the compiled copy: running the slower Python version "
                        "(see lab/agents/fastcol.py)")
    return _match


# --------------------------------------------------------------------------------------------- the library


class _UFunc(ctypes.Structure):  # the head of numpy's public PyUFuncObject (numpy/ufuncobject.h)
    _fields_ = [("head", ctypes.c_byte * object.__basicsize__), ("nin", ctypes.c_int), ("nout", ctypes.c_int),
                ("nargs", ctypes.c_int), ("identity", ctypes.c_int), ("functions", ctypes.POINTER(ctypes.c_void_p)),
                ("data", ctypes.POINTER(ctypes.c_void_p)), ("ntypes", ctypes.c_int)]


def _exp_loop() -> tuple[int, int | None]:
    u = _UFunc.from_address(id(np.exp))
    if (u.nin, u.nout, u.nargs, u.ntypes) != (1, 1, 2, len(np.exp.types)):
        raise RuntimeError("numpy's ufunc layout is not the expected one")
    i = np.exp.types.index("d->d")
    return u.functions[i], (u.data[i] if u.data else None)


def _gtsv() -> int:
    from scipy.linalg import cython_lapack

    cap = cython_lapack.__pyx_capi__["dgtsv"]
    name_of, pointer_of = ctypes.pythonapi.PyCapsule_GetName, ctypes.pythonapi.PyCapsule_GetPointer
    name_of.restype, name_of.argtypes = ctypes.c_char_p, [ctypes.py_object]
    pointer_of.restype, pointer_of.argtypes = ctypes.c_void_p, [ctypes.py_object, ctypes.c_char_p]
    name = name_of(cap)
    if not name.startswith(b"void (int *, int *,"):
        raise RuntimeError(f"unexpected dgtsv signature {name!r}")
    return pointer_of(cap, name)


def _cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "snowagent"


def _build() -> Path:
    cc = os.environ.get("CC") or next((c for c in ("cc", "gcc", "clang") if shutil.which(c)), None)
    if cc is None:
        raise RuntimeError("no C compiler")
    text = "".join(f"#define P_{name} {i}\n" for i, name in enumerate(PARAMS)) + SOURCE.read_text()
    import scipy

    key = hashlib.sha256("\0".join([text, cc, *CFLAGS, platform.machine(), sys.platform, sys.version, np.__version__,
                                    scipy.__version__]).encode()).hexdigest()[:20]
    out = _cache_dir() / f"fastcol-{key}.so"
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:  # built aside, then renamed: workers may race
        src, lib = Path(tmp) / "fastcol.c", Path(tmp) / "fastcol.so"
        src.write_text(text)
        r = subprocess.run([*cc.split(), *CFLAGS, "-o", str(lib), str(src), "-lm"], capture_output=True, text=True,
                           timeout=120)
        if r.returncode != 0:
            raise RuntimeError(f"compile failed: {r.stderr[-500:]}")
        os.replace(lib, out)
    return out


class _Library:
    def __init__(self) -> None:
        self.path = _build()
        lib = ctypes.CDLL(str(self.path))
        dp, ip = ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int)
        self.run = lib.fastcol_run
        self.run.restype = ctypes.c_int
        self.run.argtypes = [dp, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, dp,
                             ctypes.c_double, dp, ip, ip, ip, ctypes.c_int, dp, dp, ip, ctypes.c_int, dp, ip, ip]
        self.share = lib.fastcol_snow_share
        self.share.restype = None
        self.share.argtypes = [ctypes.c_int, dp, dp, dp, ctypes.c_double, ctypes.c_int, dp]
        self.kernels = lib.fastcol_kernels
        self.kernels.restype = ctypes.c_int
        self.kernels.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, dp, dp, dp, dp, dp,
                                 dp]
        self.cap = int(lib.fastcol_cap())
        self.exp, self.exp_data = _exp_loop()
        self.gtsv = _gtsv()
        self.self_test()

    def self_test(self) -> None:
        """numpy's exp and sum and scipy's tridiagonal solver, called as the C code calls them, against the calls the
        reference makes."""
        from scipy.linalg import solve_banded

        rng = np.random.default_rng(1)
        for n in (*range(2, 40), 90, 127, 128, 129, 200, 300):
            x = rng.uniform(-25.0, 3.0, n)
            k, b = rng.uniform(0.5, 60.0, n - 1), rng.uniform(-900.0, 0.0, n)
            d = rng.uniform(0.01, 30.0, n)
            d[:-1] += k
            d[1:] += k
            ab = np.zeros((3, n))
            ab[0, 1:], ab[1], ab[2, :-1] = -k, d, -k
            want = solve_banded((1, 1), ab, b)
            y, s, lo, dd, up, sol = np.empty(n), np.empty(1), -k, d.copy(), -k, b.copy()
            info = self.kernels(self.exp, self.exp_data, self.gtsv, n, _d(x), _d(y), _d(s),
                                _d(np.concatenate([lo, up])), _d(dd), _d(sol))
            if info != 0 or not (np.array_equal(y, np.exp(x)) and s[0] == x.sum() and np.array_equal(sol, want)):
                raise RuntimeError(f"self-test failed at size {n}")


def _d(a: np.ndarray):
    return a.ctypes.data_as(ctypes.POINTER(ctypes.c_double))


def _i(a: np.ndarray):
    return a.ctypes.data_as(ctypes.POINTER(ctypes.c_int))


def same(a: tuple, b: tuple) -> str:
    """'' when two finished runs ``(column, notes)`` are equal to the last bit, else the first thing that differs."""
    (ca, na), (cb, nb) = a, b
    if len(ca) != len(cb):
        return f"elements {len(ca)} / {len(cb)}"
    for k in ROWS[:14]:  # the bonding state is kept by the compiled loop only
        x, y = getattr(ca, k), getattr(cb, k)
        if not np.array_equal(x, y, equal_nan=x.dtype.kind == "f"):
            return k
    if ca.cls != cb.cls or ca.code != cb.code:
        return "grain"
    if ca.code2 != cb.code2:
        return "second grain"
    return "" if na == nb else f"notes {na} / {nb}"


def _prove(lib: _Library) -> None:
    """The first time a computer (or a new numpy or scipy) builds the library: two made-up snowpack months, compiled
    against Python. A marker beside the library records that they were identical."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process as pr
    from snowagent.lab.genome import default_genome

    marker = lib.path.with_suffix(".proved")
    if marker.is_file():
        return
    for seed, family in enumerate(("process", "column")):
        rng, n = np.random.default_rng(seed), 600
        t = np.arange(1, n + 1) - float(n)
        day, slow = np.sin(2 * np.pi * t / 24), np.sin(2 * np.pi * t / 300)
        wx = cm.Forcing(t=t, ta=-5 + 7 * slow + 5 * day + rng.normal(0, 1.5, n), rh=rng.uniform(0.4, 1.0, n),
                        vw=rng.gamma(2.0, 1.0, n), sw=np.clip(500 * day, 0, None),
                        lw=230 + 25 * slow + rng.normal(0, 15, n),
                        psum=np.where(rng.random(n) < 0.15, rng.gamma(1.0, 2.0, n), 0.0),
                        measured=np.ones(n, dtype=bool), hs=None)
        genome = default_genome(family)
        g = pr.genes_of(genome) if family == "process" else dict(genome.genes)

        def ext(g=g, family=family):
            return pr.ProcessExt(g) if family == "process" else cm.ColumnExt()

        *_, (col, notes, _i) = cm.run_hours(wx, None, g, ext(), "BOW", 0.0)
        e = ext()
        fast = run(cm.begin_run(wx, None, g, e, "BOW"), g, e, 0.0, lib)
        why = "declined" if fast is None else same((col, notes), fast)
        if why or len(col) < 5:
            raise RuntimeError(f"differs from the Python version on this computer ({family}: {why or 'no snow'})")
    marker.write_text("identical to the Python version on this computer\n")


@lru_cache(maxsize=1)
def library() -> _Library | None:
    try:
        lib = _Library()
        _prove(lib)
        return lib
    except Exception as exc:  # any trouble: the Python version runs
        log.warning("compiled column model not available (%s): running the slower Python version", exc)
        return None


def enabled() -> bool:
    return os.environ.get("SNOWAGENT_FASTCOL", "on").lower() not in ("off", "0", "no")


# --------------------------------------------------------------------------------------------- one run


def _params(g: dict, ext, process: bool) -> np.ndarray:
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process as pr

    v = {k: g[k] for k in GENES}
    v |= {k: g.get(k, d) for k, d in GENE_DEFAULTS.items()}
    v |= {k: g[k] if process else 0.0 for k in PROCESS_GENES}
    v |= {k: getattr(cm, k) for k in COLUMN_CONSTANTS} | {k: getattr(pr, k) for k in PROCESS_CONSTANTS}
    on = ext.on if process else {}
    v |= {f"on_{k}": on.get(k, False) for k in ("kinetics", "crust", "wet", "surface", "hoar", "wind", "ground",
                                                "round", "crustgate", "duration")}
    v |= {"process": process, "melt_brake": process and ext.melt_brake,
          "melt_refreeze": process and ext.melt_refreeze,
          "dh_base_on": g.get("col_dh_base", "off") == "on", "old_facets_on": g.get("col_old_facets", "off") == "on",
          "persist_on": g.get("col_facet_persist", "off") == "on",
          "facet_visc_pit": g.get("col_facet_visc_scope", "all") == "pit",
          "slow_where": SLOW_WHERE.get(str(g.get("col_slow_facet_where", "all")), 0),
          "crust_facet_lower": str(g.get("proc_crust_facet_where", "all")) == "lower",
          "deep_visc_pit": g.get("col_deep_visc_scope", "all") == "pit",
          "slow_dh_on": process and ext.slow_dh(g),
          "surface_joint": g.get("col_surface_joint", "off") == "on",
          "tidy_keep": g.get("col_tidy_keep", "off") == "on",
          "st_warm_all": str(g.get("proc_st_warm_scope", "station")) == "all",
          "sum_compensated": sys.version_info >= (3, 12),
          "col_dh_base_m": g.get("col_dh_base_m", cm.DH_BASE_M),
          "col_dh_base_frac": g.get("col_dh_base_frac", cm.DH_BASE_FRAC)}
    return np.array([float(v[k]) for k in PARAMS])


def _hours(lib: _Library, g: dict, ext, process: bool, st, horizon_h: float) -> np.ndarray | None:
    """The eleven hourly inputs of ``fastcol_run`` from the run's first hour, or None when one has a gap."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process as pr

    wx, i0 = st.wx, st.i0
    late = np.flatnonzero(wx.t[i0:] > horizon_h + 1e-6)
    sl = slice(i0, i0 + int(late[0]) if len(late) else len(wx.t))
    ta, vw, rh, sw, lw = (np.ascontiguousarray(a[sl], dtype=float) for a in (wx.ta, wx.vw, wx.rh, wx.sw, wx.lw))
    p = wx.psum[sl] * np.where(wx.measured[sl], st.plot_mult, 1.0)
    if process and ext.catch != "off":
        p = np.array([ext.precip(g, i, wx, float(x)) for i, x in enumerate(p, start=sl.start)], dtype=float)
    share = np.asarray(cm.snow_fraction(ta, g["col_rain_snow_mid_c"], g["col_rain_snow_width_k"]), dtype=float)
    if process and ext.phase != "off":
        share = np.ascontiguousarray(share).copy()
        a, b, c = pr.JM19_BI
        lib.share(len(ta), _d(ta), _d(rh), _d(np.array([a, b, c])), float(g.get("proc_phase_shift_k", 0.0)),
                  int(ext.phase == "on"), _d(share))
    rho = np.asarray(cm.new_snow_density(ta, vw, g), dtype=float)
    hs = wx.hs[sl] * st.hs_scale if wx.hs is not None else np.full(len(ta), math.nan)
    station = wx.station[sl].astype(float) if wx.station is not None else np.zeros(len(ta))
    shift = np.zeros(len(ta))
    if process and float(g.get("proc_ground_late_k", 0.0)) != 0.0:  # ADR-297
        shift = np.array([ext.ground_shift(g, float(x)) for x in wx.t[sl]], dtype=float)
    out = np.vstack([ta, vw, rh, sw, lw, p, share, rho, hs, station, shift])
    return out if np.isfinite(out[:8]).all() else None


def handles(ext) -> bool:
    """Whether the compiled loop may step this model here (checked before the run begins, as an extension of another
    family must be told of its start only once)."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process as pr

    return (enabled() and (type(ext) is pr.ProcessExt or type(ext) is cm.ColumnExt) and reference_unchanged()
            and library() is not None)


@dataclass
class Track:
    """What ``run`` is to keep on the way: the snow depth after every hour, and the column at the hours ``at``."""

    at: list[int]  # hours on the run's own clock (0: its first hour), in increasing order
    hs: np.ndarray | None = None  # filled by the run, one per hour stepped
    cols: list = field(default_factory=list)  # filled by the run, one Column per hour of ``at``


def run(st, g: dict, ext, horizon_h: float, lib: _Library | None = None, track: Track | None = None):
    """The column at ``horizon_h`` and its notes from a run just begun (``column.begin_run``), or None when the
    Python loop has to do it. ``st`` and ``track`` are only changed when the run succeeds."""
    from snowagent.lab.agents import process as pr

    process = type(ext) is pr.ProcessExt
    lib = lib or library()
    col = st.col
    n = len(col)
    if lib is None or n > lib.cap or col.hist is not None:
        return None
    wx = _hours(lib, g, ext, process, st, horizon_h)
    if wx is None:
        return None
    names = list(CLASSES)  # reported codes: the model's own, then the pit's
    for c in col.code:
        if c not in names:
            names.append(c)
    seconds = list(dict.fromkeys(c for c in col.code2 if c is not None))  # the pit's second types; -1 for none
    state = np.empty((len(ROWS), lib.cap))
    for k, name in enumerate(ROWS):
        state[k, :n] = getattr(col, name)
    cls, code = np.zeros(lib.cap, dtype=np.intc), np.zeros(lib.cap, dtype=np.intc)
    cls[:n] = [CLASSES.index(c) for c in col.cls]
    code[:n] = [names.index(c) for c in col.code]
    code2 = np.full(lib.cap, -1, dtype=np.intc)
    code2[:n] = [-1 if c is None else seconds.index(c) for c in col.code2]
    tot = np.zeros(5)
    kept: tuple = (None, None, 0, None, None, None)  # nothing on the way
    if track is not None:
        if any(b <= a for a, b in pairwise([-1, *track.at])) or (track.at and track.at[-1] >= wx.shape[1]):
            raise ValueError("track.at must be increasing hours inside the run")
        hs, at, k = np.zeros(wx.shape[1]), np.array(track.at, dtype=np.intc), len(track.at)
        snap, snap_int = np.empty((k, len(ROWS), lib.cap)), np.empty((k, 3, lib.cap), dtype=np.intc)
        snap_n = np.zeros(k, dtype=np.intc)
        kept = (_d(hs), _i(at), k, _d(snap), _i(snap_int), _i(snap_n))
    m = lib.run(_d(_params(g, ext, process)), lib.exp, lib.exp_data, lib.gtsv, wx.shape[1], _d(wx),
                float(st.hs_off), _d(state), _i(cls), _i(code), _i(code2), n, _d(tot), *kept)
    if m < 0:
        return None

    def fill(c, rows, kinds, m):
        for k, name in enumerate(ROWS):
            setattr(c, name, rows[k, :m].astype(bool) if name == "new" else rows[k, :m].copy())
        c.cls = [CLASSES[k] for k in kinds[0][:m]]
        c.code = [names[k] for k in kinds[1][:m]]
        c.code2 = [None if k < 0 else seconds[k] for k in kinds[2][:m]]
        return c

    fill(col, state, (cls, code, code2), m)
    if track is not None:
        track.hs = hs
        track.cols = [fill(type(col).empty(), snap[k], snap_int[k], int(snap_n[k])) for k in range(len(snap_n))]
    # numpy and Python round halves of a printed digit differently: keep the type the Python loop ends up with
    sensor, melt = tot[0] if tot[0] else 0.0, tot[3] if tot[4] else 0.0
    st.notes |= {"hours": wx.shape[1], "sensor_snow_m": round(sensor, 3), "precip_snow_mm": round(float(tot[1]), 3),
                 "rain_mm": round(float(tot[2]), 3), "melt_mm": round(melt, 3)}
    return col, st.notes


def run_at(wx, pit, g: dict, new_ext, plot: str, horizon_h: float, hours):
    """A run read on the way (the regional map, ADR-750): the snow depth (m) after each hour of ``wx`` (NaN for an hour
    not stepped) and an iterator of ``(column, i)`` at the hours ``hours`` (indices into ``wx.t``; those outside the run
    are left out), in time order. Compiled where ``handles`` allows it, otherwise ``column.run_hours``: the same numbers
    either way. ``new_ext`` makes a fresh extension (``main_model.model_parts``)."""
    from snowagent.lab.agents import column as cm

    want = sorted({int(i) for i in hours})
    depth = np.full(len(wx.t), np.nan)
    ext = new_ext()
    if handles(ext):
        st = cm.begin_run(wx, pit, g, ext, plot)
        late = np.flatnonzero(wx.t[st.i0:] > horizon_h + 1e-6)
        end = st.i0 + int(late[0]) if len(late) else len(wx.t)
        want = [i for i in want if st.i0 <= i < end]
        track = Track([i - st.i0 for i in want])
        if run(st, g, ext, horizon_h, track=track) is not None:
            depth[st.i0:end] = track.hs
            return depth, zip(track.cols, want, strict=True)
        ext = new_ext()
    picked, wanted = [], set(want)
    for col, _notes, i in cm.run_hours(wx, pit, g, ext, plot, horizon_h):
        if i < 0:
            continue
        depth[i] = col.hs
        if i in wanted:
            picked.append((copy.deepcopy(col), i))
    return depth, iter(picked)


__all__ = ["REFERENCE_SHA", "Track", "enabled", "handles", "library", "reference_sha", "reference_unchanged", "run",
           "run_at", "same"]
