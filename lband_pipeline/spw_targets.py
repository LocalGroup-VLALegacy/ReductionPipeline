'''
Per-target SPW bookkeeping, shared by the SDM and MS readers.

A track can hold more than one science target, and the targets need not share a
correlator setup: each may have its own line SPWs (with the continuum SPWs in
common). Everything here therefore works from a ``{target field: set of SPW
ids}`` mapping, never from a single "first" target.

No CASA imports, so this can be tested outside CASA. Line rest frequencies and
the velocity-to-frequency conversion are passed in by the caller.
'''

import re


def lines_without_rrls(label):
    '''
    The parts of an SPW label that are not radio recombination lines (e.g.
    "HI-H166a" -> ["HI"]). RRLs often sit near an SPW edge, where the TOPO (SDM)
    and LSRK (MS) frequencies can disagree on whether they are in the window.
    '''

    return [part for part in label.split("-") if not re.fullmatch(r"H\d+a", part)]


def match_galaxy(field, galaxies):
    '''
    Return the first configured galaxy whose name is contained in `field`,
    or None. The same convention as `target_setup.identify_targets`.
    '''

    for gal in galaxies:
        if gal in field:
            return gal

    return None


def target_field_spws(msmd):
    '''
    Return {field name: set of SPW ids} for the TARGET scans of an MS.

    Parameters
    ----------
    msmd : msmetadata tool (or `ms.metadata()`)
        Already open on the MS.
    '''

    fieldnames = msmd.fieldnames()

    field_spws = {}

    for scan in msmd.scansforintent("*TARGET*"):

        spws = set(int(spwid) for spwid in msmd.spwsforscan(scan))

        for field_num in msmd.fieldsforscan(scan):
            field_spws.setdefault(str(fieldnames[field_num]), set()).update(spws)

    return field_spws


def match_lines(freq_min_hz, freq_max_hz, vsys_kms, linerest_ghz, rest2obs):
    '''
    Names of the lines that fall within [freq_min_hz, freq_max_hz] for a source
    at `vsys_kms`, in the order of `linerest_ghz`.
    '''

    matches = []

    for line in linerest_ghz:

        obs_freq = rest2obs(linerest_ghz[line], vsys_kms) * 1e9

        if freq_min_hz < obs_freq < freq_max_hz:
            matches.append(line)

    return matches


def label_line_spws(spw_edges_hz, field_spws, target_vsys_kms, linerest_ghz,
                    rest2obs, log=print):
    '''
    Identify the lines in each line SPW, using the velocities of the targets
    that observe it.

    Parameters
    ----------
    spw_edges_hz : dict
        {spwid: (freq_min_hz, freq_max_hz)} for the line SPWs only.
    field_spws : dict
        {target field name: set of SPW ids}.
    target_vsys_kms : dict
        {galaxy: systemic velocity}.
    linerest_ghz : dict
        {line name: rest frequency in GHz}.
    rest2obs : callable
        (rest frequency in GHz, velocity in km/s) -> observed frequency in GHz.
    log : callable, optional

    Returns
    -------
    labels : dict
        {spwid: "LINE" or "LINE1-LINE2"}. SPWs matching no line are omitted.

    Notes
    -----
    Targets that share an SPW can disagree on a line near the SPW edge (e.g. a
    radio recombination line at one galaxy's velocity but not another's). The
    SPW is then labelled with every line any of them has, and a warning logged.
    '''

    field_gals = {field: match_galaxy(field, target_vsys_kms)
                  for field in field_spws}

    all_gals = sorted(set(gal for gal in field_gals.values() if gal is not None))

    if len(all_gals) == 0:
        raise ValueError("Cannot identify which target galaxy is observed"
                         " from field names {}".format(sorted(field_spws)))

    for field in sorted(field_spws):
        if field_gals[field] is None:
            # Some archival data has a setup scan labelled as a target.
            log("WARNING: target field {} matches no configured galaxy.".format(field))

    labels = {}

    for spwid in sorted(spw_edges_hz):

        gals = sorted(set(field_gals[field] for field in field_spws
                          if spwid in field_spws[field] and field_gals[field] is not None))

        # Only unmatched fields use this SPW: fall back on the track's galaxies.
        if len(gals) == 0:
            gals = all_gals

        freq_min, freq_max = spw_edges_hz[spwid]

        per_gal = {gal: match_lines(freq_min, freq_max, target_vsys_kms[gal],
                                    linerest_ghz, rest2obs)
                   for gal in gals}

        if len(set(tuple(lines) for lines in per_gal.values())) > 1:
            log("WARNING: targets sharing SPW {0} match different lines: {1}."
                " Using all of them.".format(spwid, per_gal))

        found = set(line for lines in per_gal.values() for line in lines)

        if found:
            labels[spwid] = "-".join(line for line in linerest_ghz if line in found)

    return labels


def check_target_spws(spw_dict, field_spws, spw_edges_hz, target_vsys_kms,
                      target_line_range_kms, hi_rest_ghz, rest2obs, log=print):
    '''
    Check that every target field has its own HI line SPW covering its systemic
    velocity, and log which SPWs each field uses.

    Raises ValueError naming every field that fails. Warns when only part of the
    configured HI velocity range is covered.
    '''

    problems = []

    for field in sorted(field_spws):

        spws = sorted(spwid for spwid in field_spws[field] if spwid in spw_dict)

        line_spws = [spwid for spwid in spws
                     if "continuum" not in spw_dict[spwid]['label']]
        cont_spws = [spwid for spwid in spws if spwid not in line_spws]

        gal = match_galaxy(field, target_vsys_kms)

        log("Target field {0} (galaxy {1}): line SPWs {2}, continuum SPWs {3}"
            .format(field, gal, line_spws, cont_spws))

        # Reported by `label_line_spws`.
        if gal is None:
            continue

        hi_spws = [spwid for spwid in line_spws
                   if "HI" in spw_dict[spwid]['label'].split("-")]

        vsys = target_vsys_kms[gal]
        vsys_freq = rest2obs(hi_rest_ghz, vsys) * 1e9

        covering = [spwid for spwid in hi_spws
                    if spw_edges_hz[spwid][0] < vsys_freq < spw_edges_hz[spwid][1]]

        if len(covering) == 0:
            problems.append("{0}: none of its line SPWs {1} covers HI at"
                            " {2} km/s".format(field, line_spws, vsys))
            continue

        # The range around the galaxy (others are e.g. Milky Way windows).
        ranges = target_line_range_kms.get(gal, {}).get('HI', [])

        for vel_range in ranges:

            if not min(vel_range) < vsys < max(vel_range):
                continue

            freq_low, freq_high = sorted(rest2obs(hi_rest_ghz, vel) * 1e9
                                         for vel in vel_range)

            if not any(spw_edges_hz[spwid][0] <= freq_low and
                       spw_edges_hz[spwid][1] >= freq_high for spwid in covering):
                log("WARNING: {0}: HI velocity range {1} km/s is only partly"
                    " covered by SPWs {2}".format(field, list(vel_range), covering))

    if problems:
        raise ValueError("Target(s) without a usable HI SPW:\n{}".format("\n".join(problems)))


def check_calibrator_coverage(spw_dict, field_spws, scans):
    '''
    Check that every line SPW used by a target also has a bandpass (or flux)
    calibrator scan and a phase calibrator scan.

    Parameters
    ----------
    spw_dict : dict
        {spwid: {'label': ..}}.
    field_spws : dict
        {target field name: set of SPW ids}.
    scans : list
        (intent string, set of SPW ids) for every scan in the track.
    '''

    bandpass_spws = set()
    phase_spws = set()

    for intent, spws in scans:
        if "CALIBRATE_BANDPASS" in intent or "CALIBRATE_FLUX" in intent:
            bandpass_spws.update(spws)
        if "CALIBRATE_PHASE" in intent:
            phase_spws.update(spws)

    problems = []

    for field in sorted(field_spws):
        for spwid in sorted(field_spws[field]):

            if spwid not in spw_dict or "continuum" in spw_dict[spwid]['label']:
                continue

            missing = []
            if spwid not in bandpass_spws:
                missing.append("bandpass/flux")
            if spwid not in phase_spws:
                missing.append("phase")

            if missing:
                problems.append("{0} SPW {1}: no {2} calibrator scan"
                                .format(field, spwid, " or ".join(missing)))

    if problems:
        raise ValueError("Line SPWs without calibrators:\n{}".format("\n".join(problems)))
