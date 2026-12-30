"""ADR-790: the drawn layers as one best set of cuts, priced by how thick real layers usually are."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pytest

from snowagent.lab.agents import layer_cuts as lc
from snowagent.lab.agents.snowpack import EngineLayer
from snowagent.lab.genome import default_genome

TABLE = np.tile([np.log(0.12), 0.4, 0.3, 0.8], (len(lc.KINDS), 1))


def _els(rows):
    out, z = [], 0.0
    for t, g, h in rows:
        out.append(
            EngineLayer(
                top_depth_m=z,
                bottom_depth_m=z + t,
                grain=g,
                hardness_index=h,
                density_kg_m3=100.0 * h,
            )
        )
        z += t
    return out


def _cost(cuts, z, h, k, hs, price, odds, hard, shares=None):
    total = 0.0
    miss, may = lc.MISMATCH[k], [{int(q)} for q in k]
    if shares is not None:
        band = ((1 - (z[:-1] + z[1:]) / 2 / hs) * len(shares)).astype(int)
        miss = miss.copy()
        for i, q in enumerate(k):
            if q in lc.BULK_KINDS:
                net = sum(shares[band[i], j] * lc.MISMATCH[b] for j, b in enumerate(lc.BULK_KINDS))
                miss[i], may[i] = 0.2 * miss[i] + 0.8 * net, set(lc.BULK_KINDS)
    for a, b in itertools.pairwise(cuts):
        d = np.diff(z)[a:b]
        mean = d @ h[a:b] / d.sum()
        total += price + hard * (d @ (h[a:b] - mean) ** 2) / 4
        if lc.SH in k[a:b]:
            if set(k[a:b]) != {lc.SH}:
                return np.inf
            continue
        x = (z[a] + z[b]) / 2 / hs
        total += min(
            d @ miss[a:b, q]
            + odds
            * ((np.log(z[b] - z[a]) - TABLE[q, :3] @ [1, x, np.log(hs)]) / TABLE[q, 3])
            ** 2
            / 2
            for q in set().union(*may[a:b])
        )
    return total


@pytest.mark.parametrize("seed", range(12))
def test_the_search_finds_the_cheapest_of_all_possible_cuts(seed):
    r = np.random.default_rng(seed)
    n = 9
    z = np.r_[0.0, np.cumsum(r.uniform(0.005, 0.08, n))]
    h, k, hs = r.uniform(1, 5, n), r.integers(0, len(lc.KINDS), n), float(z[-1])
    got = lc.best_cuts(z[:-1], z[1:], h, k, hs, TABLE, 0.005, 0.01, 1.0)
    args = (z, h, k, hs, 0.005, 0.01, 1.0)
    best = min(
        _cost((0, *c, n), *args)
        for m in range(n)
        for c in itertools.combinations(range(1, n), m)
    )
    assert _cost([a for a, _, _ in got] + [n], *args) == pytest.approx(best)
    assert all(
        q in k[a:b] for a, b, q in got
    )  # a layer is only ever named after a grain it holds


@pytest.mark.parametrize("seed", range(8))
def test_names_and_cuts_together_are_the_cheapest_too(seed):
    """ADR-900: the network's shares inside the search."""
    r = np.random.default_rng(100 + seed)
    n = 8
    z = np.r_[0.0, np.cumsum(r.uniform(0.005, 0.08, n))]
    h, k, hs = r.uniform(1, 5, n), r.integers(0, len(lc.KINDS), n), float(z[-1])
    shares = r.dirichlet(np.ones(6) * 0.4, 40)
    got = lc.best_cuts(z[:-1], z[1:], h, k, hs, TABLE, 0.005, 0.01, 1.0, shares)
    args = (z, h, k, hs, 0.005, 0.01, 1.0, shares)
    best = min(_cost((0, *c, n), *args) for m in range(n) for c in itertools.combinations(range(1, n), m))
    assert _cost([a for a, _, _ in got] + [n], *args) == pytest.approx(best)


def test_a_sure_network_names_plain_snow_but_never_a_crust_or_surface_hoar():
    els = _els([(0.05, "RG", 3.0)] * 4 + [(0.01, "SH", 1.0)] + [(0.05, "RG", 3.0)] * 2 + [(0.05, "MFcr", 5.0)] + [(0.05, "RG", 3.0)] * 4)
    hs = els[-1].bottom_depth_m
    shares = np.zeros((40, 6))
    shares[:, 3] = 1.0  # facets everywhere
    out = lc.draw(els, hs, True, "BOW", lc.Naming(shares))
    kept = [x.grain for x in out]
    assert "SH" in kept and "MFcr" in kept and set(kept) == {"FC", "SH", "MFcr"}
    assert out[-1].bottom_depth_m == pytest.approx(hs)
    shares[:] = 0.0
    shares[:, 2] = 1.0  # rounds, as the column has; the weather-only column has facets in the lower half
    second = lc.Naming(shares, np.array([[0.5, 1.0]]), 0.5, ("RG", "DF", "MF"))
    lc.draw(els, hs, False, "BOW", second)
    assert second.second("RG", 0.6, 0.8) and not second.second("RG", 0.1, 0.3) and not second.second("MFcr", 0.6, 0.8)


def test_drawn_layers_cover_the_snowpack_and_keep_surface_hoar_apart():
    els = _els(
        [(0.03, "PP", 1.0)] * 4
        + [(0.01, "SH", 1.0)]
        + [(0.03, "RG", 3.0)] * 5
        + [(0.004, "FC", 2.0)]
        + [(0.03, "RG", 3.0)] * 3
        + [(0.04, "DH", 2.0)] * 4
    )
    hs = els[-1].bottom_depth_m
    for nopit in (True, False):
        out = lc.draw(els, hs, nopit, "BOW")
        assert out[0].top_depth_m == 0.0 and out[-1].bottom_depth_m == pytest.approx(hs)
        assert all(
            a.bottom_depth_m == b.top_depth_m for a, b in itertools.pairwise(out)
        )
        assert [x.grain for x in out if x.grain == "SH"] == ["SH"]
        assert "FC" not in [
            x.grain for x in out
        ]  # a 4 mm sliver inside rounds is drawn into them
        assert out[0].grain == "PP" and out[-1].grain == "DH"
    assert lc.draw([], hs, True, "BOW") == []


def test_the_odds_file_covers_both_areas_and_another_can_be_named(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    banff, parker = lc.odds("GOAT"), lc.odds("PARK")
    assert (
        banff.shape == parker.shape == (len(lc.KINDS), 4)
        and (banff[:, 3] > 0).all()
        and not np.allclose(banff, parker)
    )
    d = json.loads(lc.ODDS_FILE.read_text())
    d["areas"]["banff"]["RG"] = [0.0, 0.0, 0.0, 1.0]
    (tmp_path / "o.json").write_text(json.dumps(d))
    monkeypatch.setenv("SNOWAGENT_LAYER_ODDS", str(tmp_path / "o.json"))
    assert lc.odds("BOW")[lc.kind("RGsr")].tolist() == [0.0, 0.0, 0.0, 1.0]
    monkeypatch.setenv("SNOWAGENT_LAYER_ODDS", str(tmp_path / "none.json"))
    with pytest.raises(ValueError, match="missing"):
        lc.odds("BOW")


def test_the_switch_is_off_by_default():
    assert default_genome("process_settle").genes["col_layer_cuts"] == "off"
    assert lc.kind("MFcr") != lc.kind("MF") and lc.kind(None) == lc.KINDS.index("other")


def test_a_crust_price_drops_only_the_thinnest_crusts_and_only_from_a_pit():
    """ADR-961: a 1 cm crust goes, a 5 cm one stays; weather-only runs, Parker Ridge and a price of 0 are unchanged."""
    els = _els([(0.20, "RGsr", 3.0), (0.01, "MFcr", 3.5), (0.20, "RGsr", 3.0), (0.05, "MFcr", 4.5), (0.40, "FCso", 3.0)])

    def crusts(nopit=False, plot="BOW", crust=0.0):
        return [round(x.bottom_depth_m - x.top_depth_m, 2) for x in lc.draw(els, 0.86, nopit, plot, None, crust) if x.grain == "MFcr"]

    assert crusts() == [0.01, 0.05]
    assert crusts(crust=0.005) == [0.05]
    assert crusts(nopit=True, crust=0.005) == crusts(nopit=True)
    assert crusts(plot="PARK", crust=0.005) == crusts(plot="PARK")
