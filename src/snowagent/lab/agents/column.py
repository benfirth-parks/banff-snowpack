"""Column agent: the lab's own layered snowpack model, written for the study plots, with no SNOWPACK in it
(ADR-118; owner 2026-11-18: "run something where SNOWPACK is not involved to see if we can evolve something better
for these specific locations").

One flat column of snow elements (bottom first) stepped hour by hour from the latest visible pit of the season
(its layers, grain forms and hardness as observed; snow-free from the first visible hour when the season has no
pit yet) to the valid time. Every rate and threshold is a gene (``config/lab.yaml``, blocks ``col_*``); the
defaults are textbook values chosen before any scoring, not fitted. Per hour:

1. **Snowfall.** Until the last observed hour the plot's snow depth sensor (QC ok, despiked and gap-bridged as the
   SNOWPACK agent's ADR-100 forcing) adds new snow whenever it reads more than ``col_sensor_add_m`` above the model
   (the sensor's offset from the pit's depth at the start is removed by ``col_sensor_offset_weight``); without a
   usable sensor and after it, precipitation x the plot's adopted factor (gauge, or ERA5 for reanalysis hours,
   ADR-024/038/106) x ``col_precip_mult_<plot>``, raw on GFS hours as the site. Rain-snow split by a linear ramp;
   new-snow density from temperature and wind (block ``new_snow``). Rain enters the top as liquid water.
2. **Surface energy balance.** Absorbed shortwave (albedo decaying from fresh to old snow with the days since
   snowfall), incoming longwave (+ ``col_lw_offset_wm2``), emitted longwave, a bulk turbulent exchange
   ``(col_turb_base + col_turb_wind x wind) x (Ta - Ts)`` and conduction from the top element give the surface
   temperature (at most 0 degC); the surplus at 0 degC melts snow.
3. **Heat conduction** through the elements (implicit, one hour), conductivity from density (Sturm et al. 1997) x
   ``col_conductivity_mult``, ground at ``col_ground_temp_c``. Phase change: water in an element below 0 degC
   refreezes; an element warmed above 0 degC melts.
4. **Water.** Melt and rain percolate downward; each element holds ``col_water_hold_frac`` of its ice mass; water
   meeting cold snow refreezes there. An element that refroze at least ``col_crust_water_frac`` of its mass and is
   dry again becomes a melt-freeze crust (MFcr); one wet for 12 h is a melt form (MF).
5. **Settlement** under the weight above (viscosity of Anderson 1976 / Jordan 1991: 3.6e6 N s m-2 x exp(0.08 K-1 x
   cold) x exp(0.021 x density), times ``col_viscosity_mult``) and destructive metamorphism of new snow (x
   ``col_destructive_mult``), faster when wet.
6. **Grain metamorphism** by the temperature gradient across each dry element: above ``col_facet_gradient_k_m``
   faceting progresses (``col_facet_hours`` at twice the threshold near 0 degC), slower in the cold
   (``col_temp_coeff``); facets under at least ``col_dh_gradient_k_m`` for ``col_dh_hours`` become depth hoar;
   under a weak gradient new snow decomposes (PP -> DF after ``col_pp_hours``, DF -> RG after ``col_df_hours``) and
   facets round (``col_round_hours``).
7. **Surface hoar** grows by ``col_sh_growth_m_h`` in hours with the surface below the air's dew point, wind at most
   ``col_sh_max_wind_ms`` and no precipitation; wind above ``col_sh_destroy_wind_ms``, rain or melt removes it from
   the surface; new snow buries it.

Switch ``col_old_facets`` (ADR-128, off unless a run starts with it on): the last pit's facets and depth hoar keep
the observer's hardness and do not round back to rounded grains in dry snow.

Switch ``col_dh_base`` (ADR-154, owner rule 2026-11-24: "99% depth hoar occurs at the base of the snow pack, never
at the surface"): facets turn into depth hoar only in an element whose bottom is within ``col_dh_base_m`` of the
ground and in the lowest ``col_dh_base_frac`` of the snow depth; higher up they stay facets. Depth hoar the observer drew in the start pit is left as drawn.

Output: adjacent elements of one grain form within ``hardness_merge_tol`` hand hardness are one layer. Hardness:
pit layers keep the observer's hardness, shifted by their density change; model-made layers take the pits'
density-hardness relation (ADR-039) plus ``col_hard_facet_offset`` for facets and depth hoar; crusts at least
Pencil. Presence ``presence_confidence``; facets, depth hoar and surface hoar in snow that fell since the last pit x
``col_new_weak_factor`` (as SNOWPACK's ADR-103 gene).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd
from scipy.linalg import solve_banded

from snowagent.lab.agents.common import (
    DH_BASE_FRAC,
    DH_BASE_M,
    SIGMA,
    Lyr,
    build_prediction,
    density_from_hardness,
    hardness_from_density,
    insufficient,
    latest_season_pit,
    new_snow_density,
    pit_snow_depth,
    snow_fraction,
)
from snowagent.lab.schemas.benchmark import ForecastSource, VisibleBenchmarkCase
from snowagent.lab.schemas.genome import AgentFamily, AgentGenome
from snowagent.lab.schemas.prediction import SnowpackPrediction
from snowagent.lab.schemas.profile import CriticalClass

AGENT_VERSION = "column-1"
LF = 334000.0  # latent heat of fusion, J kg-1
C_ICE = 2100.0  # heat capacity of ice, J kg-1 K-1
RHO_ICE = 917.0
G = 9.81
EPS_SNOW = 0.98
DT = 3600.0
MAX_DZ_TOP, MAX_DZ = 0.03, 0.06  # element size: new snow and the top 30 cm; deeper pit layers
MAX_ELEMENTS = 90
MIN_DZ = 2e-4
WET_MF_H = 12.0  # hours wet that make a melt form
TURB_Z_M = 2.0  # ADR-605: measurement height for the stable-layer Richardson number
OLD_SNOW_F2 = 4.0  # Crocus (Vionnet et al. 2012) viscosity factor for coarse old grains
GRAD_AVG_H = 24.0  # the gradient that drives metamorphism is averaged over about this many hours
GS_GRAD_LO, GS_GRAD_HI = 15.0, 70.0  # K m-1: no grain growth below, the full rate from here (ADR-1022)
GS_T_LO, GS_T_HI = -40.0, -6.0  # degC
GS_RHO_LO, GS_RHO_HI = 150.0, 400.0  # kg m-3: the full rate up to here, none from here
SH_MIN_BURIED_M = 0.002  # buried surface hoar thinner than this joins the snow below (SNOWPACK: 2 mm)
CRUST_MIN_HARD = 4.0  # Pencil
NEW_WEAK = (CriticalClass.facets, CriticalClass.depth_hoar, CriticalClass.surface_hoar)
PLOT_GENE = {"BOW": "col_precip_mult_bow", "GOAT": "col_precip_mult_goat", "SIMP": "col_precip_mult_simp",
             "PARK": "col_precip_mult_park"}  # ADR-172


PLOT_SENSOR_GENE = {"PARK": "sensor_scale_park"}  # ADR-181
PLOT_SENSOR_USE_GENE = {"PARK": "sensor_use_park"}  # ADR-184


def plot_sensor_used(g: dict, plot: str) -> bool:
    """False when the genome turns the plot's snow depth sensor off (ADR-184): the column then takes its new snow from
    precipitation (gauge, ERA5 or GFS with the plot's factors) as in a winter without a sensor; True elsewhere."""
    name = PLOT_SENSOR_USE_GENE.get(plot)
    return str(g.get(name, "on")) != "off" if name else True


def plot_sensor_scale(g: dict, plot: str) -> float:
    """The factor from the snow depth sensor's reading to the plot's depth (ADR-181): Parker Ridge's sensor is at Big
    Bend, a windier site 2.9 km away that holds less snow than the plot in the trees; 1 elsewhere."""
    name = PLOT_SENSOR_GENE.get(plot)
    return float(g.get(name, 1.0)) if name else 1.0


def plot_snow_mult(g: dict, plot: str) -> float:
    """The plot's snowfall multiplier: its own gene where the genome has one, else Bow Summit's (as every plot
    outside Banff took before ADR-172, and still does in families without a Parker gene)."""
    name = PLOT_GENE.get(plot)
    return float(g[name] if name in g else g["col_precip_mult_bow"])

# model grain state codes (internal) -> IACS code reported
_BASE = {"PP": "PP", "DF": "DF", "RG": "RG", "FC": "FC", "DH": "DH", "SH": "SH", "MF": "MF", "MFcr": "MFcr",
         "IF": "IF"}


def _class_of(code: str) -> str:
    """A pit's IACS code -> the model's state class."""
    if not code or code == "UNKNOWN":
        return "RG"
    if code.startswith("MFcr") or code.startswith("IF"):
        return "MFcr"
    for k in ("PP", "DF", "RG", "FC", "DH", "SH", "MF"):
        if code.startswith(k):
            return k
    if code.startswith("MM"):
        return "RG"
    return "RG"


@dataclass
class Column:
    """Elements bottom first. ``code``: the grain form reported (a pit's own code until the model changes it)."""

    dz: np.ndarray
    ice: np.ndarray  # ice mass, kg m-2
    water: np.ndarray  # liquid water, kg m-2 (= mm)
    T: np.ndarray  # degC
    cls: list[str]
    code: list[str]
    hard0: np.ndarray  # observer hardness (NaN for model-made snow)
    rho0: np.ndarray  # density when the hardness was observed
    age: np.ndarray  # hours
    fac: np.ndarray  # faceting progress (1 = facets)
    dhp: np.ndarray  # depth hoar progress
    rnd: np.ndarray  # rounding progress
    wet_h: np.ndarray
    frz: np.ndarray  # refrozen water since the element was last dry and cold, kg m-2
    new: np.ndarray  # fell during the run (after the start pit)
    gbar: np.ndarray  # temperature gradient (K m-1, positive = warmer below) averaged over about a day
    gsz: np.ndarray  # grain growth under a temperature gradient, a tally in days at the full rate (ADR-1022)
    hist: np.ndarray | None = None  # per-element history features (n x k), for models that keep them (ADR-120)
    code2: list[str | None] = field(default_factory=list)  # the second grain type a start pit wrote (ADR-504)

    @classmethod
    def empty(cls, n_hist: int = 0) -> Column:
        z = np.zeros(0)
        return cls(z.copy(), z.copy(), z.copy(), z.copy(), [], [], z.copy(), z.copy(), z.copy(), z.copy(), z.copy(),
                   z.copy(), z.copy(), z.copy(), np.zeros(0, dtype=bool), z.copy(), z.copy(),
                   np.zeros((0, n_hist)) if n_hist else None)

    def __len__(self) -> int:
        return len(self.dz)

    @property
    def hs(self) -> float:
        return float(self.dz.sum())

    @property
    def rho(self) -> np.ndarray:
        return (self.ice + self.water) / np.maximum(self.dz, 1e-6)

    _ARR = ("dz", "ice", "water", "T", "hard0", "rho0", "age", "fac", "dhp", "rnd", "wet_h", "frz", "new", "gbar",
            "gsz")

    def append(self, dz: float, ice: float, T: float, cls_: str, code: str, hard0: float = math.nan,
               rho0: float = math.nan, age: float = 0.0, fac: float = 0.0, dhp: float = 0.0, rnd: float = 0.0,
               new: bool = True, code2: str | None = None) -> None:
        vals = {"dz": dz, "ice": ice, "water": 0.0, "T": T, "hard0": hard0, "rho0": rho0, "age": age, "fac": fac,
                "dhp": dhp, "rnd": rnd, "wet_h": 0.0, "frz": 0.0, "new": new, "gbar": 0.0, "gsz": 0.0}
        for k in self._ARR:
            setattr(self, k, np.append(getattr(self, k), vals[k]))
        if self.hist is not None:
            self.hist = np.vstack([self.hist, np.zeros((1, self.hist.shape[1]))])
        self.cls.append(cls_)
        self.code.append(code)
        self.code2.append(code2)

    def keep(self, mask: np.ndarray) -> None:
        for k in self._ARR:
            setattr(self, k, getattr(self, k)[mask])
        if self.hist is not None:
            self.hist = self.hist[mask]
        self.cls = [c for c, m in zip(self.cls, mask, strict=True) if m]
        self.code = [c for c, m in zip(self.code, mask, strict=True) if m]
        self.code2 = [c for c, m in zip(self.code2, mask, strict=True) if m]

    def merge(self, i: int) -> None:
        """Element i+1 into i (mass-weighted state; the thicker one's grain form)."""
        j = i + 1
        wi, wj = self.ice[i] + 1e-9, self.ice[j] + 1e-9
        w = wi + wj
        for k in ("T", "age", "fac", "dhp", "rnd", "wet_h", "gbar", "gsz"):
            a = getattr(self, k)
            a[i] = (a[i] * wi + a[j] * wj) / w
        if self.hist is not None:
            self.hist[i] = (self.hist[i] * wi + self.hist[j] * wj) / w
        for k in ("hard0", "rho0"):
            a = getattr(self, k)
            a[i] = a[i] if self.dz[i] >= self.dz[j] else a[j]
        if self.dz[j] > self.dz[i]:
            self.cls[i], self.code[i], self.code2[i] = self.cls[j], self.code[j], self.code2[j]
        self.new[i] = self.new[i] or self.new[j]
        for k in ("dz", "ice", "water", "frz"):
            a = getattr(self, k)
            a[i] += a[j]
        mask = np.ones(len(self), dtype=bool)
        mask[j] = False
        self.keep(mask)


# --------------------------------------------------------------------------------------------- forcing


@dataclass
class Forcing:
    t: np.ndarray  # hours after as-of (end of hour)
    ta: np.ndarray  # degC at the plot
    rh: np.ndarray
    vw: np.ndarray
    sw: np.ndarray
    lw: np.ndarray
    psum: np.ndarray  # mm, the plot's adopted factor applied on measured hours (raw GFS)
    measured: np.ndarray  # True: the precipitation gene applies (not GFS)
    hs: np.ndarray | None  # sensor snow depth (m), NaN after the switch; None without a usable sensor
    dw: np.ndarray | None = None  # wind direction, degrees the wind blows from (0 where the record has none)
    gauge: np.ndarray | None = None  # True: the hour's precipitation is the plot's gauge (not reanalysis or GFS)
    gauge_factor: float = 1.0  # the plot's adopted gauge factor, already in ``psum`` on gauge hours
    station: np.ndarray | None = None  # True: the hour's air temperature is a plot station's (not reanalysis, not GFS)


_FORCING_CACHE: dict[tuple, tuple[VisibleBenchmarkCase, Forcing]] = {}


def _plot_factors(plot_id: str) -> tuple[float, float]:
    from snowagent.lab.agents.snowpack import plot_record

    p = plot_record(plot_id)
    f = float(p.get("psum_factor", 1.0))
    return f, float(p.get("era5_psum_factor", f))


def column_forcing(case: VisibleBenchmarkCase, start_rel_h: float) -> Forcing:
    """The visible weather as the SNOWPACK agent's forcing builder makes it (plot elevation, gaps filled), from the
    first visible hour; the sensor snow depth from ``start_rel_h`` (the run start) to the switch (ADR-100)."""
    key = (id(case), round(start_rel_h, 3))
    hit = _FORCING_CACHE.get(key)
    if hit is not None and hit[0] is case:
        return hit[1]
    from snowagent.lab.agents.snowpack import (
        _hours_frame,
        engine_forcing,
        measured_snow_depth,
        reference_time,
    )

    gauge, era5 = _plot_factors(case.site.plot_id)
    f, _ = engine_forcing(case, 1.0)  # factors applied below, per hour
    ref = pd.Timestamp(reference_time(case.as_of_day_of_year))
    h = _hours_frame(case)
    h.index = pd.DatetimeIndex([ref + pd.Timedelta(hours=float(t)) for t in h.index]).round("h")
    h = h[~h.index.duplicated(keep="first")].reindex(f.index)
    gfs = h["gfs"].eq(True).to_numpy()
    era5_h = h["psum_src"].astype(str).str.startswith("era5").to_numpy()
    ta_src = h["ta_src"].astype(object)
    station = (ta_src.notna() & ~ta_src.astype(str).str.startswith("era5")).to_numpy() & ~gfs
    fac = np.where(gfs, 1.0, np.where(era5_h, era5, gauge))
    t = ((f.index - ref) / pd.Timedelta(hours=1)).to_numpy(dtype=float)
    start = ref + pd.Timedelta(hours=float(start_rel_h)) if math.isfinite(start_rel_h) else f.index[0]
    hs = None
    if start < f.index[-1]:
        hs_s, switch = measured_snow_depth(case, f.index, ref, max(start.floor("h"), f.index[0]), f.index[-1])
        if hs_s is not None:
            hs = hs_s.to_numpy(dtype=float)
    out = Forcing(t=t, ta=f["ta"].to_numpy() - 273.15, rh=f["rh"].to_numpy(), vw=f["vw"].to_numpy(),
                  sw=f["iswr"].to_numpy(), lw=f["ilwr"].to_numpy(), psum=f["psum"].to_numpy() * fac,
                  measured=~gfs, hs=hs, dw=f["dw"].to_numpy() if "dw" in f else None, gauge=~gfs & ~era5_h,
                  gauge_factor=gauge, station=station)
    if len(_FORCING_CACHE) >= 8:
        _FORCING_CACHE.pop(next(iter(_FORCING_CACHE)))
    _FORCING_CACHE[key] = (case, out)
    return out


# --------------------------------------------------------------------------------------------- physics


def conductivity(rho: np.ndarray, mult: float) -> np.ndarray:
    """Effective conductivity of snow (Sturm et al. 1997), W m-1 K-1."""
    r = np.clip(rho, 50.0, 917.0) / 1000.0
    k = np.where(r < 0.156, 0.023 + 0.234 * r, 0.138 - 1.01 * r + 3.233 * r * r)
    return np.clip(k, 0.02, 2.2) * mult


def element_conductivity(g: dict, col: Column, sl: slice = slice(None)) -> np.ndarray:
    """Conductivity of the column's elements: by density, times ``col_conductivity_mult``, and with ADR-277 times
    ``col_cond_fc_mult`` for facets and ``col_cond_dh_mult`` for depth hoar (measured depth hoar passes heat less well
    than other snow of its density; at the defaults of 1 nothing changes)."""
    k = conductivity(col.rho[sl], g["col_conductivity_mult"])
    fc, dh = g.get("col_cond_fc_mult", 1.0), g.get("col_cond_dh_mult", 1.0)
    if fc != 1.0 or dh != 1.0:
        cls_ = np.asarray(col.cls[sl])
        k = k * np.where(cls_ == "FC", fc, np.where(cls_ == "DH", dh, 1.0))
    return k


def sat_vapour_hpa(t_c: np.ndarray | float) -> np.ndarray:
    """Saturation vapour pressure over ice, hPa."""
    t = np.asarray(t_c, dtype=float)
    return 6.112 * np.exp(22.46 * t / (272.62 + t))


def dew_point_ice_c(ta_c: float, rh: float) -> float:
    e = max(rh, 0.05) * 6.112 * math.exp(17.62 * ta_c / (243.12 + ta_c))  # over water (station RH)
    x = math.log(e / 6.112)
    return 272.62 * x / (22.46 - x)


def _start_from_pit(col: Column, pit, t_air: float, tg: float, g: dict | None = None) -> None:
    """Elements from the pit's layers (bottom first), split to element size; gaps take the layer below. ``g``
    carries the mixed-layer start settings (ADR-504); without it a layer starts from its first grain type alone."""
    mix = (float(g.get("col_pit_mix_fac", 0.0)), float(g.get("col_pit_mix_dhp", 0.0))) if g else (0.0, 0.0)
    hs = pit_snow_depth(pit) or 0.0
    lays = sorted((ly for ly in pit.layers if ly.bottom_depth_m > ly.top_depth_m), key=lambda x: -x.bottom_depth_m)
    temps = sorted((p.depth_m, p.temperature_c) for p in pit.temperatures if p.depth_m <= hs + 1e-6)
    z = 0.0  # height above ground
    prev = None
    for ly in lays + [None]:
        if ly is None:
            top_h = hs
            src = prev
        else:
            bot_h, top_h = max(0.0, hs - ly.bottom_depth_m), max(0.0, hs - ly.top_depth_m)
            if bot_h > z + 1e-3 and prev is None:  # snow below the lowest recorded layer
                src = ly
                _fill(col, z, bot_h, src, hs, temps, t_air, tg, mix)
                z = bot_h
            elif bot_h > z + 1e-3:
                _fill(col, z, bot_h, prev, hs, temps, t_air, tg, mix)
                z = bot_h
            src = ly
        if src is None or top_h <= z + 1e-4:
            prev = src if ly is not None else prev
            continue
        _fill(col, max(z, 0.0), top_h, src, hs, temps, t_air, tg, mix)
        z = top_h
        prev = src


def mixed_start(ly, c: str, mix: tuple[float, float]) -> tuple[float, float]:
    """ADR-504: (faceting progress, depth-hoar progress) a start-pit layer of class ``c`` begins with. A layer of
    rounded grains the observer wrote with facets as the second type (or as RGxf) starts part-way to facets
    (``mix[0]``); a facet layer with depth hoar as the second type starts part-way to depth hoar (``mix[1]``). At
    (0, 0), the default, the second type is ignored as before."""
    first, second = ly.grain_primary or "", getattr(ly, "grain_secondary", None) or ""
    fac = 1.0 if c in ("FC", "DH") else 0.0
    dhp = 1.0 if c == "DH" else 0.0
    if c == "RG" and mix[0] > 0.0 and (second[:2] == "FC" or "RGxf" in (first[:4], second[:4])):
        fac = min(mix[0], 0.99)
    if c == "FC" and mix[1] > 0.0 and second[:2] == "DH":
        dhp = min(mix[1], 0.99)
    return fac, dhp


def _fill(col: Column, z0: float, z1: float, ly, hs: float, temps, t_air: float, tg: float,
          mix: tuple[float, float] = (0.0, 0.0)) -> None:
    code = ly.grain_primary or "UNKNOWN"
    c = _class_of(code)
    fac0, dhp0 = mixed_start(ly, c, mix)
    hard = ly.hardness_index if ly.hardness_index is not None else math.nan
    rho = ly.density_kg_m3 or density_from_hardness(hard if np.isfinite(hard) else None,
                                                     default=300.0 if c not in ("PP", "DF") else 150.0)
    if c == "MFcr":
        rho = max(rho, 400.0)
    reported = code if code != "UNKNOWN" else "RG"
    n = max(1, int(math.ceil((z1 - z0) / (MAX_DZ_TOP if hs - z1 < 0.3 else MAX_DZ) - 1e-9)))
    edges = np.linspace(z0, z1, n + 1)
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        depth = hs - (a + b) / 2
        if temps:
            T = float(np.interp(depth, [d for d, _ in temps], [v for _, v in temps]))
        else:
            T = tg + (min(t_air, 0.0) - tg) * (a + b) / 2 / max(hs, 1e-3)
        col.append(b - a, (b - a) * rho, min(T, 0.0), c, reported, hard, rho,
                   age=0.0 if c == "PP" else 48.0 if c == "DF" else 240.0,
                   fac=fac0, dhp=dhp0, rnd=1.0 if c == "RG" else 0.0, new=False,
                   code2=getattr(ly, "grain_secondary", None))


def stable_factor(ta: float, ts: float, vw: float, b: float) -> float:
    """Turbulent exchange damped in a stable surface layer (air warmer than the snow surface), as 1 / (1 + b Ri) with
    the bulk Richardson number Ri = g z (Ta - Ts) / (T u^2) at z = 2 m (wind at least 0.5 m/s); 1 when the air is not
    warmer (tried on every hour as ADR-233)."""
    if ta <= ts:
        return 1.0
    u = max(vw, 0.5)
    ri = G * TURB_Z_M * (ta - ts) / ((ta + 273.15) * u * u)
    return 1.0 / (1.0 + b * ri)


def _surface_temperature(g: dict, col: Column, ta: float, vw: float, sw: float, lw: float, albedo: float,
                         stable_b: float = 0.0) -> tuple[float, float]:
    """(surface temperature degC, melt energy J m-2 over the hour) from the linearised balance; ``stable_b`` above 0
    damps the turbulent exchange under warm air (``stable_factor``)."""
    k_top = float(element_conductivity(g, col, slice(-1, None))[0])
    cond = 2.0 * k_top / max(col.dz[-1], 1e-3)
    h0 = g["col_turb_base"] + g["col_turb_wind"] * vw
    h = h0
    q_in = (1.0 - albedo) * sw + EPS_SNOW * (lw + g["col_lw_offset_wm2"])
    ts = min(ta, 0.0)
    for _ in range(3):
        if stable_b > 0.0:
            h = h0 * stable_factor(ta, ts, vw, stable_b)
        tk = ts + 273.15
        f = q_in - EPS_SNOW * SIGMA * tk**4 + h * (ta - ts) + cond * (col.T[-1] - ts)
        df = -4.0 * EPS_SNOW * SIGMA * tk**3 - h - cond
        ts = ts - f / df
    if ts >= 0.0:
        tk = 273.15
        if stable_b > 0.0:
            h = h0 * stable_factor(ta, 0.0, vw, stable_b)
        surplus = q_in - EPS_SNOW * SIGMA * tk**4 + h * ta + cond * col.T[-1]
        return 0.0, max(surplus, 0.0) * DT
    return max(ts, -60.0), 0.0


def _heat_system(g: dict, col: Column, tg: float) -> tuple[np.ndarray, np.ndarray, float]:
    """The implicit hour of heat conduction as a tridiagonal system: (bands, right-hand side without the surface's
    share, conductance between the surface and the top element's middle). The surface adds conductance x its
    temperature to the last right-hand side."""
    n = len(col)
    k = element_conductivity(g, col)
    cap = np.maximum(col.ice * C_ICE, 50.0) / DT  # J m-2 K-1 per second
    r = np.maximum(col.dz, 1e-4) / (2.0 * k)
    k_int = 1.0 / (r[:-1] + r[1:]) if n > 1 else np.zeros(0)  # between i and i+1
    k_bot = 1.0 / r[0]
    k_top = 1.0 / r[-1]
    lower = np.zeros(n)
    upper = np.zeros(n)
    diag = cap.copy()
    rhs = cap * col.T
    diag[0] += k_bot
    rhs[0] += k_bot * tg
    diag[-1] += k_top
    if n > 1:
        diag[:-1] += k_int
        diag[1:] += k_int
        upper[1:] = -k_int  # ab[0, j] = A[j-1, j]
        lower[:-1] = -k_int  # ab[2, j] = A[j+1, j]
    return np.vstack([upper, diag, lower]), rhs, k_top


def _conduct(g: dict, col: Column, ts: float, tg: float) -> None:
    ab, rhs, k_top = _heat_system(g, col, tg)
    rhs[-1] += k_top * ts
    col.T = solve_banded((1, 1), ab, rhs)


def _surface_joint(g: dict, col: Column, ta: float, vw: float, sw: float, lw: float, albedo: float, tg: float
                   ) -> tuple[float, float]:
    """ADR-620 (``col_surface_joint``): as ``_surface_temperature``, but the surface is balanced against the top
    element's temperature at the end of the hour, not the start. The implicit heat step is linear in the surface
    temperature, so the top element ends at a + b x surface; the balance is solved with that. Then the heat the
    surface gives is the heat the snow gains, and the answer does not depend on how thin the top element is."""
    ab, rhs, k_top = _heat_system(g, col, tg)
    unit = np.zeros(len(col))
    unit[-1] = k_top
    a = float(solve_banded((1, 1), ab, rhs)[-1])
    b = float(solve_banded((1, 1), ab, unit)[-1])
    h = g["col_turb_base"] + g["col_turb_wind"] * vw
    q_in = (1.0 - albedo) * sw + EPS_SNOW * (lw + g["col_lw_offset_wm2"])
    ts = min(ta, 0.0)
    for _ in range(4):
        tk = ts + 273.15
        f = q_in - EPS_SNOW * SIGMA * tk**4 + h * (ta - ts) + k_top * (a + (b - 1.0) * ts)
        df = -4.0 * EPS_SNOW * SIGMA * tk**3 - h + k_top * (b - 1.0)
        ts = ts - f / df
    if ts >= 0.0:
        surplus = q_in - EPS_SNOW * SIGMA * 273.15**4 + h * ta + k_top * a
        return 0.0, max(surplus, 0.0) * DT
    return max(ts, -60.0), 0.0


def _phase(col: Column) -> None:
    """Refreeze water in cold elements; melt in elements above 0 degC."""
    capk = np.maximum(col.ice * C_ICE, 1.0)
    cold = (col.T < 0.0) & (col.water > 0.0)
    if cold.any():
        e = -col.T[cold] * capk[cold]
        frz = np.minimum(col.water[cold], e / LF)
        col.water[cold] -= frz
        col.ice[cold] += frz
        col.frz[cold] += frz
        col.T[cold] += frz * LF / capk[cold]
    warm = col.T > 0.0
    if warm.any():
        m = np.minimum(col.ice[warm], col.T[warm] * capk[warm] / LF)
        col.ice[warm] -= m
        col.water[warm] += m
        col.T[warm] = 0.0
    col.T = np.minimum(col.T, 0.0)
    col.T[col.water > 1e-6] = 0.0


def _percolate(g: dict, col: Column, inflow: float) -> None:
    """Water from the top (melt, rain) down the column; each element holds a share of its ice mass, cold snow
    refreezes what reaches it."""
    hold = g["col_water_hold_frac"]
    w = inflow
    for i in range(len(col) - 1, -1, -1):
        w += col.water[i]
        col.water[i] = 0.0
        if w <= 0:
            continue
        if col.T[i] < 0.0:
            capk = max(col.ice[i] * C_ICE, 1.0)
            frz = min(w, -col.T[i] * capk / LF)
            w -= frz
            col.ice[i] += frz
            col.frz[i] += frz
            col.T[i] += frz * LF / capk
        keep = min(w, hold * col.ice[i])
        col.water[i] = keep
        w -= keep
        if col.water[i] > 1e-6:
            col.T[i] = 0.0


def _melt_top(col: Column, melt_kg: float) -> float:
    """Melt ``melt_kg`` of ice from the top elements; returns the water made."""
    made = 0.0
    i = len(col) - 1
    while melt_kg > 1e-9 and i >= 0:
        take = min(melt_kg, col.ice[i])
        frac = take / max(col.ice[i], 1e-9)
        col.dz[i] *= 1.0 - frac
        col.ice[i] -= take
        made += take
        melt_kg -= take
        i -= 1
    return made


def _settle(g: dict, col: Column) -> None:
    rho = col.rho
    mass = col.ice + col.water
    above = np.cumsum(mass[::-1])[::-1] - mass  # load of the elements above
    sigma = G * (above + 0.5 * mass)
    cold = -np.minimum(col.T, 0.0)
    theta = col.water / (1000.0 * np.maximum(col.dz, 1e-6))  # liquid water volume fraction
    r_ = np.clip(rho, 50.0, 700.0)
    # Crocus' grain factor f2 (up to 4 for grains over about 0.3 mm): this model has no grain size, so new snow (PP,
    # DF) takes 1 and older snow the maximum
    f2 = np.where(np.isin(col.cls, ["PP", "DF"]), 1.0, OLD_SNOW_F2)
    eta = (g["col_viscosity_mult"] * 7.62237e6 * f2 / (1.0 + 60.0 * theta) * (r_ / 250.0)
           * np.exp(0.1 * cold + 0.023 * r_))
    # ADR-179: faceted grains (FC, DH) resist settling, more so when cold; at the defaults (1, 0) nothing changes
    facet = np.isin(col.cls, ["FC", "DH"])
    if g.get("col_facet_visc_scope", "all") == "pit":  # ADR-180: only the start pit's facets (none in a weather-only run)
        facet = facet & ~col.new.astype(bool)
    if facet.any():
        fm = g.get("col_facet_visc_mult", 1.0) * np.exp(g.get("col_facet_visc_cold", 0.0) * cold)
        eta = eta * np.where(facet, fm, 1.0)
    # ADR-180: snow from the start pit (never new in this run) can settle more slowly; a weather-only run has none
    pit = ~col.new.astype(bool)
    pv, pd_ = g.get("col_pit_visc_mult", 1.0), g.get("col_pit_destructive_mult", 1.0)
    if pv != 1.0:
        eta = eta * np.where(pit, pv, 1.0)
    # ADR-461: older snow (not PP, DF) settles more easily under a deep pack: its viscosity is multiplied by
    # ``col_deep_visc_mult`` ramped in over the 0.5 m above ``col_deep_visc_from_m``; neutral at the default 1
    dv = g.get("col_deep_visc_mult", 1.0)
    if dv != 1.0:
        w = min(max((float(col.dz.sum()) - g.get("col_deep_visc_from_m", 1.3)) / 0.5, 0.0), 1.0)
        if w > 0.0:
            deep = ~np.isin(col.cls, ["PP", "DF"])
            if g.get("col_deep_visc_scope", "all") == "pit":
                deep = deep & pit
            eta = eta * np.where(deep, dv ** w, 1.0)
    cr = sigma / eta
    c3 = np.where(rho > 150.0, np.exp(-0.046 * (rho - 150.0)), 1.0)
    c4 = np.where(col.water > 1e-6, 2.0, 1.0)
    dm = 2.778e-6 * c3 * c4 * np.exp(-0.04 * cold) * g["col_destructive_mult"]
    dm = np.where(np.isin(col.cls, ["PP", "DF"]), dm, 0.0)
    if pd_ != 1.0:
        dm = dm * np.where(pit, pd_, 1.0)
    rate = (cr + dm) * DT
    new_dz = col.dz * np.exp(-np.clip(rate, 0.0, 0.5))
    # settlement stops at the maximum density (an element already denser, such as a crust, keeps its thickness)
    col.dz = np.maximum(new_dz, np.minimum(col.dz, mass / g["col_max_density_kg_m3"]))


def grow_grains(col: Column) -> None:
    """One hour of grain growth under a temperature gradient (ADR-1022), after Marbouty (1980): the rate rises with
    the day-averaged gradient from ``GS_GRAD_LO`` to ``GS_GRAD_HI``, with temperature from ``GS_T_LO`` to ``GS_T_HI``
    and falls with density from ``GS_RHO_LO`` to ``GS_RHO_HI``. A tally only: no rule of the model reads it."""
    fg = np.clip((np.abs(col.gbar) - GS_GRAD_LO) / (GS_GRAD_HI - GS_GRAD_LO), 0.0, 1.0)
    ft = np.clip((col.T - GS_T_LO) / (GS_T_HI - GS_T_LO), 0.0, 1.0)
    fr = np.clip((GS_RHO_HI - col.rho) / (GS_RHO_HI - GS_RHO_LO), 0.0, 1.0)
    col.gsz = col.gsz + fg * ft * fr / 24.0


def _metamorphism(g: dict, col: Column, ts: float, tg: float) -> None:
    z = np.cumsum(col.dz) - col.dz / 2  # mid heights above ground
    zz = np.concatenate([[0.0], z, [col.hs]])
    tt = np.concatenate([[tg], col.T, [ts]])
    g_now = (tt[:-2] - tt[2:]) / np.maximum(zz[2:] - zz[:-2], 1e-3)  # positive: warmer below
    col.gbar = col.gbar + (g_now - col.gbar) / GRAD_AVG_H  # the diurnal swing near the surface largely cancels
    grow_grains(col)
    grad = np.abs(col.gbar)
    tf = np.exp(g["col_temp_coeff"] * np.minimum(col.T, 0.0))
    g0, gdh = g["col_facet_gradient_k_m"], g["col_dh_gradient_k_m"]
    dry = col.water <= 1e-6
    col.age += 1.0
    strong = dry & (grad >= g0)
    col.fac = np.where(strong, col.fac + (grad - g0) / g0 * tf / g["col_facet_hours"], col.fac)
    col.rnd = np.where(strong, np.maximum(col.rnd - 1.0 / g["col_facet_hours"], 0.0),
                       np.where(dry, col.rnd + tf / g["col_round_hours"], col.rnd))
    col.dhp = np.where(dry & (grad >= gdh) & (col.fac >= 1.0), col.dhp + tf / g["col_dh_hours"], col.dhp)
    col.wet_h = np.where(dry, 0.0, col.wet_h + 1.0)
    grain_changes(g, col, dry, tf)


def grain_changes(g: dict, col: Column, dry: np.ndarray, tf: np.ndarray, release: np.ndarray | None = None) -> None:
    """Each element's grain form from its progress counters (crusts and melt forms from its water history). Facets
    marked in ``release`` (ADR-605) may round back this hour whatever holds them otherwise."""
    old_facets = g.get("col_old_facets", "off") == "on"  # ADR-128 (families without the switch: off)
    persist = g.get("col_facet_persist", "off") == "on"  # ADR-188 (families without the switch: off)
    df_frac = float(g.get("col_df_facet_frac", 1.0))  # ADR-216: 1 = new snow needs as much faceting as other snow
    df_old_h = 24.0 * float(g.get("col_df_max_days", 0.0))  # ADR-216: 0 = fragments may stay fragments for ever
    df_old_fac = float(g.get("col_df_old_fac", 0.5))
    dh_ok = dh_allowed(g, col)
    size_fac = float(g.get("col_dh_size_fac", 0.0))  # ADR-235: 0 = off
    mf_mult = float(g.get("col_mf_facet_mult", 1.0))  # ADR-236: 1 = melt forms facet like rounded grains
    mf_tmin = float(g.get("col_mf_resist_tmin_c", -99.0))  # ADR-236: the melt-form rule acts only in a pack this warm
    if mf_mult != 1.0 and mf_tmin > -99.0 and len(col):
        if float(np.average(col.T, weights=np.maximum(col.ice, 1e-9))) < mf_tmin:
            mf_mult = 1.0
    for i in range(len(col)):
        c = col.cls[i]
        if c == "SH":
            continue
        if not dry[i]:
            if col.wet_h[i] >= WET_MF_H and c not in ("MF",):
                _set(col, i, "MF")
            continue
        # dry again: a refrozen wet element (or one soaked by enough refreezing water) is a crust
        if col.frz[i] >= g["col_crust_water_frac"] * col.ice[i] and col.T[i] < -0.1:
            if c != "MFcr":
                _set(col, i, "MFcr")
            col.frz[i] = 0.0
            continue
        if col.T[i] < -0.1:
            col.frz[i] = 0.0
        if c == "MFcr":
            continue
        free = release is not None and release[i]
        if c == "FC" and old_facets and not col.new[i] and not free:
            col.rnd[i] = min(col.rnd[i], 0.99)  # ADR-128: the last pit's facets do not round back in dry snow
        if c == "FC" and persist and not free:
            col.rnd[i] = min(col.rnd[i], 0.99)  # ADR-188: facets the model made do not round back in dry snow either
        if c in ("PP", "DF", "RG", "MF") and col.fac[i] >= (
                df_frac if c in ("PP", "DF") else mf_mult if c == "MF" else 1.0):
            _set(col, i, "FC")
            col.rnd[i] = 0.0
        elif c == "FC" and dh_ok[i] and (col.dhp[i] >= 1.0 or (size_fac > 0.0 and col.fac[i] >= size_fac)):
            # ADR-235: also once the faceting progress, a stand-in for grain size, reaches col_dh_size_fac
            _set(col, i, "DH")
        elif c == "FC" and col.rnd[i] >= 1.0:
            _set(col, i, "RG")
            col.fac[i] = 0.0
        elif c == "PP" and col.age[i] * tf[i] >= g["col_pp_hours"]:
            _set(col, i, "DF")
        elif c == "DF" and col.rnd[i] >= g["col_df_hours"] / g["col_round_hours"]:
            _set(col, i, "RG")
        elif c == "DF" and df_old_h > 0.0 and col.age[i] >= df_old_h:
            # ADR-216: fragments this old are no longer drawn as fragments: facets if they faceted part way, else rounds
            if col.fac[i] >= df_old_fac:
                _set(col, i, "FC")
                col.rnd[i] = 0.0
            else:
                _set(col, i, "RG")
                col.rnd[i] = max(col.rnd[i], g["col_df_hours"] / g["col_round_hours"])


def dh_allowed(g: dict, col: Column) -> np.ndarray:
    """Elements that may become depth hoar: all, or with ``col_dh_base`` on (ADR-154) those whose bottom lies within
    ``col_dh_base_m`` of the ground and in the lowest ``col_dh_base_frac`` of the snow depth."""
    if g.get("col_dh_base", "off") != "on":
        return np.ones(len(col), dtype=bool)
    bottom = np.cumsum(col.dz) - col.dz  # height of each element's bottom above the ground
    top = min(g.get("col_dh_base_m", DH_BASE_M), g.get("col_dh_base_frac", DH_BASE_FRAC) * float(np.sum(col.dz)))
    return bottom <= top + 1e-9


def _set(col: Column, i: int, c: str) -> None:
    col.cls[i] = c
    col.code[i] = _BASE[c]
    col.code2[i] = None
    col.hard0[i] = math.nan  # the observer's hardness no longer describes this snow


def _tidy(col: Column, hand_over: bool = False) -> None:
    """Drop elements too thin to keep and hold the count to ``MAX_ELEMENTS``. ``hand_over`` (ADR-620,
    ``col_tidy_keep``): a vanishing element (not surface hoar) first gives its ice, water and thickness to the element
    below it, or above it at the ground, so that no water is lost."""
    while hand_over and len(col) > 1:
        gone = [i for i in range(len(col)) if not (col.dz[i] > MIN_DZ and col.ice[i] > 1e-4) and col.cls[i] != "SH"]
        if not gone:
            break
        i = gone[-1]
        j = i - 1 if i else 1
        for k in ("dz", "ice", "water"):
            getattr(col, k)[j] += getattr(col, k)[i]
        mask = np.ones(len(col), dtype=bool)
        mask[i] = False
        col.keep(mask)
    if len(col):
        col.keep((col.dz > MIN_DZ) & (col.ice > 1e-4))
    while len(col) > MAX_ELEMENTS:
        # merge the adjacent pair of one class with the least combined thickness, below the top 10 elements
        best, k = None, None
        for i in range(len(col) - 11):
            if col.cls[i] != col.cls[i + 1] or col.cls[i] == "SH":
                continue
            s = col.dz[i] + col.dz[i + 1]
            if best is None or s < best:
                best, k = s, i
        if k is None:
            k = int(np.argmin(col.dz[:-1] + col.dz[1:]))
        col.merge(k)


@dataclass
class Hour:
    """One hour as the extensions see it (ADR-120)."""

    ta: float  # air temperature, degC
    vw: float  # wind speed, m s-1
    rh: float
    sw: float  # incoming shortwave, W m-2
    lw: float  # incoming longwave, W m-2
    p: float = 0.0  # precipitation, mm
    rain: float = 0.0
    dz_new: float = 0.0  # new snow added this hour, m
    ts: float = 0.0  # snow surface temperature, degC
    q_melt: float = 0.0
    since_snow: float = 0.0  # hours since snow last fell
    t: float = 0.0  # hours after the as-of time (end of hour), as on the forcing's clock
    station: bool = False  # the air temperature is a plot station's (ADR-605)

    @property
    def clear(self) -> bool:
        """Clear sky: the sky's effective emissivity (incoming longwave / sigma T_air^4) at most 0.8."""
        return self.lw <= 0.8 * SIGMA * (self.ta + 273.15) ** 4


class ColumnExt:
    """Hooks by which another model family changes or replaces steps of the column model (ADR-120). The base does
    nothing: ``simulate`` without an extension is the column model of ADR-118, unchanged."""

    n_hist = 0  # history features kept per element
    doy: float | None = None  # day of the year at the forcing clock's hour 0 (ADR-297), set by the caller

    def start(self, g: dict, col: Column, pit) -> None:
        """After the start pit's elements are in place."""

    def prepare(self, g: dict, wx: Forcing) -> None:
        """Before the first hour, with the whole visible forcing (ADR-152)."""

    def precip(self, g: dict, i: int, wx: Forcing, p: float) -> float:
        """Hour ``i``'s precipitation (mm) before the plot's wind and snowfall hooks; ``p`` as the gauge or
        reanalysis gives it, times the plot's factors (ADR-152)."""
        return p

    def snow_share(self, g: dict, ta: float, rh: float) -> float:
        """Solid share of the hour's precipitation (ADR-152): the column's linear ramp in air temperature."""
        return float(snow_fraction(ta, g["col_rain_snow_mid_c"], g["col_rain_snow_width_k"]))

    def weather(self, g: dict, vw: float, p: float, wd: float) -> tuple[float, float]:
        """The hour's wind speed (m s-1) and precipitation (mm) as the plot gets them; ``wd``: the direction the
        wind blows from (degrees)."""
        return vw, p

    def ground_temp(self, g: dict, col: Column, tg: float, hr: Hour) -> float:
        return tg

    def before_snowfall(self, g: dict, col: Column, hr: Hour) -> None:
        """New snow is about to bury the surface (``hr.ts`` is the last hour's surface temperature)."""

    def metamorphism(self, g: dict, col: Column, ts: float, tg: float, hr: Hour) -> bool:
        """True: the extension did the grain step itself (the column's own is skipped)."""
        return False

    def after_step(self, g: dict, col: Column, hr: Hour) -> None:
        """After settlement and metamorphism, before surface hoar."""

    def hoar_growth(self, g: dict, hr: Hour, dew_c: float, rate: float) -> float:
        """Surface hoar deposited this hour (m); 0: none."""
        return rate if hr.ts < dew_c and hr.vw <= g["col_sh_max_wind_ms"] else 0.0


_NO_EXT = ColumnExt()


def simulate(case: VisibleBenchmarkCase, g: dict, ext: ColumnExt | None = None) -> tuple[Column, dict]:
    """Run the column to the valid time; returns the column and notes."""
    pit = latest_season_pit(case)
    wx = column_forcing(case, pit.t_rel_h if pit is not None else -math.inf)
    plot = str(getattr(case.site_code, "value", case.site_code))
    from snowagent.lab.agents import fastcol

    if ext is not None:
        ext.doy = float(case.as_of_day_of_year)  # ADR-297: the calendar genes count from the as-of day
    if fastcol.handles(ext or _NO_EXT):  # ADR-545: the compiled copy of the loop, same numbers to the last bit
        done = fastcol.run(begin_run(wx, pit, g, ext, plot), g, ext or _NO_EXT, case.horizon_hours)
        if done is not None:
            return done
    *_, (col, notes, _i) = run_hours(wx, pit, g, ext, plot, case.horizon_hours)  # the last: the final state
    return col, notes


@dataclass
class RunStart:
    """A run before its first hour (``begin_run``)."""

    col: Column
    notes: dict
    wx: Forcing  # without the sensor when the genome turns it off
    i0: int  # the first hour to step
    plot_mult: float
    hs_scale: float
    hs_off: float


def begin_run(wx: Forcing, pit, g: dict, ext: ColumnExt | None, plot: str) -> RunStart:
    """The column from ``pit`` (or snow-free), the extension told, and the plot's snowfall and sensor factors."""
    ext = ext or _NO_EXT
    notes: dict = {"start": "pit" if pit is not None else "snow-free season start", "hours": 0,
                   "snowfall": "precipitation", "sensor_snow_m": 0.0, "precip_snow_mm": 0.0, "rain_mm": 0.0,
                   "melt_mm": 0.0}
    t = wx.t
    i0 = 0 if pit is None else int(np.searchsorted(t, pit.t_rel_h - 1e-6))
    tg = g["col_ground_temp_c"]
    col = Column.empty(ext.n_hist)
    if pit is not None:
        t_air = float(np.mean(wx.ta[max(0, i0 - 24): i0 + 1])) if i0 < len(t) else -5.0
        _start_from_pit(col, pit, t_air, tg, g)
    ext.start(g, col, pit)
    ext.prepare(g, wx)
    plot_mult = plot_snow_mult(g, plot)
    hs_scale = plot_sensor_scale(g, plot)
    if pit is not None and str(g.get("sensor_scale_scope", "all")) == "nopit":
        hs_scale = 1.0  # ADR-184: a start pit already sets the plot's depth; the sensor's rises count as they are
    if wx.hs is not None and not plot_sensor_used(g, plot):
        wx = replace(wx, hs=None)
    hs_off = 0.0
    if wx.hs is not None and pit is not None and i0 < len(t) and np.isfinite(wx.hs[i0]):
        hs_off = (wx.hs[i0] * hs_scale - col.hs) * g["col_sensor_offset_weight"]
    if wx.hs is not None:
        notes["snowfall"] = "snow depth sensor, then precipitation"
    return RunStart(col, notes, wx, i0, plot_mult, hs_scale, hs_off)


def run_hours(wx: Forcing, pit, g: dict, ext: ColumnExt | None, plot: str, horizon_h: float):
    """The column stepped hour by hour over ``wx`` from ``pit`` (its layers at ``pit.t_rel_h``; snow-free from the
    first hour when None) to ``horizon_h`` (hours on ``wx.t``'s clock). Yields ``(column, notes, i)`` after every
    hour ``i`` it steps, then once more with ``i = -1`` when the notes are final (the same objects throughout,
    updated in place): the lab's ``simulate`` keeps the last; the site's main model (ADR-137) also reads the column
    at its output hours."""
    ext = ext or _NO_EXT
    st = begin_run(wx, pit, g, ext, plot)
    col, notes, wx, i0 = st.col, st.notes, st.wx, st.i0
    plot_mult, hs_scale, hs_off = st.plot_mult, st.hs_scale, st.hs_off
    t = wx.t
    tg = g["col_ground_temp_c"]
    ts = 0.0
    since_snow = 240.0
    alb_h = 240.0  # hours since the surface albedo was last refreshed by snowfall
    fresh_mm = 0.0  # snowfall (mm water) since then; refresh needs col_albedo_refresh_mm (0 = any snowfall)
    refresh_mm = float(g.get("col_albedo_refresh_mm", 0.0))
    joint = g.get("col_surface_joint", "off") == "on"  # ADR-620 switches
    hand_over = g.get("col_tidy_keep", "off") == "on"
    st_alb, st_turb = float(g.get("proc_st_albedo_old", 0.0)), float(g.get("proc_st_turb_b", 0.0))  # ADR-605
    for i in range(i0, len(t)):
        if t[i] > horizon_h + 1e-6:
            break
        notes["hours"] += 1
        ta, vw, rh = float(wx.ta[i]), float(wx.vw[i]), float(wx.rh[i])
        p = float(wx.psum[i]) * (plot_mult if wx.measured[i] else 1.0)
        if ext is not _NO_EXT:
            p = ext.precip(g, i, wx, p)
            vw, p = ext.weather(g, vw, p, float(wx.dw[i]) if wx.dw is not None else 0.0)
        sf = ext.snow_share(g, ta, rh)
        rain = p * (1.0 - sf)
        rho_new = float(new_snow_density(ta, vw, g))
        sensor = wx.hs[i] * hs_scale if wx.hs is not None else math.nan
        dz_new = 0.0
        if np.isfinite(sensor):
            gap = (sensor - hs_off) - col.hs
            if gap > g["col_sensor_add_m"] and sf > 0.0:
                dz_new = gap
                notes["sensor_snow_m"] += gap
        else:
            dz_new = p * sf / rho_new
            notes["precip_snow_mm"] += p * sf
        station = wx.station is not None and bool(wx.station[i])
        hr = Hour(ta=ta, vw=vw, rh=rh, sw=float(wx.sw[i]), lw=float(wx.lw[i]), p=p, rain=rain, dz_new=dz_new, ts=ts,
                  since_snow=since_snow, station=station, t=float(t[i]))
        # 1 snowfall
        if dz_new > 0.0:
            if len(col):
                ext.before_snowfall(g, col, hr)
            t_new = min(ta, 0.0)
            if len(col) > 1 and col.cls[-1] == "SH" and col.dz[-1] < SH_MIN_BURIED_M:
                col.merge(len(col) - 2)  # too little hoar to survive burial as a layer
                if col.cls[-1] == "SH":
                    _set(col, len(col) - 1, "DF")
            if (len(col) and col.cls[-1] == "PP" and col.new[-1] and since_snow <= g["storm_gap_h"]
                    and col.dz[-1] + dz_new <= MAX_DZ_TOP):
                col.dz[-1] += dz_new
                col.ice[-1] += dz_new * rho_new
            else:
                left = dz_new
                while left > 1e-6:
                    d = min(left, MAX_DZ_TOP)
                    col.append(d, d * rho_new, t_new, "PP", "PP", new=True)
                    left -= d
            fresh_mm = (fresh_mm if since_snow <= g["storm_gap_h"] else 0.0) + p * sf
            since_snow = 0.0
            if fresh_mm >= refresh_mm:
                alb_h, fresh_mm = 0.0, 0.0
            else:
                alb_h += 1.0
        else:
            since_snow += 1.0
            alb_h += 1.0
        if not len(col):
            yield col, notes, i
            continue
        # 2 surface energy balance and melt
        alb_old = g["col_albedo_old"]
        if station and st_alb > 0.0:
            alb_old = min(max(st_alb, alb_old), g["col_albedo_fresh"])  # ADR-605
        albedo = alb_old + (g["col_albedo_fresh"] - alb_old) * math.exp(-alb_h / 24.0 / g["col_albedo_decay_days"])
        if joint:  # the ADR-605 damping (proc_st_turb_b) is not part of the joint solution
            tg_h = ext.ground_temp(g, col, tg, hr)
            ts, q_melt = _surface_joint(g, col, ta, vw, float(wx.sw[i]), float(wx.lw[i]), albedo, tg_h)
        else:
            ts, q_melt = _surface_temperature(g, col, ta, vw, float(wx.sw[i]), float(wx.lw[i]), albedo,
                                              st_turb if station else 0.0)
        hr.ts, hr.q_melt, hr.since_snow = ts, q_melt, since_snow
        melt = _melt_top(col, q_melt / LF) if q_melt > 0 else 0.0
        notes["melt_mm"] += melt
        notes["rain_mm"] += rain
        _tidy(col, hand_over)
        if not len(col):
            yield col, notes, i
            continue
        # 3 conduction and phase change
        if not joint:
            tg_h = ext.ground_temp(g, col, tg, hr)
        _conduct(g, col, ts, tg_h)
        _phase(col)
        # 4 water
        if melt + rain > 0 or (col.water > 0).any():
            _percolate(g, col, melt + rain)
        # 5 settlement, 6 metamorphism
        _settle(g, col)
        if not ext.metamorphism(g, col, ts, tg_h, hr):
            _metamorphism(g, col, ts, tg_h)
        ext.after_step(g, col, hr)
        # 7 surface hoar
        if len(col):
            top_sh = col.cls[-1] == "SH"
            if top_sh and (vw > g["col_sh_destroy_wind_ms"] or rain > 0.05 or q_melt > 0):
                if len(col) > 1:
                    col.merge(len(col) - 2)
                    col.cls[-1] = col.cls[-1] if col.cls[-1] != "SH" else "DF"
                else:
                    col.keep(np.zeros(1, dtype=bool))
            elif p <= 0.01 and q_melt == 0.0:
                td = dew_point_ice_c(ta, rh)
                d = g["col_sh_growth_m_h"]
                grow = ext.hoar_growth(g, hr, td, d)
                if grow > 0.0:  # deposition
                    if top_sh:
                        col.dz[-1] += grow
                        col.ice[-1] += grow * 100.0
                    else:
                        col.append(grow, grow * 100.0, ts, "SH", "SH", new=True)
                elif top_sh and ts > td:  # sublimation in the day
                    col.dz[-1] -= d
                    col.ice[-1] = max(col.ice[-1] - d * 100.0, 0.0)
        _tidy(col, hand_over)
        yield col, notes, i
    rounded = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in notes.items()}
    notes.clear()
    notes.update(rounded)
    yield col, notes, -1


def column_layers(col: Column, g: dict, case: VisibleBenchmarkCase, naming=None) -> list[Lyr]:
    """Elements -> layers (surface first), merged by grain form and hardness as SNOWPACK's are. ``naming``: ADR-900."""
    doy = (case.as_of_day_of_year + case.horizon_hours / 24.0 - 1.0) % 365.25 + 1.0  # the valid day of the year
    return layers_from_column(col, g, latest_season_pit(case), doy, str(getattr(case.site_code, "value", case.site_code)),
                              naming)


def layers_from_column(col: Column, g: dict, pit, doy: float | None = None, plot: str = "", naming=None) -> list[Lyr]:
    """``column_layers`` with the start pit given (None: no pit); the site's main model reads layers this way.
    ``doy``: the valid day of the year, for output rules that act only late in the winter (ADR-441); None: unknown,
    those rules then go by snow depth alone. ``plot``: the plot code, for a rule kept to one area (ADR-680).
    ``naming``: a ``layer_cuts.Naming`` when names and cuts are chosen together (ADR-900)."""
    from snowagent.lab.agents.snowpack import EngineLayer, merge_engine_layers

    hs = col.hs
    rho = col.rho
    old_facets = g.get("col_old_facets", "off") == "on"
    els: list[EngineLayer] = []
    z = hs
    # thin surface hoar is reported 1 cm thick (taken from the element below), as observers draw it
    dzs = col.dz.copy()
    for i in range(len(col)):
        if col.cls[i] == "SH" and dzs[i] < 0.01 and i > 0:
            need = 0.01 - dzs[i]
            take = min(need, dzs[i - 1] * 0.5)
            dzs[i] += take
            dzs[i - 1] -= take
    for i in range(len(col) - 1, -1, -1):
        top, bot = hs - z, hs - z + dzs[i]
        z -= dzs[i]
        c = col.cls[i]
        if np.isfinite(col.hard0[i]):
            base = col.rho0[i] if np.isfinite(col.rho0[i]) else rho[i]
            hard = col.hard0[i] + (hardness_from_density(rho[i]) - hardness_from_density(base))
            if old_facets and c in ("FC", "DH"):
                hard = col.hard0[i]  # ADR-128: faceted snow does not gain hardness as it settles
        else:
            hard = hardness_from_density(rho[i]) + (g["col_hard_facet_offset"] if c in ("FC", "DH") else 0.0)
            if c == "SH":
                hard = 1.0
        if c == "MFcr":
            hard = max(hard, CRUST_MIN_HARD)
        hard = float(np.clip(hard, 1.0, 6.0))
        els.append(EngineLayer(top_depth_m=max(top, 0.0), bottom_depth_m=max(bot, 0.0), grain=col.code[i],
                               hardness_index=hard, density_kg_m3=float(rho[i])))
    nopit = pit is None or not pit_snow_depth(pit)
    if g.get("col_layer_cuts", "off") == "on":  # ADR-790: one best set of cuts in place of every joining rule
        from snowagent.lab.agents.layer_cuts import draw

        merged = draw(els, hs, nopit, plot, naming, float(g.get("col_crust_price_m", 0.0)))
    else:
        if g.get("col_facet_merge_tol", -1.0) >= 0.0 or g.get("col_facet_max_m", 0.0) > 0.0:  # ADR-214
            merged = merge_facet_split(els, g["hardness_merge_tol"], g.get("col_facet_merge_tol", -1.0),
                                       g.get("col_facet_max_m", 0.0))
        else:
            merged = merge_engine_layers(els, g["hardness_merge_tol"])
        if g.get("col_melt_merge_m", 0.0) > 0.0:  # ADR-190
            merged = merge_thin_melt(merged, g["col_melt_merge_m"])
        if g.get("col_base_merge_frac", 0.0) > 0.0 and nopit:  # ADR-199
            merged = merge_basal_facets(merged, hs, g["col_base_merge_frac"])
        if g.get("col_thin_merge_m", 0.0) > 0.0 and (nopit or g.get("col_thin_merge_scope", "nopit") == "all"):  # ADR-199
            merged = merge_thin_layers(merged, g["col_thin_merge_m"], g.get("col_thin_merge_keep", "none") == "crust",
                                       hs * (1.0 - g.get("col_thin_merge_frac", 1.0)))
        if late_merge_on(g, hs, doy, plot) and (nopit or g.get("col_late_merge_scope", "nopit") == "all"):  # ADR-441
            if g.get("col_late_merge_thin_m", 0.0) > 0.0:
                merged = merge_thin_layers(merged, g["col_late_merge_thin_m"])
            if g.get("col_late_merge_cap", 0.0) >= 1.0:
                merged = merge_to_cap(merged, int(round(g["col_late_merge_cap"])))
    prob = g["presence_confidence"]
    low = weak_conf_low(merged, g) if nopit else set()
    floor = None
    if pit is not None and pit_snow_depth(pit):
        from snowagent.lab.agents.snowpack import NEW_SNOW_FRAC

        floor = NEW_SNOW_FRAC * pit_snow_depth(pit)
    out = []
    for ly in merged:
        lyr = Lyr(top=ly.top_depth_m, bottom=ly.bottom_depth_m, grain=ly.grain or "UNKNOWN",
                  hardness_index=ly.hardness_index, density=ly.density_kg_m3, prob=prob, source="column")
        if naming is not None and len(out) in naming.not_weak:
            lyr.extra = {"second_opinion": True, "not_weak": True}
        if floor is not None and lyr.critical in NEW_WEAK and hs - (lyr.top + lyr.bottom) / 2 > floor:
            lyr.prob, lyr.extra = prob * g["col_new_weak_factor"], lyr.extra | {"in_new_snow": True}
        if len(out) in low:
            lyr.prob, lyr.extra = g.get("col_weak_conf_p", 0.45), lyr.extra | {"low_weak_confidence": True}
        out.append(lyr)
    if float(g.get("col_young_facet_prob", 1.0)) < 1.0:  # ADR-216: mark facets still young (made from new snow)
        mark_young_facets(col, out)
    if g.get("col_mixed_draw", "off") == "on":  # ADR-504: a second grain type where the layer is part-way
        mark_mixed(col, out)
    return out


def weak_conf_low(layers: list, g: dict) -> set[int]:
    """ADR-204 (runs without a start pit): with ``col_weak_conf_below`` on, the indices of reported facet and depth
    hoar layers (surface first) lying on rounded, decomposed or new snow. Their presence as a weak layer is given
    ``col_weak_conf_p``: faceting confined to one layer, not a faceted lower pack, was mostly a false alarm."""
    if g.get("col_weak_conf_below", "off") != "on":
        return set()
    cls = [(ly.grain or "")[:2] for ly in layers]
    return {k for k in range(len(cls) - 1) if cls[k] in ("FC", "DH") and cls[k + 1] in ("RG", "DF", "PP")}


# ADR-504: progress at which a layer is drawn with a second grain type (picked leave-one-winter-out on open winters)
MIX_RG_FAC = 0.5  # rounds or fragments at least this far toward facets: second type facets
MIX_FC_FAC = 2.0  # facets with less faceting progress than this (only just turned): second type rounds
MIX_FC_DHP = 0.5  # facets at least this far toward depth hoar: second type depth hoar
MIX_FC_RND = 0.6  # facets that have rounded at least this far: second type rounds
MIX_PIT_PAIRS = {("PP", "DF"), ("DF", "RG"), ("DF", "FC"), ("RG", "DF"), ("RG", "FC"), ("FC", "RG"), ("FC", "DH"),
                 ("DH", "FC")}  # (first, second) an observer's mixed layer may keep
MIX_DH_DHP = 1.5  # depth hoar with less progress than this (only just turned): second type facets


def element_second(col: Column) -> list[str | None]:
    """ADR-504: the second grain type of each element, None where it is plainly one type. Snow that fell in the run
    takes it from its progress counters. Snow already in the start pit keeps what the observer wrote until the model
    changes its first type: the counters know nothing of its past. Never changes the element's own (first) type."""
    out: list[str | None] = []
    for i in range(len(col)):
        c, fac, dhp, rnd = col.cls[i], col.fac[i], col.dhp[i], col.rnd[i]
        sec = None
        if not col.new[i]:
            sec = (col.code2[i] or "")[:2]
            out.append(sec if (c, sec) in MIX_PIT_PAIRS else None)
            continue
        if c in ("RG", "DF") and fac >= MIX_RG_FAC:
            sec = "FC"
        elif c == "FC" and dhp >= MIX_FC_DHP:
            sec = "DH"
        elif c == "FC" and (fac < MIX_FC_FAC or rnd >= MIX_FC_RND):
            sec = "RG"
        elif c == "DH" and dhp < MIX_DH_DHP:
            sec = "FC"
        out.append(sec)
    return out


def mark_mixed(col: Column, layers: list[Lyr]) -> None:
    """ADR-504: a reported layer at least half of whose thickness is elements of its own grain class carrying the
    same second type gets ``extra["second"]``; the prediction lists it after the first type. Layer boundaries, first
    types, hardness and presence are untouched, so neither score (both read the first type only) can change."""
    sec = element_second(col)
    top = col.hs - np.cumsum(col.dz)  # depth below the surface of each element's top
    for ly in layers:
        if ly.thickness <= 0:
            continue
        share: dict[str, float] = {}
        for i, s in enumerate(sec):
            if s is None or col.cls[i][:2] != (ly.grain or "")[:2]:
                continue
            t = max(0.0, min(ly.bottom, top[i] + col.dz[i]) - max(ly.top, top[i]))
            share[s] = share.get(s, 0.0) + t
        if share:
            best = max(share, key=lambda k: share[k])
            if share[best] >= 0.5 * ly.thickness:
                ly.extra = {**ly.extra, "second": best}


def mark_young_facets(col: Column, layers: list[Lyr]) -> None:
    """ADR-216: a reported facet layer at least half of whose thickness is young facets (snow that fell in the run and
    turned to facets before its faceting progress reached 1, under ``col_df_facet_frac``) is marked
    ``extra["young_facet"]``; the agent lowers its presence after the hardness fix."""
    young = np.array([c == "FC" for c in col.cls], dtype=bool) & (col.fac < 1.0) & col.new.astype(bool)
    if not young.any():
        return
    top = col.hs - np.cumsum(col.dz)  # depth below the surface of each element's top
    els = list(zip(top, top + col.dz, young, strict=True))
    for ly in layers:
        if ly.critical != CriticalClass.facets or ly.thickness <= 0:
            continue
        yt = sum(max(0.0, min(ly.bottom, d1) - max(ly.top, d0)) for d0, d1, y in els if y)
        if yt >= 0.5 * ly.thickness:
            ly.extra = {**ly.extra, "young_facet": True}


def _is_melt(grain: str | None) -> bool:
    return bool(grain) and (grain.startswith("MF") or grain.startswith("IF"))


def merge_thin_melt(layers: list, max_m: float) -> list:
    """ADR-190: a melt layer (MF, MFcr, IF) thinner than ``max_m`` that touches another melt layer joins it (the
    thicker one's grain; thickness-weighted hardness and density), thinnest first, until none is left, so a stack of
    thin melt and crust layers is reported as one melt zone, as observers draw it."""
    from snowagent.lab.agents.snowpack import _wavg

    out = list(layers)
    while True:
        best = None
        for k, ly in enumerate(out):
            t = ly.bottom_depth_m - ly.top_depth_m
            if not _is_melt(ly.grain) or t >= max_m:
                continue
            nbs = [j for j in (k - 1, k + 1) if 0 <= j < len(out) and _is_melt(out[j].grain)]
            if nbs and (best is None or t < best[0]):
                best = (t, k, min(nbs, key=lambda j: out[j].bottom_depth_m - out[j].top_depth_m))
        if best is None:
            return out
        _, k, j = best
        a, b = sorted((k, j))
        la, lb = out[a], out[b]
        ta, tb = la.bottom_depth_m - la.top_depth_m, lb.bottom_depth_m - lb.top_depth_m
        out[a:b + 1] = [la.model_copy(update={"bottom_depth_m": lb.bottom_depth_m,
                                              "grain": la.grain if ta >= tb else lb.grain,
                                              "hardness_index": _wavg(la.hardness_index, lb.hardness_index, ta, tb),
                                              "density_kg_m3": _wavg(la.density_kg_m3, lb.density_kg_m3, ta, tb)})]


def _join(la, lb, grain: str | None):
    """Two touching layers (``la`` above ``lb``) as one: thickness-weighted hardness and density."""
    from snowagent.lab.agents.snowpack import _wavg

    ta, tb = la.bottom_depth_m - la.top_depth_m, lb.bottom_depth_m - lb.top_depth_m
    return la.model_copy(update={"bottom_depth_m": lb.bottom_depth_m, "grain": grain,
                                 "hardness_index": _wavg(la.hardness_index, lb.hardness_index, ta, tb),
                                 "density_kg_m3": _wavg(la.density_kg_m3, lb.density_kg_m3, ta, tb)})


def _is_crust(grain: str | None) -> bool:
    return bool(grain) and (grain.startswith("MFcr") or grain.startswith("IF"))


def merge_thin_layers(layers: list, max_m: float, keep_crust: bool = False, below_m: float = 0.0) -> list:
    """ADR-199: a reported layer thinner than ``max_m`` joins a touching neighbour, thinnest first, until none is
    left: the neighbour of the same grain class (first two letters) if there is one, else the one nearest in
    hardness. The joined layer takes the neighbour's grain and hardness (the thin layer is drawn into it, as an
    observer would not draw a centimetre-thick layer of its own); density is thickness-weighted. ``keep_crust``:
    melt-freeze crusts and ice layers stay. ``below_m``: only layers whose middle lies deeper than this are drawn in."""
    out = list(layers)
    while len(out) > 1:
        th = [ly.bottom_depth_m - ly.top_depth_m for ly in out]
        cand = [k for k, ly in enumerate(out) if th[k] < max_m and not (keep_crust and _is_crust(ly.grain))
                and (ly.top_depth_m + ly.bottom_depth_m) / 2 >= below_m]
        if not cand:
            return out
        k = min(cand, key=lambda k: th[k])

        def far(j: int, k: int = k) -> float:
            a, b = out[j], out[k]
            same = (a.grain or "")[:2] == (b.grain or "")[:2]
            dh = abs((a.hardness_index or 0.0) - (b.hardness_index or 0.0))
            return dh - (10.0 if same else 0.0)

        j = min((j for j in (k - 1, k + 1) if 0 <= j < len(out)), key=far)
        a, b = sorted((k, j))
        nb = out[j]
        joined = _join(out[a], out[b], nb.grain)
        out[a:b + 1] = [joined.model_copy(update={"hardness_index": nb.hardness_index})
                        if nb.hardness_index is not None else joined]
    return out


LATE_MERGE_END_DOY = 244.0  # ADR-441: the late-winter window closes on 1 September


def late_merge_on(g: dict, hs: float, doy: float | None, plot: str = "") -> bool:
    """ADR-441: do the late-winter / deep-snow drawing rules act on this profile? ``col_late_merge_doy`` opens a
    window from that day of the year to 31 August (0: no date test); ``col_late_merge_hs_m`` asks for at least that
    much snow on the ground (0: no depth test); ``col_late_merge_join`` says whether either test or both must hold.
    With both tests off the rules are off. An unknown day (``doy`` None) fails the date test.
    ``col_late_merge_where`` banff leaves Parker Ridge out, where observers draw as many layers in deep snow as the
    model does (ADR-680)."""
    if plot == "PARK" and g.get("col_late_merge_where", "all") == "banff":
        return False
    d0, h0 = g.get("col_late_merge_doy", 0.0), g.get("col_late_merge_hs_m", 0.0)
    if d0 <= 0.0 and h0 <= 0.0:
        return False
    late = d0 > 0.0 and doy is not None and d0 <= doy < LATE_MERGE_END_DOY
    deep = h0 > 0.0 and hs >= h0
    if d0 > 0.0 and h0 > 0.0 and g.get("col_late_merge_join", "either") == "both":
        return late and deep
    return late or deep


def merge_to_cap(layers: list, cap: int, pen: float = 1.5) -> list:
    """While the reported profile has more than ``cap`` layers, the most alike touching pair is drawn as one layer
    (the thicker one's grain; thickness-weighted hardness and density), as an observer draws about ten layers in a
    pit however deep the snow (first tried over the whole winter in ADR-258; here under the ADR-441 gate). How alike
    a pair is: their hand hardness step, plus ``pen`` if their grain class (first two letters) differs, plus the
    thinner layer's thickness in tenths of a metre, so thin slivers go first. Surface hoar is never joined."""
    out = list(layers)
    while len(out) > max(cap, 1):
        best = None
        for k in range(len(out) - 1):
            a, b = out[k], out[k + 1]
            ga, gb = (a.grain or "")[:2], (b.grain or "")[:2]
            if "SH" in (ga, gb):
                continue
            cost = (abs((a.hardness_index or 0.0) - (b.hardness_index or 0.0)) + (pen if ga != gb else 0.0)
                    + min(a.bottom_depth_m - a.top_depth_m, b.bottom_depth_m - b.top_depth_m) / 0.1)
            if best is None or cost < best[0]:
                best = (cost, k)
        if best is None:
            return out
        k = best[1]
        a, b = out[k], out[k + 1]
        ta, tb = a.bottom_depth_m - a.top_depth_m, b.bottom_depth_m - b.top_depth_m
        out[k:k + 2] = [_join(a, b, a.grain if ta >= tb else b.grain)]
    return out


def merge_basal_facets(layers: list, hs: float, frac: float) -> list:
    """ADR-199: in the lowest ``frac`` of the snow depth, touching facet (FC) and depth hoar (DH) layers are reported
    as one faceted layer with the thicker one's grain, as observers draw the faceted base of a shallow pack."""
    out: list = []
    lo = hs * (1.0 - frac)
    for ly in layers:
        m = out[-1] if out else None
        if (m is not None and m.top_depth_m >= lo and ly.top_depth_m >= lo and (m.grain or "")[:2] in ("FC", "DH")
                and (ly.grain or "")[:2] in ("FC", "DH")):
            tm, tl = m.bottom_depth_m - m.top_depth_m, ly.bottom_depth_m - ly.top_depth_m
            out[-1] = _join(m, ly, m.grain if tm >= tl else ly.grain)
        else:
            out.append(ly)
    return out


class ColumnAgent:
    def __init__(self, genome: AgentGenome) -> None:
        if genome.family != AgentFamily.column:
            raise ValueError(f"ColumnAgent needs a column genome, got {genome.family}")
        self.genome = genome
        self.agent_id = genome.agent_id

    def predict(self, case: VisibleBenchmarkCase, seed: int) -> SnowpackPrediction:
        g = self.genome.genes
        meta = {"agent_version": AGENT_VERSION}
        if case.site is None or not case.weather_observed:
            return insufficient(case, self.genome, "no visible weather", meta)
        try:
            col, notes = simulate(case, g)
        except ValueError as exc:
            return insufficient(case, self.genome, f"no forcing: {exc}"[:300], meta)
        layers = column_layers(col, g, case)
        limits = ["the lab's own column model (no SNOWPACK); flat-plot column"]
        if case.forecast_source == ForecastSource.archived_gfs:
            limits.append("forecast hours are raw GFS at the plot (no correction)")
        if any(ly.extra.get("in_new_snow") for ly in layers) and g["col_new_weak_factor"] < 1.0:
            limits.append("weak layers formed in snow since the last pit are given a lower probability")
        return build_prediction(case, self.genome, col.hs, layers, g["presence_confidence"], limits,
                                meta | notes)


__all__ = ["Column", "ColumnAgent", "ColumnExt", "Forcing", "Hour", "column_forcing", "column_layers",
           "layers_from_column", "run_hours", "simulate"]


def merge_facet_split(layers: list, tol: float, facet_tol: float, facet_max_m: float) -> list:
    """ADR-214: as ``merge_engine_layers``, but faceted elements (FC, DH) merge only within ``facet_tol`` hand
    hardness (below 0: ``tol``) and a faceted layer stops growing once it is ``facet_max_m`` thick (0: no limit), so
    runs of facets are drawn as several layers, as pits draw them."""
    out: list = []
    for ly in layers:
        if ly.bottom_depth_m - ly.top_depth_m <= 0:
            continue
        m = out[-1] if out else None
        fac = bool(ly.grain) and ly.grain[:2] in ("FC", "DH")
        t = facet_tol if fac and facet_tol >= 0.0 else tol
        ok = m is not None and m.grain == ly.grain and (m.hardness_index is None or ly.hardness_index is None
                                                        or abs(m.hardness_index - ly.hardness_index) <= t)
        if ok and fac and facet_max_m > 0.0 and m.bottom_depth_m - m.top_depth_m >= facet_max_m:
            ok = False
        if ok:
            tm, tl = m.bottom_depth_m - m.top_depth_m, ly.bottom_depth_m - ly.top_depth_m
            def wa(a, b, tm=tm, tl=tl):
                return a if b is None else b if a is None else (a * tm + b * tl) / max(tm + tl, 1e-12)
            out[-1] = m.model_copy(update={"bottom_depth_m": ly.bottom_depth_m,
                                           "hardness_index": wa(m.hardness_index, ly.hardness_index),
                                           "density_kg_m3": wa(m.density_kg_m3, ly.density_kg_m3)})
        else:
            out.append(ly)
    return out
