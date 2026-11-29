
'''
Tools for returning the desired SPW selection to split an MS (e.g., lines or continuum).

An example format of spw_dict is shown in 20A-246_spw_setup.py.

'''

import os

from lband_pipeline.spw_setup import create_spw_dict


def get_continuum_spws(spw_dict, baseband='both', return_string=True):
    '''
    Return the continuum SPWs, in one or both of the basebands.

    Parameters
    ----------
    spw_dict : dict
        SPW dictionary. Expects the 20A-346 setup but will
        eventually allow passing: (1) changes in the XL setup and
        (2) changes for the archival projects.

    return_string : bool, optional
        Return the SPW list as a string to pass directly to CASA tasks.
        Default is True. Else the SPWs are returned as a list of integers.

    Return
    ------
    spw_list : list or str
        List or string of the chosen SPWs.

    '''

    # Basebands present in the continuum SPWs. The names depend on the band
    # (A0C0/B0D0 at L-band, A1C1/B1D1 at C and X, A2C2/B2D2 at Ku, ...), so
    # read them from the dict rather than assuming the L-band names.
    all_valids_bbs = sorted(set([spw_dict[spwid]['baseband'] for spwid in spw_dict
                                 if "continuum" in spw_dict[spwid]['label']]))

    if baseband == 'both':
        # Any continuum baseband.
        valids_bbs = all_valids_bbs
    else:
        valids_bbs = [baseband]

    # Check all given basebands are valid
    check_bbs = [bb in all_valids_bbs for bb in valids_bbs]
    if not all(check_bbs):
        raise ValueError("Found invalid baseband selection: {0}. Must be one of: {1}"
                         .format(valids_bbs, all_valids_bbs))

    spw_list = []

    for spwid in spw_dict:

        if "continuum" not in spw_dict[spwid]['label']:
            continue

        if spw_dict[spwid]['baseband'] in valids_bbs:
            spw_list.append(spwid)

    spw_list.sort()

    if return_string:
        return ",".join([str(num) for num in spw_list])

    return spw_list


def get_line_spws(spw_dict, include_rrls=False, return_string=True,
                  keep_backup_continuum=True):
    '''
    Returns different selections of line SPWs. Currently the option is to keep
    or remove the RRLs.

    Parameters
    ----------
    spw_dict : dict
        SPW dictionary. Expects the 20A-346 setup but will
        eventually allow passing: (1) changes in the XL setup and
        (2) changes for the archival projects.

    include_rrls : bool, optional
        Includes the RRL SPWs when enabled. Default is False.

    return_string : bool, optional
        Return the SPW list as a string to pass directly to CASA tasks.
        Default is True. Else the SPWs are returned as a list of integers.

    keep_backup_continuum: bool, optional
        Keep the backup continuum SPWs in baseband A0 for calibration.
        Default is True.

    Returns
    -------
    spw_list : list or str
        List or string of the chosen SPWs.

    '''

    # Common start to all line names
    line_search_strs = ['HI', "OH", "H1"]

    if not include_rrls:
        # Remove search for Halps
        line_search_strs = line_search_strs[:2]

    spw_list = []

    for spwid in spw_dict:

        if keep_backup_continuum and "continuum" in spw_dict[spwid]['label']:

            if spw_dict[spwid]['baseband'] in "A0C0":
                spw_list.append(spwid)

            continue

        # Otherwise match up line labels
        name = spw_dict[spwid]['label']
        if any([name.startswith(lsearch) for lsearch in line_search_strs]):
            spw_list.append(spwid)

    spw_list.sort()

    if return_string:
        return ",".join([str(num) for num in spw_list])

    return spw_list


def split_ms(ms_name,
             outfolder_prefix=None,
             split_type='all',
             continuum_kwargs={"baseband": 'both'},
             line_kwargs={"include_rrls": False,
                          "keep_backup_continuum": True},
             overwrite=False,
             reindex=False,
             hanningsmooth_continuum=False):
    '''
    Split an MS into continuum and line SPWs.


    Parameters
    ----------
    ms_name : str
        Name of MS.

    spw_dict : dict
        Dictionary with SPW mapping. See 20A-346_spw_setup.py.

    outfolder_prefix : str, optional
        Basename of folder where the split MSs will be located.
        If None, this defaults to the ms_name + "continuum" or "speclines".
        When given, the folders will be outfolder_prefix + "continuum" or "speclines".

    split_type : str, optional
        Which SPW type to split out. Default is 'all' to split the continuum and lines.
        Otherwise use "continuum" or "line" to only split out one type.

    continuum_kwargs : dict, optional

    reindex : bool. optional
        Disable re-indexing the SPW numbers in mstransform. Defaults is False.

    hanningsmooth_continuum : bool, optional
        Apply Hanning smoothing to the continuum. Default is False.
        If enabled, do NOT use `hifv_hanning` in the pipeline!

    '''

    from casatasks import mstransform

    folder_base, ms_name_base = os.path.split(ms_name)

    ms_name_base = ms_name_base.rstrip(".ms")

    if outfolder_prefix is None:
        outfolder_prefix = ms_name_base

    do_split_continuum = False
    do_split_lines = False

    if split_type == "all":
        do_split_continuum = True
        do_split_lines = True
    elif split_type == 'continuum':
        do_split_continuum = True
    elif split_type == 'speclines':
        do_split_lines = True
    else:
        raise ValueError("Unexpected input {} for split_type. ".format(split_type)
                         + "Accepted inputs are 'all', 'continuum', 'speclines'.")

    # Define the spw mapping dictionary
    spw_dict = create_spw_dict(ms_name)

    if do_split_continuum:

        continuum_folder = os.path.join(folder_base, "{}_continuum".format(outfolder_prefix))

        if not os.path.exists(continuum_folder):
            os.mkdir(continuum_folder)
        else:
            # Delete existing version when overwrite is enabled
            if overwrite:
                os.system("rm -r {}/*".format(continuum_folder))

        continuum_spw_str = get_continuum_spws(spw_dict, return_string=True,
                                               **continuum_kwargs)

        mstransform(vis=ms_name,
                    outputvis="{0}/{1}.continuum.ms".format(continuum_folder,
                                                            ms_name_base),
                    spw=continuum_spw_str,
                    datacolumn='DATA',
                    hanning=hanningsmooth_continuum,
                    field="",
                    reindex=reindex)

    if do_split_lines:

        lines_folder = os.path.join(folder_base, "{}_speclines".format(outfolder_prefix))

        if not os.path.exists(lines_folder):
            os.mkdir(lines_folder)
        else:
            # Delete existing version when overwrite is enabled
            if overwrite:
                os.system("rm -r {}/*".format(lines_folder))

        line_spw_str = get_line_spws(spw_dict, return_string=True,
                                     **line_kwargs)

        mstransform(vis=ms_name,
                    outputvis="{0}/{1}.speclines.ms".format(lines_folder,
                                                            ms_name_base),
                    spw=line_spw_str,
                    datacolumn='DATA',
                    field="",
                    reindex=reindex)


def split_ms_final(ms_name,
                   spw_dict,
                   data_column='CORRECTED',
                   target_name_prefix="",
                   line_intents='*TARGET*',
                   continuum_intents='*TARGET*',
                   time_bin='0s',
                   keep_flags=False,
                   keep_lines_only=True,
                   overwrite=False,
                   output_suffix="",
                   output_path=".",
                   split_type=None):
    '''
    Split a calibrated MS into a final version with target or required
    calibrators (if continuum).


    Parameters
    ----------
    ms_name : str
        Name of MS.

    data_column : str, optional
        Column to keep in the split data. Default is "CORRECTED".

    target_name_prefix : str, optional
        Give string to match to target fields to split out.
        Not normally needed if the split intent is TARGET.

    line_intents : str, optional
        Intents to keep in split for the spectral line data. Default is "*TARGET*".

    continuum intents : str, optional
        Intents to keep in split for the continuum data. Default is "*" (all).
        NOTE: Eventually this may be changed to just the target fields, but we want
        to keep the calibrators for now to test polarization calibration.

    time_bin : str, optional
        Time average the data to reduce the volume. Default is "0s" (no time averaging).

    keep_flags : bool, optional
        Keep or removed flag data in the split. Default is False.

    keep_lines_only : bool, optional
        For the spectral lines, split out only the spectral line SPWs. In 20A-346
        tracks, this will remove all backup continuum SPWs. Default is True.

    overwrite : bool, optional
        Overwrite an existing MS with the same output name. Default is False.

    output_path : str, optional
        Output path. Default is "." (current working directory).

    split_type : str, optional
        One of "speclines" or "continuum". Required when the MS holds both
        (i.e. the unified pipeline, where the MS is just <track>.ms). When
        None, the type is taken from "speclines"/"continuum" appearing in the
        MS name, as produced by the older split-first workflow.

    '''

    from casatasks import mstransform
    from casatools import logsink

    casalog = logsink()

    valid_split_types = ['speclines', 'continuum']

    folder_base, ms_name_base = os.path.split(ms_name)

    if len(folder_base) == 0:
        folder_base = '.'

    if split_type is None:
        # Fall back on the older workflow, where the line and continuum SPWs
        # were already split into separate MSes with the type in the name.
        for this_type in valid_split_types:
            if this_type in ms_name_base:
                split_type = this_type
                break

        if split_type is None:
            raise ValueError(f"Cannot find 'continuum' or 'speclines' in name {ms_name_base}."
                             " Pass split_type explicitly for a combined MS.")

        output_name_base = ms_name_base

    else:
        if split_type not in valid_split_types:
            raise ValueError(f"split_type must be one of {valid_split_types}. Given: {split_type}")

        # The unified pipeline calibrates one <track>.ms holding both. Insert the
        # product tag so the outputs keep the names the rest of the project expects
        # (e.g. <track>.speclines.ms.split).
        if ms_name_base.endswith(".ms"):
            output_name_base = f"{ms_name_base[:-3]}.{split_type}.ms"
        else:
            output_name_base = f"{ms_name_base}.{split_type}"

    if len(output_suffix) == 0:
        output_ms_name = f"{output_name_base}.split"
    else:
        output_ms_name = f"{output_name_base}.split_{output_suffix}"

    if overwrite and os.path.exists(output_ms_name):
        os.system(f"rm -r {output_ms_name}")

    if os.path.exists(output_ms_name):
        casalog.post(f"Found existing MS and overwrite=False. Skipping. Name: {output_ms_name}")
        return

    # True when the name was sniffed, i.e. the MS was already split by type and
    # every SPW in it belongs to this product.
    already_split = ms_name_base == output_name_base

    if split_type == 'speclines':

        # Remove the continuum SPWs that are backups for calibration
        if keep_lines_only:
            spw_select_str = get_line_spws(spw_dict,
                                           include_rrls=False,
                                           return_string=True,
                                           keep_backup_continuum=False)

        elif already_split:
            spw_select_str = ""

        else:
            # Keep the backup continuum SPWs, matching what the old
            # <track>.speclines.ms held.
            spw_select_str = get_line_spws(spw_dict,
                                           include_rrls=False,
                                           return_string=True,
                                           keep_backup_continuum=True)

        mstransform(vis=ms_name,
                    outputvis="{0}/{1}".format(output_path,
                                               output_ms_name),
                    spw=spw_select_str,
                    datacolumn=data_column,
                    intent=line_intents,
                    timebin=time_bin,
                    field=f"{target_name_prefix}*",
                    keepflags=keep_flags,
                    reindex=False)

    else:
        # do split
        # For now, we're keeping the whole MS intact in case data issues/additional
        # flagging is needed.
        # On a combined MS we must select the continuum SPWs explicitly; on an
        # already-split continuum MS everything is continuum already.
        if already_split:
            spw_select_str = ""
        else:
            spw_select_str = get_continuum_spws(spw_dict,
                                                baseband='both',
                                                return_string=True)

        mstransform(vis=ms_name,
                    outputvis="{0}/{1}".format(output_path,
                                               output_ms_name),
                    spw=spw_select_str,
                    datacolumn=data_column,
                    intent=continuum_intents,
                    timebin=time_bin,
                    field=f"{target_name_prefix}*",
                    keepflags=keep_flags,
                    reindex=False)


def split_ms_final_all(ms_name,
                       spw_dict,
                       data_column='CORRECTED',
                       target_name_prefix="",
                       time_bin='0s',
                       keep_flags=False,
                       overwrite=False,
                       output_path=".",
                       split_type=None):
    '''
    Wrapper to split out the target and calibrator data using `split_ms_final`.

    See `split_ms_final` for `split_type`. Call this twice (once per type) when
    the MS holds both line and continuum SPWs.
    '''

    # Target
    split_ms_final(ms_name,
                   spw_dict,
                   data_column=data_column,
                   target_name_prefix=target_name_prefix,
                   line_intents='*TARGET*',
                   continuum_intents='*TARGET*',
                   time_bin=time_bin,
                   keep_flags=keep_flags,
                   keep_lines_only=True,
                   overwrite=overwrite,
                   output_suffix="",
                   output_path=output_path,
                   split_type=split_type)

    # Calibrators
    split_ms_final(ms_name,
                   spw_dict,
                   data_column=data_column,
                   target_name_prefix=target_name_prefix,
                   line_intents='*CALIBRATE*',
                   continuum_intents='*CALIBRATE*',
                   time_bin=time_bin,
                   keep_flags=keep_flags,
                   keep_lines_only=False,
                   overwrite=overwrite,
                   output_suffix="calibrators",
                   output_path=output_path,
                   split_type=split_type)
