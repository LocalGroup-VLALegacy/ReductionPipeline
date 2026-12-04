
'''
Functions for flagging problematic velocities.
'''

import numpy as np
import os

# from taskinit import casalog

from casatools import logsink

casalog = logsink()


def flag_hi_foreground(myvis,
                       calibrator_line_range_kms,
                       hi_spw_num,
                       cal_intents=["CALIBRATE*"],
                       test_print=False,
                       test_run=False):
    '''
    Define velocity regions to flag for all (or chosen) calibration
    fields based on intent.

    Parameters
    ----------
    myvis : str
        MS name.
    calibrator_line_range_kms : dict
        Dictionary with velocity range (in LSRK; radio) to flag.
    hi_spw_num : int
        The SPW of HI in the MS. If None is given, the context is used to
        identify the SPW overlapping the HI line (where we can ignore wideband
        continuum SPWs).
    cal_intents : list, optional
        List of the calibrator field intents to apply flagging to.
    test_print : bool, optional
        Print out additional information for testing purposes.

    '''

    # Check context for the calibration sources given the list of intents
    # to flag.

    # Loop through calibrator sources, calling target_foreground_hi_ranges
    # Flag the requested range.

    # Make a new flagging version marking these calls at the end.

    # from taskinit import msmdtool, mstool
    from casatools import ms

    from casatasks import flagdata, flagmanager

    # msmd = msmdtool()
    # ms = mstool()

    # mymsmd = msmd()
    myms = ms()

    # if no fields are provided use observe_target intent
    # I saw once a calibrator also has this intent so check carefully
    # mymsmd.open(myvis)
    myms.open(myvis)

    mymsmd = myms.metadata()

    # Loop through field intents. Default is all calibrators.
    field_nums = []
    for cal_intent in cal_intents:
        field_num = mymsmd.fieldsforintent(cal_intent)

        field_nums.extend(list(field_num))

    # Unique mapping
    field_nums = np.array(list(set(field_nums)))

    field_names = np.asarray(mymsmd.fieldnames())[field_nums]

    # Calibrators need not observe every SPW (e.g. one phase calibrator per
    # correlator setup), and flagdata fails on an empty selection.
    fields_in_spw = set(mymsmd.fieldsforspw(int(hi_spw_num), True))

    mymsmd.close()

    # Loop through the field names, identify in calibrator_line_range_kms,
    # and convert mapping from velocity -> freq (LSRK) -> channel.
    # myms.open(myvis)

    freqs_lsrk = myms.cvelfreqs(spwids=[hi_spw_num], outframe='LSRK')

    myms.close()

    # in Hz
    hi_restfreq = 1.420405752e9
    vels_lsrk = lines_freq2vels(freqs_lsrk, hi_restfreq)

    for field in field_names:

        if field not in fields_in_spw:
            casalog.post('Calibrator {0} has no data in SPW {1}. Skipping.'.format(field, hi_spw_num))
            continue

        if field not in calibrator_line_range_kms:
            casalog.post('Unable to locate calibrator {} in calibrator list.'.format(field))
            casalog.post('Check `calibrator_setup.py` to see if this source is missing')

            continue

        vel_start = calibrator_line_range_kms[field]['HI'][0]
        vel_stop = calibrator_line_range_kms[field]['HI'][1]

        # Keep red to blue shifted order.
        if vel_start < vel_stop:
            vel_stop, vel_start = vel_start, vel_stop

        chan_start = np.abs(vels_lsrk - vel_start).argmin()
        chan_stop = np.abs(vels_lsrk - vel_stop).argmin()

        # Do the flagging and save a new version

        if test_print:
            print('Field {0} flagging region {1}:{2}~{3}'.format(field, hi_spw_num,
                                                                 chan_start, chan_stop))
            print('Velocity: {0}, {1}'.format(vel_start, vel_stop))

        if test_run:
            continue

        flagdata(myvis, mode='manual', field=field,
                 spw='{0}:{1}~{2}'.format(hi_spw_num, chan_start, chan_stop),
                 flagbackup=False)

    if not test_run:
        flagmanager(myvis, mode='save', versionname='MW_HI_abs_flagging',
                    comment='Flag Milky Way HI absorption for calibrators.')


def partition_cont_range(line_freqs=[], spw_start=1, spw_end=2,
                         test_print=False):
    """
    Cuts one continuum range into smaller ones to avoid lines.
    :param line_freqs: line frequencies in GHz. Given as a two component list for
        the start and end freqs.
    :param spw_start: start of the SPW in GHz
    :param spw_end: end of the SPW in GHz
    :return: list of continuum chunks, each defined as a dictionary with start and end
        freqs in GHz.
    """

    # make sure lists are treaded as float vectors
    line_freqs = np.array(line_freqs)

    # define line ranges that will be excluded
    # line_starts = line_freqs - 0.5 * line_widths
    # line_ends = line_freqs + 0.5 * line_widths

    if test_print:
        print("All line freqs {}".format(line_freqs))
        print("Start line freqs {}".format(line_freqs[:, 0]))
        print("End line freqs {}".format(line_freqs[:, 1]))

    line_starts = line_freqs[:, 0]
    line_ends = line_freqs[:, 1]

    # start with the whole spw as one continuum chunk
    cont_chunks = [dict(start=spw_start, end=spw_end)]

    if test_print:
        print("SPW limits: {}".format(cont_chunks))
        print("SPW len: {}".format(len(cont_chunks)))

    for i in range(len(line_starts)):
        # for each line loop over the continuum chunk collection and modify it in the process
        j = 0
        while j < len(cont_chunks):
            # line outside chunk, skip
            if line_ends[i] < cont_chunks[j]["start"] or line_starts[i] > cont_chunks[j]["end"]:
                pass

            # line covers whole chunk, delete it
            elif line_starts[i] <= cont_chunks[j]["start"] and line_ends[i] >= cont_chunks[j]["end"]:
                cont_chunks.pop(j)
                j = j - 1

            # line covers left edge only, edit cont chunk start
            elif line_starts[i] < cont_chunks[j]["start"] and line_ends[i] >= cont_chunks[j]["start"]:
                cont_chunks[j]["start"] = line_ends[i]

            # line covers right edge only, edit cont chunk end
            elif line_starts[i] <= cont_chunks[j]["end"] and line_ends[i] > cont_chunks[j]["end"]:
                cont_chunks[j]["end"] = line_starts[i]

            # line in the middle, splits chunk into two
            elif line_starts[i] > cont_chunks[j]["start"] and line_ends[i] < cont_chunks[j]["end"]:
                cont_chunks.insert(j + 1, dict(start=line_ends[i], end=cont_chunks[j]["end"]))
                cont_chunks[j]["end"] = line_starts[i]
                j = j + 1

            # other non-implemented scenarios (are all useful cases covered? any pathological edge case?)
            else:
                pass

            # progress to the next chunk
            j = j + 1

    if test_print:
        print("Found cont chunks: {}".format(cont_chunks))

    return cont_chunks


def build_cont_dat(vis, target_line_range_kms,
                   line_freqs={},
                   spw_dict=None,
                   fields=[],
                   outfile="cont.dat", overwrite=False, append=False,
                   test_print=False,
                   raise_missing_target=False):
    """
    Creates a cont.dat file for the VLA pipeline. Must be run in CASA (uses msmetadata).
    It currently reads SPW edges in the original observed frame (usually TOPO),
    but writes them down as LSRK. Should not matter much, edges should be flagged anyway.
    Example of cont.dat content from NRAO online documentation:
    https://science.nrao.edu/facilities/vla/data-processing/pipeline/#section-25

    Every target field and every SPW gets an entry. This matters: the pipeline
    only runs `hifv_checkflag(checkflagmode='target-vla')` and `hifv_statwt` on
    the fields and SPWs that appear in cont.dat, so anything left out silently
    keeps its RFI and its uncalibrated weights.

    Three cases per SPW:

    1. Continuum SPWs (identified from `spw_dict`) get the full range with
       nothing excluded, even where a line falls inside them. Several do -- the
       backup continuum window covers HI and the B0D0 windows cover the OH
       lines -- but we never use those windows for line science, so protecting
       the ranges would only cost RFI flagging and correct weights.
    2. Target fields that match no known galaxy get the full range on every SPW.
    3. Line SPWs on a matched galaxy get the protected velocity ranges cut out.

    :param vis: path to the measurement set
    :param line_freqs: line frequencies (obs frame, LSRK) in GHz
    :param spw_dict: SPW dictionary from `create_spw_dict`. Used to identify the
        continuum SPWs. If None, all SPWs are treated as line SPWs.
    :param fields: science target fields. If empty, TARGET intent fields are used.
    :param outfile: path to the output cont.dat file
    :param overwrite: if True and the outfile exists, it will be overriten
    :param append: add at the end of existing cont.dat file, useful for optimising lines per field
    :return: None
    """

    from casatools import ms

    # TOPO -> LSRK conversion
    myms = ms()

    # if no fields are provided use observe_target intent
    # I saw once a calibrator also has this intent so check carefully
    myms.open(vis)

    mymsmd = myms.metadata()

    if len(fields) < 1:
        fields = mymsmd.fieldsforintent("*TARGET*", True)

    if len(fields) < 1:
        print("ERROR: no fields!")
        return

    if os.path.exists(outfile) and not overwrite and not append:
        print("ERROR: file already exists!")
        return

    # SPWs we will never protect a line range in.
    if spw_dict is not None:
        continuum_spws = [spwid for spwid in spw_dict
                          if "continuum" in spw_dict[spwid]['label']]
    else:
        continuum_spws = []

    # generate a dictonary containing continuum chunks for every spw of every field
    cont_dat = {}
    for field in fields:
        spws = mymsmd.spwsforfield(field)
        cont_dat_field = {}

        # Match target with the galaxy. Names should be unique enough to do this
        thisgal = None
        for gal in target_line_range_kms:
            if gal in field:
                thisgal = gal
                break

        # Check for match. An unmatched field still gets full-range entries
        # below so that it is not dropped from the RFI flagging and statwt.
        if thisgal is None:
            if raise_missing_target:
                raise ValueError("Unable to match field {} to expected galaxy targets".format(field))
            else:
                casalog.post("Unable to match field {} to expected galaxy targets."
                             " Marking all SPWs as continuum.".format(field))

        for spw in spws:
            # Get freq range of the SPW
            # SPW edges are reported in whichever frame was used for observing (usually TOPO)

            # Grab freqs in LSRK and TOPO
            freqs_lsrk = myms.cvelfreqs(spwids=[spw], outframe='LSRK')
            freqs_topo = myms.cvelfreqs(spwids=[spw], outframe='TOPO')

            spw_start = np.min(freqs_topo) * 1e-9  # GHz
            spw_end = np.max(freqs_topo) * 1e-9  # GHz

            line_freqs_topo = []

            # Continuum SPWs and unmatched fields protect nothing.
            if thisgal is not None and spw not in continuum_spws:

                for line in line_freqs:

                    restfreq = line_freqs[line] * 1e9

                    # Only include if that line has a defined velocity range
                    key_match = None
                    for key in target_line_range_kms[thisgal]:
                        if key in line:
                            key_match = key
                            break

                    if key_match is None:
                        continue

                    skip_line = False

                    for vel_range in target_line_range_kms[thisgal][key_match]:

                        vel_start, vel_stop = vel_range

                        freq_to_match_start = lines_rest2obs(restfreq, vel_start)
                        freq_to_match_stop = lines_rest2obs(restfreq, vel_stop)

                        if test_print:
                            print(spw, line, vel_start, vel_stop)
                            print(spw, line, freq_to_match_start, freq_to_match_stop)
                            print(freqs_lsrk.min(), freqs_lsrk.max())

                        # Not within range. Skip.
                        if freq_to_match_start > freqs_lsrk.max() or freq_to_match_stop < freqs_lsrk.min():
                            skip_line = True
                            break

                        # Convert from Hz to GHz
                        freq_topo_start = freq_match_lsrk_to_topo(freq_to_match_start,
                                                                  freqs_lsrk, freqs_topo) * 1e-9

                        freq_topo_stop = freq_match_lsrk_to_topo(freq_to_match_stop,
                                                                 freqs_lsrk, freqs_topo) * 1e-9

                        if test_print:
                            print("Found range: {0}, {1}".format(freq_topo_start, freq_topo_stop))

                        line_freqs_topo.append([freq_topo_start, freq_topo_stop])

                    if skip_line:
                        continue

            if test_print:
                print("SPW {}: {}".format(spw, line_freqs_topo))

            # Nothing to protect: the whole SPW is continuum.
            # NOTE: `partition_cont_range` cannot take an empty line list.
            if len(line_freqs_topo) == 0:
                cont_chunks = [dict(start=spw_start, end=spw_end)]
            else:
                cont_chunks = partition_cont_range(line_freqs_topo, spw_start, spw_end,
                                                   test_print=test_print)

            cont_dat_field.update({spw: cont_chunks})

        cont_dat.update({field: cont_dat_field})

    mymsmd.close()
    myms.close()

    # write the dictionary into a file usable by the CASA VLA pipeline
    access_mode = "a" if append else "w"
    with open(outfile, access_mode) as f:
        for field in cont_dat.keys():
            f.write("\nField: " + field + "\n")
            for spw in cont_dat[field].keys():
                if len(cont_dat[field][spw]) > 0:
                    f.write("\nSpectralWindow: " + str(spw) + "\n")
                    for chunk in cont_dat[field][spw]:
                        f.write(str(chunk["start"]) + "~" + str(chunk["end"]) + "GHz TOPO\n")
            f.write("\n")

    print("DONE: written in " + outfile)


def lines_rest2obs(line_freqs_rest, vrad0):
    """
    Get observed frame frequencies.

    :param line_freqs_rest: list of rest-frame line frequencies
    :param vrad0: systemic velocity of the galaxy in km/s
    :return: line_freqs, line_widths, both in GHz
    """
    # ckms = scipy.constants.c / 1000.
    ckms = 299792458.0 / 1000.
    line_freqs = np.array(line_freqs_rest) * (1 - vrad0 / ckms)

    return line_freqs


def lines_freq2vels(freqs, restfreq):
    """
    Convert frequency to velocity (radio).
    """
    # ckms = scipy.constants.c / 1000.
    ckms = 299792458.0 / 1000.

    vrad = ckms * (restfreq - freqs) / restfreq

    return vrad


def freq_match_lsrk_to_topo(freq_to_match, freqs_lsrk, freqs_topo):
    '''
    Match channel in freq and return the freq. in TOPO.
    '''

    # Match in LSRK
    chan = np.abs(freqs_lsrk - freq_to_match).argmin()

    # Return channel in TOPO
    return freqs_topo[chan]
