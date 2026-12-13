"""Pure-numpy tests of the weight-outlier QA check (no CASA needed: the module is loaded by path,
so the casatools imports in lband_pipeline.qa_plotting are not triggered)."""
import importlib.util
import os

import numpy as np

_path = os.path.join(os.path.dirname(__file__), "..", "qa_plotting", "weight_outliers.py")
_spec = importlib.util.spec_from_file_location("weight_outliers", _path)
wo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wo)


def _array(n_ant=6, scans=(1, 2, 3)):
    names = [f"ea{i:02d}" for i in range(1, n_ant + 1)]
    a1, a2, sc = [], [], []
    for s in scans:
        for i in range(n_ant):
            for j in range(i + 1, n_ant):
                a1.append(names[i]); a2.append(names[j]); sc.append(s)
    rng = np.random.default_rng(0)
    w = rng.normal(10.0, 0.5, len(sc))
    return w, np.array(sc), a1, a2


def test_no_outliers_in_clean_weights():
    w, sc, a1, a2 = _array()
    r = wo.find_weight_outliers(w, sc, a1, a2)
    assert r["n_inf"] == 0 and r["n_outliers"] == 0
    assert r["inf_weights"] == {} and r["finite_outliers"] == {}


def test_hub_antenna_found_for_scan():
    w, sc, a1, a2 = _array()
    hub = [(i) for i in range(len(w)) if sc[i] == 2 and "ea03" in (a1[i], a2[i])]
    w[hub] = 1e6                                      # every baseline of ea03 in scan 2
    w[[i for i in range(len(w)) if sc[i] == 3][0]] = np.inf
    r = wo.find_weight_outliers(w, sc, a1, a2)
    assert r["n_outliers"] == 5 and r["n_inf"] == 1
    assert r["finite_outliers"][2]["hub"] == ["ea03"]
    assert r["finite_outliers"][2]["hub_fractions"]["ea03"] == 1.0
    # a single infinite baseline touches 1 of 5 partners: not a hub
    assert r["inf_weights"][3]["hub"] == []
    lines = wo.flag_commands({"7": r})
    assert lines[-1].startswith("mode='manual' scan='2' antenna='ea03' spw='7'")
