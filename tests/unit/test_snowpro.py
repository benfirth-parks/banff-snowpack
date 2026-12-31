"""SnowPro parsers: layer convention verified against a matching printout (BS 05 12 27)."""

from __future__ import annotations

from pathlib import Path

from snowagent.obs.caaml_write import to_caaml, with_sheet_details
from snowagent.obs.snowpro import _size, grain_1990, parse_snowpro, sheet_details

V21 = """[SNOWPROFILE: version]
2.1
[prf_desc,area_cd,prf_dt,prf_tm,tech_id,elevation,units,loc_lat,loc_lon,aspect,incline,prf_no,prf_typ,surf_rgh,foot_pen,ski_pen,wind_spd,wind_dir,sky_cond,ram_ttl,prcp_typ,prcp_rt,air_temp,height,lvl_ind]
"Test Site"
.
98-03-31
12:30
"XX"
2275
M
.
NA
0
98110
Full
a
20
.
2
5
4
.
0
0
5.0
40
0
[TEMPERATURES:no]
2
[temp_hgt,temp]
0,-0.1
40,-3.0
[SURFACE:grain_sf1,grain_sf2,grain_sfs,surf_water,surf_com,bottom_pit]
2
.
1.0
1,""
0
[LAYERS:no]
3
[layer_hgt,water_cnt,grain_fm1,grain_rm1,grain_fm2,grain_rm2,size,hand_hrd,density,dens_est,comments,position]
015, ,5 , ,  , ,3 - 4  ,2,320, ," rounded",1
016, ,9e, ,  , ,       ,4,   , ,"",1
040, ,2 , ,3 , ,0.5    ,1,200, ,"",1
[SHEARS:no]
1
[shr_hgt,shr_test,shr_rslt,comment]
016,O, ,"CTM on crust"
"""

V3 = """[File]
Release=3.0
[Id]
Location=Plot
Date=
Time=09:10
Altitude=2030
AltUnits=Metres
Slope=0
[Surface]
PackHeight=63
[CrystalLLayers]
BottomOfPit=0
Count=4
[CrystalLayerHeight]
1=-1
2=11
3=53
4=63
[CrystalLayerWaterContent]
1=Dry
2=Dry
3=Dry
4=Dry
[CrystalLayerGrainForm1]
1=1f
2=4
3=2
4=1
[CrystalLayerGrainForm2]
2=5
[CrystalLayerGrainDiameter1]
2=2-3
[CrystalLayerHandHardness]
1=N/A
2=1F+
3=4F
4=4F-
[CrystalLayerDensity]
2=280
3=0
4=100
"""


def test_v21_layers_bottom_up_top_heights(tmp_path):
    p = tmp_path / "TT980331.PRO"
    p.write_text(V21)
    o = parse_snowpro(p, "Etc/GMT+7")
    assert o["obs_time_utc"] == "1998-03-31T19:30:00+00:00" and o["hs_cm"] == 40
    got = [(ly["top_cm"], ly["bottom_cm"], ly["grain_form"], ly["hardness"]) for ly in o["layers"]]
    # SnowPro 2.1 hardness is a 0-based index (0 = F ... 5 = I): 1 -> 4F, 4 -> K, 2 -> 1F
    assert got == [(40, 16, "DF", "4F"), (16, 15, "MFcr", "K"), (15, 0, "DH", "1F")]
    assert o["layers"][0]["grain_form_2"] == "RG" and o["provenance"]["confidence"] == "exact"
    assert o["tests"][0]["height_cm"] == 16 and o["temperatures"][-1] == {"height_cm": 40, "t_c": -3.0}


def test_v3_surface_entry_dropped_and_missing_date_flagged(tmp_path):
    p = tmp_path / "BS 05 12 27.PRO"
    p.write_text(V3)
    o = parse_snowpro(p, "Etc/GMT+7")
    got = [(ly["top_cm"], ly["bottom_cm"], ly["grain_form"], ly["hardness"], ly["density_kg_m3"]) for ly in o["layers"]]
    assert got == [(63, 53, "PP", "4F-", 100), (53, 11, "DF", "4F", None), (11, 0, "FC", "1F+", 280)]
    assert o["obs_time_utc"] is None and "no_observation_date" in o["flags"]


def test_1990_code_mapping():
    assert grain_1990("4c") == ("FCxr", None) and grain_1990("9e") == ("MFcr", None)
    assert [grain_1990(c)[0] for c in ("4b", "5b", "5c")] == ["FCsf", "DHch", "DHla"]
    assert grain_1990("7") == ("SH", None) and grain_1990("PPgp") == ("PPgp", None)
    code, note = grain_1990("9")
    assert code is None and "crust_class_unspecified" in note


def test_real_archive_parses_if_present():
    root = Path(__file__).resolve().parents[2] / "profiles"
    files = [f for f in root.rglob("*") if f.suffix.lower() in (".pro", ".prx")] if root.exists() else []
    if not files:
        import pytest

        pytest.skip("no SnowPro files in checkout")
    for f in files[:60]:
        o = parse_snowpro(f, "Etc/GMT+7")
        for a, b in zip(o["layers"], o["layers"][1:], strict=False):
            assert a["bottom_cm"] == b["top_cm"] and a["top_cm"] > a["bottom_cm"]


def test_locale_dependent_dates_resolved_only_by_independent_hint():
    from snowagent.obs.snowpro import _date_numeric

    assert _date_numeric("23/03/2000", None) == ("2000-03-23", [])  # only one valid order
    assert _date_numeric("12-Dec-06", None)[0] is None  # month names are parsed elsewhere, never here
    d, f = _date_numeric("11/09/2004", None)
    assert d is None and f[0].startswith("date_ambiguous:11/09/2004")
    assert _date_numeric("11/09/2004", "2004-11-09") == ("2004-11-09", ["date_order_resolved_by_filename:11/09/2004"])
    assert _date_numeric("04/03/15", "2004-03-15")[0] == "2004-03-15"  # YY/MM/DD reading
    d, f = _date_numeric("3/8/01", "2001-03-07")
    assert d == "2001-03-08" and f[0].startswith("date_order_resolved_by_nearest_filename_date")
    assert _date_numeric("3/8/01", "2001-05-01")[0] is None  # no reading near the hint


def test_v3_month_name_date(tmp_path):
    f = tmp_path / "x.pro"
    f.write_text("[Id]\nDate=12-Dec-06\nTime=1230\n[Surface]\nPackHeight=50\n[CrystalLLayers]\nCount=0\n")
    r = parse_snowpro(f, "Etc/GMT+7")
    assert r["obs_time_utc"] == "2006-12-12T19:30:00+00:00"


def test_v21_hardness_zero_is_fist(tmp_path):
    p = tmp_path / "TT980331.PRO"
    p.write_text(V21.replace("040, ,2 , ,3 , ,0.5    ,1,200", "040, ,2 , ,3 , ,0.5    ,0,110"))
    o = parse_snowpro(p, "Etc/GMT+7")
    assert o["layers"][0]["hardness"] == "F" and o["layers"][0]["hardness_index"] == 1


def test_v3_time_kept_when_the_file_has_no_date(tmp_path):
    p = tmp_path / "BS 05 12 27.PRO"
    p.write_text(V3)
    o = parse_snowpro(p, "Etc/GMT+7")
    assert o["time_local_without_date"] == "09:10"


PLUS_TOPDOWN = """<?xml version="1.0"?>
<caamlObservations><SnowprofileObservationType>
<dateTimeObs timeZone="Mountain Standard Time">2012-03-16T11:00:00</dateTimeObs>
<bottomOfPitHeight units="cm">0</bottomOfPitHeight>
<profileDepth units="cm">150</profileDepth>
<layerProfile depthMeasDir="TopDown">
<layer depthTop="150" depthBottom="150"><grains><grainType1>PP</grainType1></grains><hardness>unknown</hardness></layer>
<layer depthTop="150" depthBottom="141"><grains><grainType1>PP</grainType1></grains><hardness>F</hardness></layer>
<layer depthTop="141" depthBottom="60"><grains><grainType1>RG</grainType1></grains><hardness>P</hardness></layer>
<layer depthTop="60" depthBottom="0"><grains><grainType1>FC</grainType1></grains><hardness>1F</hardness></layer>
</layerProfile>
<tempProfile depthMeasDir="TopDown"><snowTemp depth="10">-6.2</snowTemp><snowTemp depth="140">-2.7</snowTemp></tempProfile>
<tests depthMeasDir="TopDown"><compression><failurePlain depth="90"><testScore>CTM</testScore><numTaps>14</numTaps>
</failurePlain></compression></tests>
</SnowprofileObservationType></caamlObservations>
"""


def test_plus_topdown_file_layers_reordered_and_depths_converted(tmp_path):
    p = tmp_path / "Vermillion March 16, 2012.prx"
    p.write_text(PLUS_TOPDOWN)
    o = parse_snowpro(p, "Etc/GMT+7")
    got = [(ly["top_cm"], ly["bottom_cm"], ly["grain_form"], ly["hardness"]) for ly in o["layers"]]
    assert got == [(150, 141, "PP", "F"), (141, 60, "RG", "P"), (60, 0, "FC", "1F")]
    assert o["temperatures"] == [{"height_cm": 140, "t_c": -6.2}, {"height_cm": 10, "t_c": -2.7}]
    assert o["tests"][0]["height_cm"] == 60
    assert "snowpro_plus_topdown_layers_reordered_temps_tests_from_depths" in o["flags"]


def test_bare_class_9_marked_crust_unspecified(tmp_path):
    p = tmp_path / "TT980331.PRO"
    p.write_text(V21.replace("016, ,9e,", "016, ,9 ,"))
    o = parse_snowpro(p, "Etc/GMT+7")
    crust = o["layers"][1]
    assert crust["grain_form"] is None and crust["crust_unspecified"] is True
    assert "crust_unspecified" not in o["layers"][0]


V3_DOWN = """[File]
Release=3.0
[Id]
Date=2009-03-05
Time=09:53
[Surface]
PackHeight=137
LayerDown=1
[SnowHeight]
1=0
2=110
[SnowTemp]
1=-8.0
2=-0.4
[CrystalLLayers]
BottomOfPit=140
Count=4
[CrystalLayerHeight]
1=-1
2=19
3=20
4=92
[CrystalLayerGrainForm1]
1=2a
2=2a
3=9e
4=4a
[CrystalLayerGrainDiameter1]
2=.5
4=.25-1
[CrystalLayerHandHardness]
1=N/A
2=F
3=1F
4=P
[ShearLayerHeight]
1=52
[ShearLayerType]
1=Compression
"""


def test_v3_layerdown_file_read_from_the_surface(tmp_path):
    """ADR-775: LayerDown=1 gives each layer's bottom as a depth; the part below the last layer was not dug."""
    p = tmp_path / "PSP090305.pro"
    p.write_text(V3_DOWN)
    o = parse_snowpro(p, "Etc/GMT+7")
    got = [(ly["top_cm"], ly["bottom_cm"], ly["grain_form"], ly["hardness"]) for ly in o["layers"]]
    assert got == [(137, 118, "DFdc", "F"), (118, 117, "MFcr", "1F"), (117, 45, "FCso", "P")]
    assert o["temperatures"] == [{"height_cm": 137, "t_c": -8.0}, {"height_cm": 27, "t_c": -0.4}]
    assert o["tests"][0]["height_cm"] == 85 and "snowpro_3_layerdown_heights_from_depths" in o["flags"]


def test_v3_layerdown_without_snow_depth_places_nothing(tmp_path):
    p = tmp_path / "x.pro"
    p.write_text(V3_DOWN.replace("PackHeight=137\n", ""))
    o = parse_snowpro(p, "Etc/GMT+7")
    assert o["layers"] == [] and o["temperatures"] == [] and o["tests"][0]["height_cm"] is None


def test_grain_size_without_a_leading_zero():
    assert _size(".5") == [0.5] and _size(".25-1") == [0.25, 1.0]
    assert _size("0.5-1.5") == [0.5, 1.5] and _size("2-3") == [2.0, 3.0] and _size("") is None


def exported(path, text, name="Simpson"):
    """(record, record completed from the file, CAAML text) of a pit in ``path``."""
    path.write_text(text)
    o = parse_snowpro(path, "Etc/GMT+7") | {"profile_id": "x", "site_key": name}
    o["obs_time_utc"] = o["obs_time_utc"] or "2005-12-27T19:00:00+00:00"
    full, head = with_sheet_details(o)
    return o, full, to_caaml(full, "Etc/GMT+7", {"header": head}).decode()


def test_v21_sheet_reaches_the_caaml_file(tmp_path):
    text = V21.replace("\nNA\n0\n", "\nSW\n25\n").replace("015, ,", "015,0,").replace("016, ,9e", "016,1,9e")
    text = text.replace('016,O, ,"CTM on crust"', '016,R,4,"on crust"\n010,R,7,"none"').replace("no]\n1\n[shr", "no]\n2\n[shr")
    o, full, doc = exported(tmp_path / "a.PRO", text)
    assert o["aspect"] is None and "sheet_details" not in o  # the observed record is as it was
    assert (full["aspect"], full["slope_deg"]) == ("SW", 25)
    assert [ly["moisture"] for ly in full["layers"]] == [None, "M", "D"]
    for part in ('airTempPres uom="degC">5<', 'penetrationFoot uom="cm">20<', "precipTI>Nil<", "surface grains: DF 1 mm",
                 "sky code 4 (probably overcast)", "wind speed code 2 (probably light)",
                 "wind direction code 5 (probably S)", "testScore>RB4<", "<caaml:noFailure"):
        assert part in doc, part
    assert "skyCond" not in doc and "windDir" not in doc  # inferred codes never fill a field


def test_v21_file_with_another_field_count_is_not_read_by_position(tmp_path):
    p = tmp_path / "a.PRO"
    p.write_text(V21.replace("\nFull\n", "\n"))
    assert "air_temp_c" not in sheet_details(p)


def test_v3_sheet_reaches_the_caaml_file(tmp_path):
    text = V3.replace("Slope=0", "Slope=0\nAspect=5").replace("PackHeight=63", "PackHeight=63\nAirTemp=-4\nRoughness=Smooth")
    text += ("[CrystalLayerGrainDiameter2]\n2=1-2\n[Penetration]\nSki=10\nFoot=30\n[Wind]\nSpeed=Light\nDirection=South West\n"
             "[Sky]\nCondition=Obscure\n[Precip]\nType=Snow\nRate=Very Light\n")
    _, full, doc = exported(tmp_path / "a.PRO", text)
    assert full["layers"][-1]["grain_size_2_mm"] == [1, 2] and full["aspect"] is None
    for part in ("menu entry 5 in the file, probably SW", "skyCond>X<", "precipTI>-SN<", "position>SW<",
                 "surfRoughness>rsm<", "surface grains: PPgp", 'penetrationSki uom="cm">10<', "second grain size 1-2 mm"):
        assert part in doc, part


def test_plus_place_rime_and_pit_bottom(tmp_path):
    text = PLUS_TOPDOWN.replace("<grainType1>", '<grainType1 rimed="true">').replace(
        "<SnowprofileObservationType>", '<SnowprofileObservationType location="Crowfoot Glades"><site>Enter Title 1 here'
        ":Enter Title 2 here</site><precipType>NIL</precipType><skyCond><sky>-OVC</sky></skyCond>").replace(
        'depthTop="60" depthBottom="0"', 'depthTop="60" depthBottom="47"')
    o, full, doc = exported(tmp_path / "a.prx", text)
    assert o["layers"][-1]["bottom_cm"] == 0 and full["layers"][-1]["bottom_cm"] == 47
    assert o["layers"][0]["comment"] == "rimed" and full["layers"][0]["comment"] is None
    assert "<caaml:name>Crowfoot Glades<" in doc and "Enter Title" not in doc and "every layer as rimed" in doc
    assert "skyCond>OVC<" in doc and "Nothing recorded below 47 cm" in doc
    (tmp_path / "a.prx").write_text(text + " ")  # not the file the record was read from
    assert with_sheet_details(o) == (o, {})


def test_v21_level_indicator_1_means_depths_from_the_surface(tmp_path):
    p = tmp_path / "AC990304.PRO"
    p.write_text(V21.replace("\n40\n0\n[TEMP", "\n100\n1\n[TEMP"))
    o = parse_snowpro(p, "Etc/GMT+7")
    got = [(ly["top_cm"], ly["bottom_cm"], ly["grain_form"]) for ly in o["layers"]]
    assert got == [(100, 85, "DH"), (85, 84, "MFcr"), (84, 60, "DF")]
    assert o["temperatures"] == [{"height_cm": 100, "t_c": -0.1}, {"height_cm": 60, "t_c": -3.0}]
    assert o["tests"][0]["height_cm"] == 84 and "snowpro_2_level_indicator_heights_from_depths" in o["flags"]
