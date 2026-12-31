"""Process agent: the column model (ADR-118) with eight named processes, each with an on/off switch and its own
strengths as genes (ADR-120; owner 2026-11-19: "look at a few others with differing genome structures").

The column model's heat, water, settlement and snowfall are unchanged and its energy, water, new-snow and
settlement settings are fixed at their defaults (not in this genome). What evolves is which processes run and how
strongly. Every default is a published or textbook value written down before any scoring:

- ``proc_sw_kinetics``: faceting depends on the snow as well as the gradient (Marbouty 1980). The rate peaks at
  ``proc_facet_peak_c`` (Lorentzian, half width ``proc_facet_peak_width_k``) and falls to zero as density rises to
  ``proc_facet_density_max``: dense snow has no room to grow facets or depth hoar.
- ``proc_sw_crust``: faceting next to a crust (Hammonds et al. 2015: the gradient at an ice layer is many times the
  bulk gradient). The gradient that drives faceting is multiplied by ``proc_crust_boost_below`` in the element under
  a crust and ``proc_crust_boost_above`` in the one on it.
- ``proc_sw_wet``: dry snow on wet snow (Jamieson and Fierz 2004: facets within hours while the wet layer holds
  0 degC). An element on a wet or refreezing one facets from the gradient of the hour, not the day's average, at
  ``proc_wet_facet_mult`` times the rate.
- ``proc_sw_surface``: near-surface faceting in clear cold spells (Birkeland 1998). Dry snow lighter than
  ``proc_nsf_max_density`` within ``proc_nsf_depth_m`` of the surface facets from the hour's own gradient above
  ``proc_nsf_gradient_k_m`` (``proc_nsf_hours`` at that gradient).
- ``proc_sw_hoar``: surface hoar grows fastest in a light breeze and with more vapour (Hachikubo and Akitaya 1997;
  Stoessel et al. 2010): growth x a wind factor (``proc_sh_calm_frac`` in calm air, 1 at ``proc_sh_best_wind_ms``,
  0 at ``col_sh_max_wind_ms``) x the vapour pressure excess of the air over the surface /
  ``proc_sh_vapour_ref_hpa`` (at most 3).
- ``proc_sw_wind``: wind packs loose surface snow only while it drifts (Sommer et al. 2018; Li and Pomeroy 1997):
  above ``proc_drift_wind_ms`` dry new snow in the top 10 cm densifies toward ``proc_slab_density_kg_m3`` and
  becomes small rounded grains.
- ``proc_sw_ground``: the ground under thin snow is colder than 0 degC: ground temperature + ``proc_ground_cool_frac``
  x the air temperature of about the last ten days x exp(-depth / 0.3 m).
- ``proc_sw_round``: rounding is faster the weaker the gradient: rate x 2 x (1 - gradient / the faceting gradient).

Weather switches (ADR-152, fixed, off unless a run or a check turns them on), published numbers only:

- ``proc_sw_phase``: rain or snow from air temperature and humidity (Jennings and Molotch 2019, their Eq. 1, the
  bivariate logistic of Jennings et al. 2018): snow share = 1 / (1 + exp(-10.04 + 1.41 (Ta - ``proc_phase_shift_k``)
  + 0.09 RH%)): ``on`` uses it as the hour's solid share (a smooth band), ``cut`` as the paper does (all snow at
  50 % or more, else all rain); without humidity the column's ramp.
- ``proc_sw_catch``: snow gauges catch less in wind (Kochendorfer et al. 2017, Eq. 3 and Table 2, single-Alter
  shield, wind at gauge height capped at 7.2 m/s): catch = exp(-0.0348 U (1 - atan(1.366 Ta) + 0.779)). On gauge
  hours ``on`` divides the raw gauge by the catch in place of the plot's fixed gauge factor; ``norm`` divides by the
  catch and rescales so the visible gauge total stays what the fixed factor gives (only the storm-to-storm split
  changes).
- ``proc_sw_newsnow`` (ADR-153): density of falling snow from a published formula in place of the column model's
  line: ``hedstrom`` (Hedstrom and Pomeroy 1998, 67.92 + 51.25 exp(Ta / 2.59), Ta capped at +1 degC) or ``pahaut``
  (Pahaut 1976 as Crocus uses it, 109 + 6 Ta + 26 sqrt(wind)).
- ``proc_sw_meltkeep`` (ADR-156): melt forms resist faceting. Refrozen melt forms are bonded, dense ice grains, so
  the density brake of the faceting kinetics (Marbouty 1980) stays on them when ``proc_sw_kinetics`` is off:
  ``brake`` multiplies a melt form's faceting by the kinetics' room factor (zero at ``proc_facet_density_max``);
  ``crust`` starts a melt form of the start pit that is pencil hard or harder as a melt-freeze crust (a hard,
  dry melt form is a refrozen crust; observers often write MF for it); ``both`` does both. ``refreeze``
  (ADR-167) does what ``crust`` does and also turns any melt form that has refrozen (dry and below 0 degC) and is
  dense enough for pencil hardness (the pits' density-hardness line) into a melt-freeze crust, whatever the crust
  gate says: a melt layer that hard is a crust, not snow that can facet.
- ``proc_crust_facet_mult`` (ADR-195): crusts break down into facets under a strong gradient. A crust's faceting
  progress counts from the hour it became a crust; once it reaches ``proc_crust_facet_mult`` (in units of the
  progress that turns snow to facets) the crust, dry and below 0 degC, becomes facets. 0 (the default) never.
  ``proc_crust_facet_where`` ``lower``: only in the lower half of the snowpack.
- ``proc_sw_pitsh`` (ADR-171): ``facets`` starts surface hoar of the start pit whose grains are smaller than
  ``proc_pitsh_min_mm`` as facets. In the pits, small buried hoar is usually gone by the next pit (mostly facets at
  that depth), while large hoar is found again; Carver kept every pit hoar layer as hoar, its main false alarm.
"""

from __future__ import annotations

import math

import numpy as np

from snowagent.lab.agents import column as cm
from snowagent.lab.agents import grain_blend as gb
from snowagent.lab.agents import hardness_fix as hf
from snowagent.lab.agents.column import Column, ColumnExt, Hour
from snowagent.lab.agents.common import block_defaults, build_prediction, insufficient, latest_season_pit
from snowagent.lab.schemas.benchmark import ForecastSource, VisibleBenchmarkCase
from snowagent.lab.schemas.genome import AgentFamily, AgentGenome
from snowagent.lab.schemas.prediction import SnowpackPrediction

AGENT_VERSION = "process-1"
FIXED_BLOCKS = ("col_forcing", "new_snow", "col_energy", "col_settlement", "col_water")  # at their defaults
PACK_DEPTH_M = 0.10  # wind packs the top 10 cm
GROUND_E_FOLD_M = 0.3
GROUND_AVG_H = 240.0
HARD_MELT_RHO = cm.density_from_hardness(cm.CRUST_MIN_HARD)  # ADR-167: pencil on the pits' density line
SPELL_END_H = 24.0  # hours below 0 degC that end a warm spell (ADR-141)
# ADR-152 published coefficients
JM19_BI = (-10.04, 1.41, 0.09)  # Jennings and Molotch 2019 Eq. 1: p_snow = 1 / (1 + exp(a + b Ta + c RH%))
K17_SA_GH = (0.0348, 1.366, 0.779, 7.2)  # Kochendorfer et al. 2017 Table 2: single-Alter, gauge-height wind
CATCH_MIN = 0.25  # no hour's catch below this (the fit's range)


def jennings_snow_share(ta_c: float, rh: float, shift_k: float = 0.0) -> float:
    """Solid share from air temperature (degC) and relative humidity (0-1), ADR-152."""
    a, b, c = JM19_BI
    x = a + b * (ta_c - shift_k) + c * 100.0 * min(max(rh, 0.0), 1.0)
    return float(1.0 / (1.0 + math.exp(min(max(x, -50.0), 50.0))))


def gauge_catch(vw: float, ta_c: float) -> float:
    """Share of the true precipitation a single-Alter gauge catches (Kochendorfer et al. 2017), ADR-152."""
    a, b, c, cap = K17_SA_GH
    u = min(max(vw, 0.0) if math.isfinite(vw) else 0.0, cap)
    return float(max(math.exp(-a * u * (1.0 - math.atan(b * ta_c) + c)), CATCH_MIN))


def genes_of(genome: AgentGenome) -> dict:
    """The genome's genes over the fixed column settings (plot snowfall genes map onto the column's). A
    ``process_melt`` genome (ADR-136) carries the ``col_energy`` and ``col_water`` genes itself, and a
    ``process_settle`` genome (ADR-169) the ``col_settlement`` genes, so they override the fixed defaults; at those
    defaults it is exactly the process agent."""
    g = block_defaults(*FIXED_BLOCKS, "proc_switches", "proc_strengths", "proc_weather") | dict(genome.genes)
    for plot in ("bow", "goat", "simp", "park"):  # park: ADR-172
        if f"snow_mult_{plot}" in g:
            g[f"col_precip_mult_{plot}"] = g[f"snow_mult_{plot}"]
    return g


class Spell:
    """The latest warm spell (ADR-141): it starts with an hour above 0 degC and ends after ``SPELL_END_H`` hours
    below; its rain, hours above 0 degC and warmest hour stay until the next spell starts. Strong-sun days (day
    mean sunlight of at least ``proc_cg_sun_wm2``, counted in 24-hour blocks) are counted in a row, ending at a
    day below."""

    def __init__(self) -> None:
        self.active = False
        self.cold_h = 0.0
        self.rain = 0.0
        self.warm_h = 0.0
        self.tmax = -99.0
        self.fresh = False  # a spell that may still add its crust
        self.day_sw: list[float] = []
        self.sun_days = 0

    def update(self, g: dict, hr: Hour) -> None:
        if hr.ta > 0.0:
            if not self.active:
                self.active, self.rain, self.warm_h, self.tmax, self.fresh = True, 0.0, 0.0, -99.0, True
            self.cold_h = 0.0
            self.warm_h += 1.0
        elif self.active:
            self.cold_h += 1.0
            if self.cold_h >= SPELL_END_H:
                self.active = False
        if self.active:
            self.rain += hr.rain
            self.tmax = max(self.tmax, hr.ta)
        self.day_sw.append(hr.sw)
        if len(self.day_sw) == 24:
            strong = sum(self.day_sw) / 24.0 >= g["proc_cg_sun_wm2"]
            self.sun_days = self.sun_days + 1 if strong else 0
            if strong and self.sun_days >= g["proc_cg_sun_days"]:
                self.fresh = True
            self.day_sw = []

    def opens(self, g: dict) -> bool:
        if self.sun_days >= g["proc_cg_sun_days"]:
            return True
        if self.warm_h <= 0.0:
            return False
        return self.rain >= g["proc_cg_rain_mm"] or self.warm_h >= g["proc_cg_warm_h"]


def small_hoar_to_facets(col: Column, pit, min_mm: float) -> int:
    """ADR-171: surface hoar the observer drew in the start pit with grains smaller than ``min_mm`` starts as
    facets. Small buried hoar is seldom found again in the next pit (where the pits show it gone, they mostly show
    facets at that depth); large hoar is. A layer without a recorded size stays surface hoar. Returns the elements
    changed."""
    hs = cm.pit_snow_depth(pit) or 0.0
    small = []
    for ly in pit.layers:
        size = ly.grain_size_mm if ly.grain_size_mm is not None else ly.grain_size_max_mm
        if (ly.grain_primary or "")[:2] == "SH" and size is not None and size < min_mm:
            small.append((ly.top_depth_m, ly.bottom_depth_m))
    if not small or hs <= 0.0:
        return 0
    n = 0
    z = 0.0
    for i in range(len(col)):  # bottom first
        depth = hs - (z + col.dz[i] / 2)
        z += col.dz[i]
        if col.cls[i] == "SH" and any(top - 1e-6 <= depth <= bot + 1e-6 for top, bot in small):
            h = col.hard0[i]
            cm._set(col, i, "FC")
            col.hard0[i] = h
            col.fac[i] = 1.0
            n += 1
    return n


class ProcessExt(ColumnExt):
    def __init__(self, g: dict) -> None:
        self.on = {k[len("proc_sw_"):]: v == "on" for k, v in g.items() if k.startswith("proc_sw_")}
        self.on.setdefault("crustgate", False)  # ADR-141 switch: genomes without it keep it off
        self.on.setdefault("duration", False)  # ADR-143 switch, likewise
        self.phase = str(g.get("proc_sw_phase", "off"))  # ADR-152 switches, likewise
        self.catch = str(g.get("proc_sw_catch", "off"))
        mk = str(g.get("proc_sw_meltkeep", "off"))  # ADR-156, likewise
        self.melt_brake, self.melt_crust = mk in ("brake", "both"), mk in ("crust", "both", "refreeze")
        self.melt_refreeze = mk == "refreeze"
        self.pit_sh = str(g.get("proc_sw_pitsh", "off"))  # ADR-171, likewise
        self.pit_sh_min = float(g.get("proc_pitsh_min_mm", 6.0))
        self.catch_k = 1.0
        self.ta_bar: float | None = None
        self.spell = Spell()
        self.nopit = True

    def start(self, g: dict, col: Column, pit) -> None:
        self.nopit = pit is None or not cm.pit_snow_depth(pit)
        if self.pit_sh == "facets" and pit is not None:
            small_hoar_to_facets(col, pit, self.pit_sh_min)
        if not self.melt_crust:
            return
        for i in range(len(col)):  # ADR-156: a hard, dry melt form of the start pit is a melt-freeze crust
            if (col.cls[i] == "MF" and np.isfinite(col.hard0[i]) and col.hard0[i] >= cm.CRUST_MIN_HARD
                    and col.water[i] <= 1e-6):
                h = col.hard0[i]
                cm._set(col, i, "MFcr")
                col.hard0[i] = h

    def prepare(self, g: dict, wx) -> None:
        if self.catch != "norm" or wx.gauge is None:
            return
        m = wx.gauge & (wx.psum > 0)
        if not m.any():
            return
        ce = np.array([gauge_catch(v, t) for v, t in zip(wx.vw[m], wx.ta[m], strict=True)])
        self.catch_k = float(wx.psum[m].sum() / (wx.psum[m] / ce).sum())

    def precip(self, g: dict, i: int, wx, p: float) -> float:
        if self.catch == "off" or p <= 0.0 or wx.gauge is None or not wx.gauge[i]:
            return p
        ce = gauge_catch(float(wx.vw[i]), float(wx.ta[i]))
        if self.catch == "norm":
            return p / ce * self.catch_k
        return p / ce / max(wx.gauge_factor, 1e-6)

    def snow_share(self, g: dict, ta: float, rh: float) -> float:
        if self.phase != "off" and math.isfinite(rh):
            p = jennings_snow_share(ta, rh, g.get("proc_phase_shift_k", 0.0))
            return p if self.phase == "on" else float(p >= 0.5)  # cut: all snow or all rain, the paper's own use
        return super().snow_share(g, ta, rh)

    def ground_temp(self, g: dict, col: Column, tg: float, hr: Hour) -> float:
        self.ta_bar = hr.ta if self.ta_bar is None else self.ta_bar + (hr.ta - self.ta_bar) / GROUND_AVG_H
        tg = tg + self.ground_shift(g, hr.t)
        if not self.on["ground"]:
            return tg
        return tg + g["proc_ground_cool_frac"] * min(self.ta_bar, 0.0) * math.exp(-col.hs / GROUND_E_FOLD_M)

    def ground_shift(self, g: dict, t: float) -> float:
        """ADR-297: ``proc_ground_late_k`` added to the ground's temperature from 1 February to 30 June (ground
        cooled through the winter). ``t``: hours after the as-of time, whose day of the year is ``doy``."""
        late = float(g.get("proc_ground_late_k", 0.0))
        if late == 0.0 or self.doy is None:
            return 0.0
        since_oct = ((self.doy + t / 24.0 - 1.0) % 365.0 + 1.0 - 274.0) % 365.0  # days since 1 October
        return late if 123.0 <= since_oct < 273.0 else 0.0

    def slow_dh(self, g: dict) -> bool:
        """ADR-212: whether the slow depth hoar rule acts in this run."""
        return self.nopit or str(g.get("col_slow_dh_scope", "all")) == "all"

    def metamorphism(self, g: dict, col: Column, ts: float, tg: float, hr: Hour) -> bool:
        n = len(col)
        z = np.cumsum(col.dz) - col.dz / 2
        zz = np.concatenate([[0.0], z, [col.hs]])
        tt = np.concatenate([[tg], col.T, [ts]])
        g_now = (tt[:-2] - tt[2:]) / np.maximum(zz[2:] - zz[:-2], 1e-3)
        col.gbar = col.gbar + (g_now - col.gbar) / cm.GRAD_AVG_H
        cm.grow_grains(col)
        grad = np.abs(col.gbar)
        dry = col.water <= 1e-6
        rho = col.rho
        crust = np.array([c == "MFcr" for c in col.cls], dtype=bool)
        rate = np.ones(n)  # multiplies faceting progress
        # ADR-190: in a warm pack (mass-weighted mean temperature at or above proc_boost_pack_tmax_c) the crust and
        # wet-layer faceting boosts are off; the default 1 degC keeps them always on
        tmax = float(g.get("proc_boost_pack_tmax_c", 1.0))
        boosts = tmax > 0.5 or float(np.average(col.T, weights=np.maximum(col.ice, 1e-9))) < tmax
        if self.on["crust"] and n > 1 and boosts:
            grad = grad.copy()
            grad[:-1] = np.where(crust[1:] & ~crust[:-1], grad[:-1] * g["proc_crust_boost_below"], grad[:-1])
            grad[1:] = np.where(crust[:-1] & ~crust[1:], grad[1:] * g["proc_crust_boost_above"], grad[1:])
        if self.on["wet"] and n > 1 and boosts:
            on_wet = np.zeros(n, dtype=bool)
            on_wet[1:] = (col.water[:-1] > 1e-6) | (col.frz[:-1] > 0.0)
            on_wet &= dry
            grad = np.where(on_wet, np.maximum(grad, np.abs(g_now)), grad)
            rate = np.where(on_wet, rate * g["proc_wet_facet_mult"], rate)
        upper = self.warm_upper(g, col, z, hr)  # ADR-605
        if upper is not None:
            rate = np.where(upper, rate * g.get("proc_st_facet_mult", 1.0), rate)
        t_snow = np.minimum(col.T, 0.0)
        tf_round = np.exp(g["col_temp_coeff"] * t_snow)
        if self.on["kinetics"]:
            tf = 1.0 / (1.0 + ((t_snow - g["proc_facet_peak_c"]) / g["proc_facet_peak_width_k"]) ** 2)
            room = np.clip((g["proc_facet_density_max"] - rho) / max(g["proc_facet_density_max"] - 150.0, 1.0),
                           0.0, 1.0)
        else:
            tf, room = tf_round, np.ones(n)
            if self.melt_brake:  # ADR-156: melt forms keep the kinetics' density brake
                melt = np.array([c == "MF" for c in col.cls], dtype=bool)
                dmax = g["proc_facet_density_max"]
                room = np.where(melt, np.clip((dmax - rho) / max(dmax - 150.0, 1.0), 0.0, 1.0), room)
        g0, gdh = g["col_facet_gradient_k_m"], g["col_dh_gradient_k_m"]
        col.age += 1.0
        strong = dry & (grad >= g0)
        excess = (grad - g0) / g0
        if self.on["duration"]:  # ADR-143: hours above the threshold count, not how far above it
            excess = np.minimum(excess, g["proc_facet_excess_cap"])
        col.fac = np.where(strong, col.fac + excess * tf * room * rate / g["col_facet_hours"], col.fac)
        slow_f = float(g.get("col_slow_facet_frac", 1.0))
        if slow_f < 1.0:  # ADR-188: slow faceting under a moderate gradient, between slow_f x g0 and g0
            mid = dry & (grad >= slow_f * g0) & ~strong
            where = str(g.get("col_slow_facet_where", "all"))
            if where == "rounded":  # only rounded old snow (not storm snow still decomposing)
                mid &= np.array([c == "RG" for c in col.cls], dtype=bool)
            elif where == "lower":  # only the lower half of the snowpack
                mid &= z <= 0.5 * col.hs
            elif where == "lower_or_new":  # ADR-216: the lower half, plus new snow and its fragments anywhere
                mid &= (z <= 0.5 * col.hs) | np.array([c in ("PP", "DF") for c in col.cls], dtype=bool)
            col.fac = np.where(mid, col.fac + tf * room * rate / (g["col_facet_hours"] * g.get("col_slow_facet_mult", 10.0)),
                               col.fac)
        if self.on["surface"]:
            depth = col.hs - z  # mid depth below the surface
            loose = np.array([c in ("PP", "DF", "RG") for c in col.cls], dtype=bool)
            near = (dry & loose & (depth <= g["proc_nsf_depth_m"]) & (rho <= g["proc_nsf_max_density"])
                    & (np.abs(g_now) >= g["proc_nsf_gradient_k_m"]))
            col.fac = np.where(near, col.fac + np.abs(g_now) / g["proc_nsf_gradient_k_m"] / g["proc_nsf_hours"],
                               col.fac)
        weak = 2.0 * np.clip(1.0 - grad / g0, 0.0, 1.0) if self.on["round"] else np.ones(n)
        release = None
        if upper is not None and g.get("proc_st_round_mult", 0.0) > 0.0:
            release = upper & dry & ~strong & np.array([c == "FC" for c in col.cls], dtype=bool)
            weak = np.where(release, weak * g["proc_st_round_mult"], weak)
        col.rnd = np.where(strong, np.maximum(col.rnd - 1.0 / g["col_facet_hours"], 0.0),
                           np.where(dry, col.rnd + tf_round * weak / g["col_round_hours"], col.rnd))
        dh_h, scoped = g["col_dh_hours"], self.slow_dh(g)
        if scoped and float(g.get("col_slow_dh_hours", 0.0)) > 0.0:  # ADR-212
            dh_h = float(g["col_slow_dh_hours"])
        col.dhp = np.where(dry & (grad >= gdh) & (col.fac >= 1.0), col.dhp + tf * room / dh_h, col.dhp)
        slow_d = float(g.get("col_slow_dh_frac", 1.0))
        if slow_d < 1.0 and scoped:  # ADR-212: facets keep turning to depth hoar, slower, under a moderate gradient
            mid_dh = dry & (grad >= slow_d * gdh) & (grad < gdh) & (col.fac >= 1.0)
            col.dhp = np.where(mid_dh, col.dhp + tf * room / (dh_h * g.get("col_slow_dh_mult", 3.0)), col.dhp)
        col.wet_h = np.where(dry, 0.0, col.wet_h + 1.0)
        if self.on["crustgate"]:
            self.spell.update(g, hr)
            self.gate(g, col, dry)
        if self.melt_refreeze:
            self.hard_refreeze(col, dry, rho)
        cm.grain_changes(g, col, dry, tf_round, release)
        self.crust_facets(g, col, crust, z)
        return True

    @staticmethod
    def warm_upper(g: dict, col: Column, z: np.ndarray, hr: Hour) -> np.ndarray | None:
        """ADR-605: the elements in the upper half of the snowpack in an hour with plot-station weather (any hour
        with ``proc_st_warm_scope`` all) and a pack
        whose mass-weighted mean temperature is at least ``proc_st_warm_c``; None when that is off (1 degC, the
        default) or the hour does not count. There new faceting runs at ``proc_st_facet_mult`` times its rate, and
        with ``proc_st_round_mult`` above 0 dry facets under a weak gradient round back that many times faster than
        usual, whatever holds them otherwise (``col_facet_persist``, ``col_old_facets``)."""
        tmin = float(g.get("proc_st_warm_c", 1.0))
        if tmin > 0.5 or not (hr.station or str(g.get("proc_st_warm_scope", "station")) == "all"):
            return None
        if float(np.average(col.T, weights=np.maximum(col.ice, 1e-9))) < tmin:
            return None
        return z > 0.5 * col.hs

    @staticmethod
    def crust_facets(g: dict, col: Column, was: np.ndarray, z: np.ndarray) -> None:
        """ADR-195: a crust's faceting progress counts from the hour it became a crust; a dry, cold crust whose
        progress reaches ``proc_crust_facet_mult`` breaks down into facets."""
        mult = float(g.get("proc_crust_facet_mult", 0.0))
        if mult <= 0.0 or len(was) != len(col):
            return
        now = np.array([c == "MFcr" for c in col.cls], dtype=bool)
        col.fac[now & ~was] = 0.0  # a new crust starts with no faceting progress of its own
        go = now & was & (col.fac >= mult) & (col.water <= 1e-6) & (col.T < -0.1)
        if str(g.get("proc_crust_facet_where", "all")) == "lower":
            go &= z <= 0.5 * col.hs
        base_mult = float(g.get("proc_crust_base_mult", 0.0))
        if base_mult > 0.0:  # ADR-449: crusts near the ground break down sooner; the base dries just below 0 degC
            base = z <= float(g.get("proc_crust_base_frac", 0.15)) * col.hs
            go |= base & now & was & (col.fac >= base_mult) & (col.water <= 1e-6) & (col.T < 0.0)
        for i in np.flatnonzero(go):
            cm._set(col, i, "FC")
            col.fac[i], col.rnd[i] = 1.0, 0.0

    @staticmethod
    def hard_refreeze(col: Column, dry: np.ndarray, rho: np.ndarray) -> None:
        """ADR-167: a refrozen melt form of pencil hardness or harder (by density) is a melt-freeze crust."""
        for i in np.flatnonzero(dry & (col.T < 0.0) & (rho >= HARD_MELT_RHO)):  # at the ground it dries just below 0
            if col.cls[i] == "MF":
                h = col.hard0[i]
                cm._set(col, i, "MFcr")
                col.hard0[i] = h  # a pit's melt form keeps the observer's hardness
                col.frz[i] = 0.0

    def gate(self, g: dict, col: Column, dry: np.ndarray) -> None:
        """ADR-141 crust gate: a refreeze becomes a crust only after a warm spell of the kind that left crusts in
        the training winters' pits (enough rain, enough hours above 0 degC, or a run of strong-sun days); after
        such a spell the topmost refrozen element becomes a crust even if it refroze less than the column's
        crust threshold (once per spell)."""
        ready = dry & (col.T < -0.1) & np.array([c not in ("MFcr", "SH") for c in col.cls], dtype=bool)
        made = ready & (col.frz >= g["col_crust_water_frac"] * col.ice)
        if not self.spell.opens(g):
            col.frz[made] = 0.0  # this refreeze leaves no crust
            return
        if made.any() or not self.spell.fresh:
            return
        top = np.flatnonzero(ready & (col.frz > 0.0))
        if len(top):
            i = int(top[-1])
            col.frz[i] = max(col.frz[i], g["col_crust_water_frac"] * col.ice[i])
            self.spell.fresh = False

    def after_step(self, g: dict, col: Column, hr: Hour) -> None:
        if not self.on["wind"] or hr.vw < g["proc_drift_wind_ms"] or hr.q_melt > 0 or not len(col):
            return
        target = g["proc_slab_density_kg_m3"]
        share = min(1.0, 0.1 * (hr.vw - g["proc_drift_wind_ms"] + 1.0))  # of the way to the slab density, per hour
        depth = 0.0
        for i in range(len(col) - 1, -1, -1):
            if depth >= PACK_DEPTH_M or col.cls[i] not in ("PP", "DF") or col.water[i] > 1e-6:
                break
            depth += col.dz[i]
            mass = col.ice[i]
            rho = mass / max(col.dz[i], 1e-6)
            if rho < target:
                rho += share * (target - rho)
                col.dz[i] = mass / rho
            if col.cls[i] == "PP":
                cm._set(col, i, "DF")
            elif rho >= 0.85 * target:
                cm._set(col, i, "RG")
                col.rnd[i] = max(col.rnd[i], g["col_df_hours"] / g["col_round_hours"])

    def hoar_growth(self, g: dict, hr: Hour, dew_c: float, rate: float) -> float:
        if not self.on["hoar"]:
            return super().hoar_growth(g, hr, dew_c, rate)
        if hr.ts >= dew_c:
            return 0.0
        best, vmax = g["proc_sh_best_wind_ms"], g["col_sh_max_wind_ms"]
        if hr.vw <= best:
            wind = g["proc_sh_calm_frac"] + (1.0 - g["proc_sh_calm_frac"]) * hr.vw / best
        elif hr.vw < vmax:
            wind = (vmax - hr.vw) / (vmax - best)
        else:
            return 0.0
        excess = float(cm.sat_vapour_hpa(dew_c) - cm.sat_vapour_hpa(hr.ts))
        return rate * wind * float(np.clip(excess / g["proc_sh_vapour_ref_hpa"], 0.0, 3.0))


SECOND_FROM = {"rg": ("RG",), "rgdf": ("RG", "DF"), "rgdfmf": ("RG", "DF", "MF")}


def second_opinion_layers(layers: list, hs: float, wdz, wcls, mode: str, frac: float, prob: float = 0.0,
                          keep: bool = False) -> int:
    """ADR-278: relabel as facets the pit-run ``layers`` (depth ``hs``) of the classes ``mode`` names whose relative
    depth is at least ``frac`` facets (FC or DH) in the weather-only column (element thicknesses ``wdz`` and classes
    ``wcls``, bottom first). Returns how many. The lab's agent and the site's main model both call this."""
    wdz = np.asarray(wdz, dtype=float)
    whs = float(wdz.sum())
    if whs <= 0 or hs <= 0 or not len(wdz) or mode not in SECOND_FROM:
        return 0
    top = (whs - np.cumsum(wdz)) / whs  # relative depth of each element's top
    els = [(t, t + dz / whs, c in ("FC", "DH")) for t, dz, c in zip(top, wdz, wcls, strict=True)]
    want, n = SECOND_FROM[mode], 0
    for ly in layers:
        if not ly.grain or ly.grain[:2] not in want or ly.grain.startswith("MFcr") or ly.thickness <= 0:
            continue
        a, b = ly.top / hs, ly.bottom / hs
        fac = sum(max(0.0, min(b, e1) - max(a, e0)) for e0, e1, f in els if f)
        if fac >= frac * (b - a):
            ly.extra = {**ly.extra, "second_opinion": True}
            if keep:  # rounding facets at the layer's own presence, classed as ordinary snow
                ly.grain = "FCxr"
                ly.extra["not_weak"] = True
                n += 1
                continue
            ly.grain = "FC"
            if prob > 0.0:  # a faceted-rounds call, not a persistent weak layer: below the weak-layer line
                ly.prob = min(ly.prob, prob)
            n += 1
    return n


def second_opinion_on(g: dict) -> bool:
    return str(g.get("proc_pit_second", "off")) != "off"


_PITLESS: dict[int, tuple[VisibleBenchmarkCase, VisibleBenchmarkCase]] = {}


def _pitless(case: VisibleBenchmarkCase) -> VisibleBenchmarkCase:
    """The case without its pits, the same object for every genome of a case, so that its weather is built once
    (``column.column_forcing`` keeps it per case object; ADR-545)."""
    from snowagent.lab.competition.runner import without_pits

    hit = _PITLESS.get(id(case))
    if hit is None or hit[0] is not case:
        if len(_PITLESS) >= 4:
            _PITLESS.pop(next(iter(_PITLESS)))
        hit = _PITLESS[id(case)] = (case, without_pits(case))
    return hit[1]


def second_opinion(case: VisibleBenchmarkCase, g: dict, layers: list, hs: float, mode: str, frac: float,
                   prob: float = 0.0, keep: bool = False) -> int:
    """ADR-278: ``second_opinion_layers`` against the same model run on weather alone from the season start."""
    try:
        wcol, _ = cm.simulate(_pitless(case), g, ProcessExt(g))
    except ValueError:
        return 0
    return second_opinion_layers(layers, hs, wcol.dz, wcol.cls, mode, frac, prob, keep)


def _naming(case: VisibleBenchmarkCase, g: dict):
    """ADR-900: the grain blend's shares and, from a pit, the weather-only column's facets, for the one search that names and
    cuts the layers; None when there is no day of weather for the networks."""
    shares = gb.case_shares(case, _pitless(case), str(g["proc_grain_blend"]))
    if shares is None:
        return None
    wcol = None
    if str(g.get("proc_pit_second", "off")) in SECOND_FROM and latest_season_pit(case) is not None:
        try:
            wcol, _ = cm.simulate(_pitless(case), g, ProcessExt(g))
        except ValueError:
            wcol = None
    return naming_of(g, shares, *((wcol.dz, wcol.cls) if wcol is not None else (None, None)))


def naming_of(g: dict, shares: np.ndarray, wdz=None, wcls=None):
    """``layer_cuts.Naming`` from the grain blend's ``shares`` and, from a pit, the weather-only column (element
    thicknesses and classes, bottom first). The lab's agent and the site's main model both call this (ADR-900, ADR-960)."""
    from snowagent.lab.agents.layer_cuts import Naming

    mode, faceted = str(g.get("proc_pit_second", "off")), None
    if mode in SECOND_FROM and wdz is not None:
        if g.get("proc_pit_second_keep", "off") != "on":
            raise ValueError("proc_grain_blend v1-cuts needs proc_pit_second_keep on")
        dz = np.asarray(wdz, dtype=float)
        if len(dz) and dz.sum() > 0:
            top = (dz.sum() - np.cumsum(dz)) / dz.sum()
            faceted = np.c_[top, top + dz / dz.sum()][[c in ("FC", "DH") for c in wcls]]
    return Naming(shares, faceted, float(g.get("proc_pit_second_frac", 0.5)), SECOND_FROM.get(mode, ()))


class ProcessAgent:
    def __init__(self, genome: AgentGenome) -> None:
        if genome.family not in (AgentFamily.process, AgentFamily.process_melt, AgentFamily.process_settle):
            raise ValueError(f"ProcessAgent needs a process genome, got {genome.family}")
        self.genome = genome
        self.agent_id = genome.agent_id

    def predict(self, case: VisibleBenchmarkCase, seed: int) -> SnowpackPrediction:
        g = genes_of(self.genome)
        meta = {"agent_version": AGENT_VERSION}
        if case.site is None or not case.weather_observed:
            return insufficient(case, self.genome, "no visible weather", meta)
        ext = ProcessExt(g)
        try:
            col, notes = cm.simulate(case, g, ext)
        except ValueError as exc:
            return insufficient(case, self.genome, f"no forcing: {exc}"[:300], meta)
        naming = _naming(case, g) if gb.joint(g) else None  # ADR-900: names and cuts in one search
        layers = cm.column_layers(col, g, case, naming)
        limits = ["the lab's own column model with switchable processes (no SNOWPACK); flat-plot column"]
        if hf.is_on(g):  # ADR-177: the learned hardness fix (hardness only; no layer added, removed or relabelled)
            pit = latest_season_pit(case)
            wx = cm.column_forcing(case, pit.t_rel_h if pit is not None else -math.inf)
            plot = str(getattr(case.site_code, "value", case.site_code))
            hf.apply(layers, col.hs, wx, float(case.horizon_hours), pit, plot,
                     float(case.as_of_day_of_year) + float(case.horizon_hours) / 24.0,
                     guard=str(g.get("proc_hardfix_guard", "off")), step=str(g.get("proc_hardfix_step", "off")))
            limits.append("layer hardness from a small learned fix fitted on training-winter pits (ADR-177)")
        mode = str(g.get("proc_pit_second", "off"))
        if naming is not None:
            notes["second_opinion_facets"] = len(naming.not_weak or ())
        elif mode != "off" and latest_season_pit(case) is not None:  # ADR-278: second opinion from the weather alone
            n = second_opinion(case, g, layers, col.hs, mode, float(g.get("proc_pit_second_frac", 0.5)),
                               float(g.get("proc_pit_second_prob", 0.0)),
                               keep=str(g.get("proc_pit_second_keep", "off")) == "on")
            notes["second_opinion_facets"] = n
            if n:
                limits.append("pit layers the weather-only column has faceted are drawn as facets (ADR-278)")
        yp = float(g.get("col_young_facet_prob", 1.0))
        if yp < 1.0:  # ADR-216: young facets (from new snow, not yet fully faceted) drawn but less sure as weak layers
            for ly in layers:
                if ly.extra.get("young_facet"):
                    ly.prob *= yp
        if case.forecast_source == ForecastSource.archived_gfs:
            limits.append("forecast hours are raw GFS at the plot (no correction)")
        notes["processes_on"] = ",".join(k for k, v in sorted(ext.on.items()) if v)
        blend = str(g.get("proc_grain_blend", "off"))
        if blend != "off":
            limits.append("grain type of some layers from a small averaged network (ADR-801)")
        pred = build_prediction(case, self.genome, col.hs, layers, g["presence_confidence"], limits, meta | notes)
        if blend != "off" and naming is None:
            pred, n = gb.apply(pred, case, _pitless(case), blend)
            pred.model_metadata["grain_blend_layers"] = n
        return pred


__all__ = ["ProcessAgent", "ProcessExt", "genes_of"]
