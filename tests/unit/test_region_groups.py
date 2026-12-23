"""Groups of map spots with similar modelled snowpacks (ADR-365)."""

import gzip
import json

import numpy as np

from snowagent.web import region_groups as rg

WEAK = [[30, "DH"], [20, "FC"], [10, "RG"]]
STRONG = [[10, "FC"], [120, "RG"], [30, "DF"]]
WET = [[50, "MF"], [5, "MFcr"], [15, "MF"]]


def _spots(n=6, jitter=0.0):
    out = {}
    for name, base in (("weak", WEAK), ("strong", STRONG), ("wet", WET)):
        for i in range(n):
            out[f"{name}-{i}"] = [[t * (1 + jitter * i), g] for t, g in base]
    return out


def test_vector_shares_sum_to_one_per_slice():
    hs, v = rg.vector(STRONG)
    assert hs == 160
    assert v.shape == (rg.BINS, len(rg.CLASSES))
    assert np.allclose(v.sum(axis=1), 1.0)
    assert v[0, rg.CLASSES.index("FC")] == 1.0 and v[-1, rg.CLASSES.index("DF")] == 1.0
    assert rg.vector([]) is None and rg.vector([[0, "RG"]]) is None


def test_rounding_facets_and_crusts_map_to_classes():
    assert rg.class_mix("FCxr") == {"FC": 0.5, "RG": 0.5}
    assert rg.class_mix("MFcr") == {"CR": 1.0} and rg.class_mix("IF") == {"CR": 1.0}
    assert rg.class_mix("PPgp") == {"PP": 1.0} and rg.class_mix(None) == {} and rg.class_mix("??") == {}


def test_similarity_is_one_for_same_profile_and_lower_for_other_structure_or_depth():
    vs = [rg.vector(p) for p in (WEAK, WEAK, STRONG, [[2 * t, g] for t, g in WEAK])]
    s = rg.similarity(np.array([v[0] for v in vs]), np.array([v[1] for v in vs]))
    assert s[0, 1] == 1.0
    assert s[0, 2] < 0.7
    assert np.isclose(s[0, 3], rg.W_STRUCT + (1 - rg.W_STRUCT) * 0.5)  # same structure, half the depth
    assert np.allclose(s, s.T)


def test_groups_recover_three_kinds_ordered_thin_to_deep():
    g = rg.group_profiles(_spots(jitter=0.02))
    assert [x["n"] for x in g["groups"]] == [6, 6, 6]
    kinds = [{sid.split("-")[0] for sid, (num, _fit) in g["spot"].items() if num == x["id"]} for x in g["groups"]]
    assert kinds == [{"weak"}, {"wet"}, {"strong"}]  # 60, 70 and 160 cm: thinnest first
    assert [x["id"] for x in g["groups"]] == [1, 2, 3]
    assert g["groups"][0]["name"].endswith("mostly facets and depth hoar")
    assert g["groups"][2]["name"].startswith("Deep, mostly settled snow")
    assert all(x["typical"] in g["spot"] and g["spot"][x["typical"]][1] == 100 for x in g["groups"])
    assert g["silhouette"] > 0.5


def test_thin_cover_is_left_out_and_too_few_spots_give_no_groups():
    sp = _spots() | {"bare-0": [[3, "PP"]], "bare-1": []}
    g = rg.group_profiles(sp)
    assert g["bare"] == ["bare-0", "bare-1"] and "bare-0" not in g["spot"]
    assert rg.group_profiles({"a": WEAK, "b": STRONG}) is None


def test_live_groups_use_nowcast_profile_keep_group_count_and_skip_stations():
    recs = []
    for sid, layers in _spots(jitter=0.02).items():
        recs.append({"id": sid, "kind": "tour", "nowcast_end": "2026-12-21T13",
                     "profiles": {"2026-12-20": STRONG, "2026-12-21T13": layers},
                     "forecast": {"+24h": {"layers": layers + [[8, "PP"]]}}})
    recs.append({"id": "station-x", "kind": "station", "nowcast_end": "2026-12-21T13",
                 "profiles": {"2026-12-21T13": WET}, "forecast": {}})
    g = rg.live_groups(recs)
    assert g["format"] == rg.FORMAT and "not an avalanche forecast" in g["label"]
    assert set(g["times"]) == {"now", "+24h"}
    assert "station-x" not in g["times"]["now"]["spot"]
    assert len(g["times"]["now"]["groups"]) == len(g["times"]["+24h"]["groups"]) == 3
    assert rg.live_groups([])["times"] == {}


def test_past_groups_file_reads_weekly_profiles(tmp_path):
    spots = {sid: {"winters": {"2021-22": {"profiles": {"2021-11-08": layers, "2021-11-10": STRONG}}}}
             for sid, layers in _spots().items()}
    d = tmp_path / "spots" / "v"
    d.mkdir(parents=True)
    (d / "a.json.gz").write_bytes(gzip.compress(json.dumps({"spots": spots}).encode()))
    name = rg.past_groups_file(tmp_path, "v")
    blob = json.loads(gzip.decompress((tmp_path / name).read_bytes()))
    assert list(blob["winters"]["2021-22"]) == ["7"]  # 8 November = day 7; the mid-week profile is skipped
    assert len(blob["winters"]["2021-22"]["7"]["groups"]) == 3
    assert rg.past_groups_file(tmp_path, "missing") is None
