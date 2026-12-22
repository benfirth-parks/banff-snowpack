"""ADR-307: the Tak Falls (Yoho) test site labs extend Banff's and differ only in moving Bosworth's values."""
from pathlib import Path

import yaml

from snowagent.lab.agents.column import plot_snow_mult
from snowagent.lab.settings import load_lab_config
from snowagent.lab.training.area_check import AREAS


def test_tak_labs_extend_banff_and_differ_only_in_the_height_move():
    assert {"tak", "tak_asis"} <= set(AREAS)
    a = load_lab_config(Path("config/lab_tak.yaml"))
    b = load_lab_config(Path("config/lab_tak_asis.yaml"))
    banff = load_lab_config(Path("config/lab.yaml"))
    assert [s.value for s in a.sites] == ["TAK"] == [s.value for s in b.sites]
    assert a.scoring_weights == banff.scoring_weights == b.scoring_weights
    pa, pb = (yaml.safe_load(Path("config", c).read_text()) for c in ("tak_falls.yaml", "tak_falls_asis.yaml"))
    assert pa["lab_move_to_plot_height"] is True and pb["lab_move_to_plot_height"] is False
    assert pa["plots"] == pb["plots"]
    plot = pa["plots"]["tak_falls"]
    # nothing calibrated to the site: no gauge, factors 1.0
    assert plot["psum"] == [] and plot["psum_factor"] == 1.0 and plot["era5_psum_factor"] == 1.0


def test_tak_takes_bow_snowfall_gene():
    assert plot_snow_mult({"col_precip_mult_bow": 1.1}, "TAK") == 1.1
