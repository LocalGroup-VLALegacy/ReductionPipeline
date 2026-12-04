'''
Per-target SPW bookkeeping. Pure Python: runs without CASA.
'''

import pytest

from lband_pipeline.spw_targets import (match_galaxy, target_field_spws,
                                        label_line_spws, check_target_spws,
                                        check_calibrator_coverage,
                                        lines_without_rrls)

LINES = {"HI": 1.420405752, "OH1720": 1.72053, "H156a": 1.71567248}
VSYS = {"NGC1068": 1137., "NGC2283": 841.}
VRANGE = {"NGC1068": {"HI": [[1500., 800.]]}, "NGC2283": {"HI": [[1100., 600.]]}}


def rest2obs(rest_ghz, vsys_kms):
    return rest_ghz * (1 - vsys_kms / 299792.458)


# Layout of 26A-247 eb51114640: HI / OH windows per setup, continuum shared.
EDGES = {0: (1.41110e9, 1.41909e9),
         3: (1.70951e9, 1.71750e9),
         12: (1.41240e9, 1.42040e9),
         15: (1.70942e9, 1.71741e9)}

TWO_SETUPS = {"NGC1068": {0, 3, 4}, "NGC2283": {12, 15, 4}}


def make_spw_dict(labels):
    spw_dict = {spwid: {'label': label} for spwid, label in labels.items()}
    spw_dict[4] = {'label': 'continuum_B0'}
    return spw_dict


def labels_for(field_spws, edges=EDGES, vsys=VSYS, log=lambda msg: None):
    return label_line_spws(edges, field_spws, vsys, LINES, rest2obs, log=log)


def check(spw_dict, field_spws, edges=EDGES, log=lambda msg: None):
    check_target_spws(spw_dict, field_spws, edges, VSYS, VRANGE, LINES['HI'],
                      rest2obs, log=log)


def test_match_galaxy():
    assert match_galaxy("NGC1068_mosaic1", VSYS) == "NGC1068"
    assert match_galaxy("3C48", VSYS) is None


def test_lines_without_rrls():
    assert lines_without_rrls("HI-H166a") == ["HI"]
    assert lines_without_rrls("OH1665-OH1667") == ["OH1665", "OH1667"]
    assert lines_without_rrls("H156a") == []
    assert lines_without_rrls("continuum_B0") == ["continuum_B0"]


def test_target_field_spws_unions_every_target_scan():

    class FakeMSMD:
        def fieldnames(self):
            return ["3C48", "NGC1068", "NGC2283"]

        def scansforintent(self, intent):
            return [7, 9, 21]

        def fieldsforscan(self, scan):
            return [{7: 1, 9: 1, 21: 2}[scan]]

        def spwsforscan(self, scan):
            return {7: [0, 4], 9: [3, 4], 21: [12, 15, 4]}[scan]

    assert target_field_spws(FakeMSMD()) == TWO_SETUPS


def test_two_setups_labelled_and_checked():

    labels = labels_for(TWO_SETUPS)

    assert labels[0] == "HI"
    assert labels[12] == "HI"
    assert labels[3].startswith("OH1720")
    assert labels[15].startswith("OH1720")

    check(make_spw_dict(labels), TWO_SETUPS)


def test_single_setup():

    field_spws = {"NGC1068": {0, 3, 4}}
    edges = {0: EDGES[0], 3: EDGES[3]}

    labels = labels_for(field_spws, edges=edges)

    assert sorted(labels) == [0, 3]
    check(make_spw_dict(labels), field_spws, edges=edges)


def test_label_uses_velocity_of_observing_target():

    # H156a falls in this window at 841 km/s but not at 1137 km/s.
    rest = {"H156a": LINES["H156a"]}
    freq = rest2obs(rest["H156a"], 841.) * 1e9
    edges = {15: (freq - 1e5, freq + 1e5)}

    assert label_line_spws(edges, {"NGC2283": {15}}, VSYS, rest, rest2obs) == {15: "H156a"}
    assert label_line_spws(edges, {"NGC1068": {15}}, VSYS, rest, rest2obs) == {}

    messages = []
    shared = label_line_spws(edges, {"NGC1068": {15}, "NGC2283": {15}}, VSYS,
                             rest, rest2obs, log=messages.append)

    assert shared == {15: "H156a"}
    assert any("different lines" in msg for msg in messages)


def test_target_without_hi_spw_fails():

    field_spws = {"NGC1068": {0, 3, 4}, "NGC2283": {15, 4}}

    spw_dict = make_spw_dict(labels_for(field_spws))

    with pytest.raises(ValueError, match="NGC2283"):
        check(spw_dict, field_spws)


def test_partial_velocity_coverage_warns():

    # Covers HI at vsys, but only a small part of the velocity range.
    freq = rest2obs(LINES["HI"], VSYS["NGC1068"]) * 1e9
    edges = {0: (freq - 1e5, freq + 1e5)}
    field_spws = {"NGC1068": {0}}

    messages = []
    check({0: {'label': "HI"}}, field_spws, edges=edges, log=messages.append)

    assert any("partly" in msg for msg in messages)


def test_unmatched_field_warns_and_keeps_spws():

    field_spws = {"setupscan": {12, 4}, "NGC1068": {0, 4}}

    messages = []
    labels = labels_for(field_spws, log=messages.append)

    assert labels[12] == "HI"
    assert any("setupscan" in msg for msg in messages)
    check(make_spw_dict(labels), field_spws)


def test_no_matched_field_fails():

    with pytest.raises(ValueError, match="Cannot identify"):
        labels_for({"setupscan": {0}})


def test_calibrator_coverage():

    spw_dict = make_spw_dict(labels_for(TWO_SETUPS))

    scans = [("CALIBRATE_FLUX#UNSPECIFIED CALIBRATE_BANDPASS#UNSPECIFIED", {0, 3, 4}),
             ("CALIBRATE_FLUX#UNSPECIFIED CALIBRATE_BANDPASS#UNSPECIFIED", {12, 15, 4}),
             ("CALIBRATE_PHASE#UNSPECIFIED CALIBRATE_AMPLI#UNSPECIFIED", {0, 3, 4}),
             ("CALIBRATE_PHASE#UNSPECIFIED CALIBRATE_AMPLI#UNSPECIFIED", {12, 15, 4})]

    check_calibrator_coverage(spw_dict, TWO_SETUPS, scans)

    with pytest.raises(ValueError, match="NGC2283 SPW 12: no phase"):
        check_calibrator_coverage(spw_dict, TWO_SETUPS, scans[:3])
