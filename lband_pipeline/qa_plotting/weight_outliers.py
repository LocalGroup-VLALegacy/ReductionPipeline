"""
Severe outliers in the visibility weights of the calibrated MS, as a QA product.

Ported from lglbs_hi_scripts fir_imaging/final_staging_pipeline/find_weight_outliers.py, for review
rather than repair: nothing is flagged here. Per SPW, one channel of WEIGHT_SPECTRUM (or WEIGHT)
is read, the maximum over polarizations taken per row, and

  - infinite weights, and
  - finite weights above median + `threshold_sigma` x scaled MAD

are collected per scan. Within a scan, a *hub* antenna is one whose outlier baselines reach at
least `hub_threshold` of the other antennas present: the likely cause. The suggested flag commands
(one per scan, hub antenna and SPW; the same commands the original script applied) are written for
a reviewer to accept, together with a JSON summary that the QA review reads:

    products/weight_outliers.json
    products/weight_outliers_flagcmds.txt   (only when there are hub antennas)

`find_weight_outliers` is plain numpy (testable without CASA); `make_weight_outlier_summary` reads
the MS with casatools.
"""

import json
import os

import numpy as np

DEFAULTS = {"target_chan": 1, "threshold_sigma": 100.0, "hub_threshold": 0.9}


def scan_antenna_dict(mask, scans, ant1_names, ant2_names, hub_threshold=0.9):
    """{scan: {'all': [...], 'hub': [...], 'hub_fractions': {...}, 'n_rows': N}} for the rows in mask.

    'all'           every antenna on an outlier baseline in the scan.
    'hub'           antennas whose distinct outlier partners are >= hub_threshold of the other
                    antennas present in the scan (all rows of the scan, not only the outliers).
    'hub_fractions' {antenna: fraction} for every antenna in 'all'.
    """
    scans = np.asarray(scans)
    present = {}
    for s, a, b in zip(scans, ant1_names, ant2_names):
        present.setdefault(int(s), set()).update((a, b))
    outlier_bls = {}
    for i in np.where(np.asarray(mask))[0]:
        outlier_bls.setdefault(int(scans[i]), []).append((ant1_names[i], ant2_names[i]))
    result = {}
    for scan, bls in sorted(outlier_bls.items()):
        partners = {}
        for a, b in bls:
            partners.setdefault(a, set()).add(b)
            partners.setdefault(b, set()).add(a)
        n_other = max(len(present[scan]) - 1, 1)
        fractions = {ant: round(len(p) / n_other, 4) for ant, p in partners.items()}
        result[scan] = {"all": sorted(partners), "hub": sorted(a for a, f in fractions.items() if f >= hub_threshold),
                        "hub_fractions": dict(sorted(fractions.items())), "n_rows": len(bls)}
    return result


def find_weight_outliers(w, scans, ant1_names, ant2_names, threshold_sigma=100.0, hub_threshold=0.9):
    """Outlier summary for one SPW. `w`: one weight per row (max over polarizations)."""
    w = np.asarray(w, dtype=float)
    inf_mask = np.isinf(w)
    finite = w[np.isfinite(w)]
    if finite.size:
        med = float(np.median(finite))
        robust_std = float(1.4826 * np.median(np.abs(finite - med)))
    else:
        med, robust_std = float("nan"), float("nan")
    upper = med + threshold_sigma * robust_std
    outlier_mask = np.isfinite(w) & (w > upper)
    out = {"n_rows": int(w.size), "n_nan": int(np.isnan(w).sum()), "median": med, "scaled_mad": robust_std,
           "threshold": upper, "threshold_sigma": threshold_sigma, "hub_threshold": hub_threshold,
           "n_inf": int(inf_mask.sum()), "n_outliers": int(outlier_mask.sum()),
           "max_finite": float(finite.max()) if finite.size else None,
           "inf_weights": scan_antenna_dict(inf_mask, scans, ant1_names, ant2_names, hub_threshold),
           "finite_outliers": scan_antenna_dict(outlier_mask, scans, ant1_names, ant2_names, hub_threshold)}
    if outlier_mask.any():
        idx = np.where(outlier_mask)[0]
        idx = idx[np.argsort(w[idx])[::-1][:20]]
        out["top_outliers"] = [{"weight": float(w[i]), "scan": int(scans[i]), "baseline": f"{ant1_names[i]}&{ant2_names[i]}"}
                               for i in idx]
    return out


def flag_commands(summary_by_spw):
    """flagdata mode='list' lines: one per (category, scan, hub antenna, SPW), as the original script."""
    lines = []
    for spw, s in sorted(summary_by_spw.items(), key=lambda kv: int(kv[0])):
        for category, label in (("inf_weights", "inf"), ("finite_outliers", "outlier")):
            for scan, info in sorted(s[category].items(), key=lambda kv: int(kv[0])):
                for hub in info["hub"]:
                    lines.append(f"# {label} weights: spw {spw}, scan {scan}, hub antenna {hub}")
                    lines.append(f"mode='manual' scan='{scan}' antenna='{hub}' spw='{spw}' "
                                 f"reason='weight_outlier_{label}'")
    return lines


def make_weight_outlier_summary(myvis, products_folder="products", target_chan=1, threshold_sigma=100.0,
                                hub_threshold=0.9):
    """Read one channel of the weights of every SPW of `myvis`; write the JSON summary (and the
    suggested flag commands) into products_folder. Applies no flags. Returns the summary dict."""
    from casatools import logsink, table

    casalog = logsink()
    tb = table()

    tb.open(os.path.join(myvis, "ANTENNA"))
    ant_names = list(tb.getcol("NAME"))
    tb.close()
    tb.open(os.path.join(myvis, "DATA_DESCRIPTION"))
    spw_ids = [int(x) for x in tb.getcol("SPECTRAL_WINDOW_ID")]
    tb.close()
    tb.open(os.path.join(myvis, "SPECTRAL_WINDOW"))
    nchans = [int(x) for x in tb.getcol("NUM_CHAN")]
    tb.close()
    tb.open(myvis)
    use_ws = "WEIGHT_SPECTRUM" in tb.colnames()
    tb.close()

    summary = {}
    for ddid, spw in enumerate(spw_ids):
        tb.open(myvis)
        sub = tb.query(f"DATA_DESC_ID == {ddid}")
        try:
            if sub.nrows() == 0:
                continue
            ant1 = sub.getcol("ANTENNA1")
            ant2 = sub.getcol("ANTENNA2")
            scans = sub.getcol("SCAN_NUMBER")
            if use_ws:
                chan = min(target_chan, nchans[spw] - 1)
                ws = sub.getcolslice("WEIGHT_SPECTRUM", blc=[0, chan], trc=[-1, chan])
                w = ws[:, 0, :].max(axis=0)
            else:
                w = sub.getcol("WEIGHT").max(axis=0)
        finally:
            sub.close()
            tb.close()
        a1 = [ant_names[i] for i in ant1]
        a2 = [ant_names[i] for i in ant2]
        res = find_weight_outliers(w, scans, a1, a2, threshold_sigma=threshold_sigma, hub_threshold=hub_threshold)
        res["column"] = "WEIGHT_SPECTRUM" if use_ws else "WEIGHT"
        summary[str(spw)] = res
        casalog.post(f"weight outliers spw {spw}: {res['n_inf']} inf, {res['n_outliers']} finite outliers "
                     f"of {res['n_rows']} rows (median {res['median']:.4g}, threshold {res['threshold']:.4g})")

    out = {"vis": os.path.basename(myvis.rstrip("/")), "target_chan": target_chan,
           "threshold_sigma": threshold_sigma, "hub_threshold": hub_threshold, "spws": summary}
    os.makedirs(products_folder, exist_ok=True)
    with open(os.path.join(products_folder, "weight_outliers.json"), "w") as f:
        json.dump(out, f, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    lines = flag_commands(summary)
    if lines:
        with open(os.path.join(products_folder, "weight_outliers_flagcmds.txt"), "w") as f:
            f.write("# Suggested by the weight-outlier QA check; NOT applied.\n" + "\n".join(lines) + "\n")
    return out
