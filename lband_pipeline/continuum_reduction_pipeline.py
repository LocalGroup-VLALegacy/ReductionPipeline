
'''
Continuum-only calibration pipeline for any VLA band.

Follows the stock VLA pipeline stage list (`procedure_hifv.xml`, unchanged
between pipeline 2025.1.0.x and 2026.2.1.x) on the raw SDM, plus the local
additions used for the L-band survey:

  - `manual_flagging.txt` template and `refant_ignore.txt` hooks,
  - offline antenna position table when the online query fails,
  - a continuum split of the targets and the calibrators,
  - per-SPW quicklook imaging of the targets,
  - the QA text products read by QAPlotter.

There are no line SPWs, so nothing line-specific is done: no `cont.dat`, no
HI flagging or bandpass interpolation, no vsys/target config files.

The stock imaging stages run on the calibrators only (`PHASE,BANDPASS`).
The targets are imaged by `quicklook_continuum_imaging`.

Run as:
    casa --pipeline -c continuum_reduction_pipeline.py <SDM_name>

from within the track folder, with the SDM untarred there. The script is run
twice by the job; the second call only does the post-processing.
'''

import sys
import os
import traceback
from glob import glob

# `casa --pipeline -c` injects casalog, but importing it explicitly keeps the
# script usable from an interactive CASA session too. The pipeline tasks
# (h_init/h_save/hifv_*) are only available in the pipeline namespace, so in a
# CASA shell this must be run with `run -i`, not `run`.
from casatasks import casalog

# Additional QA plotting routines
from lband_pipeline.qa_plotting import (make_qa_tables,
                                        make_all_caltable_txt)

# Continuum-only SPW dictionary
from lband_pipeline.spw_setup import create_spw_dict

# Handle runs where the internet query to the baseline correction site will
# fail
from lband_pipeline.offline_antposn_corrections import make_offline_antpos_table

from lband_pipeline.quicklook_imaging import quicklook_continuum_imaging

from lband_pipeline.ms_split_tools import split_ms_final_all

from lband_pipeline.refant_inputs import read_refant_inputs

# Check that DISPLAY is set. Otherwise, force an error
# We need DISPLAY set for plotms to export png or txt files.
if os.getenv('DISPLAY') is None:
    raise ValueError("DISPLAY is not set. Try using xvfb for remote systems.")

# Unset LD_LIBRARY_PATH. CASA isn't supposed to be using it anymore
os.environ['LD_LIBRARY_PATH'] = ""

# Reference antennas: refant_ignore.txt (avoid these) and refant_keep.txt (use
# only these, in order). A keep list is passed as `refant`, which the pipeline
# uses as given, including in the hifv_testBPdcals reruns.
refantignore, refant = read_refant_inputs()

mySDM = sys.argv[-1]

# The SDM name is given without a suffix. importasdm appends ".ms".
if mySDM.endswith(".ms"):
    raise ValueError("This pipeline runs on the raw SDM, not an MS. Given: {}".format(mySDM))

myvis = mySDM + ".ms"

# Tracks should follow the VLA format, starting with the project code
# e.g. 14B-088.sbXX.ebXX.mjd
proj_code = mySDM.split(".")[0]

spwdict_filename = "spw_definitions.npy"

products_folder = "products"

# Run the QA steps only when a previous run already exported the products.
# The job script deliberately invokes this file twice because repeated plotms
# calls become unreliable; the second call should not recalibrate.
#
# Completion is judged by the exported products plus a saved context, rather
# than by tracking each stage. `hifv_exportdata` writes all of these, so any
# one of them is enough to say the calibration finished.
export_markers = ["casa_piperestorescript.py",
                  "*pipeline_manifest.xml",
                  "*.calapply.txt"]

found_exports = any([len(glob(os.path.join(products_folder, this_marker))) > 0
                     for this_marker in export_markers])

skip_pipeline = found_exports and len(glob("pipeline*.context")) > 0

__rethrow_casa_exceptions = True

if not skip_pipeline:
    context = h_init()

else:
    casalog.post("Found exported products. Running QA products only.")

    context = h_resume()

context.set_state('ProjectSummary', 'observatory',
                  'Karl G. Jansky Very Large Array')
context.set_state('ProjectSummary', 'telescope', 'EVLA')
context.set_state('ProjectSummary', 'proposal_code', proj_code)
context.set_state('ProjectSummary', 'piname', '')


if not skip_pipeline:

    try:

        # specline_spws='auto' is the stock setting. This pipeline is for
        # continuum-only tracks, so check below that nothing was tagged.
        hifv_importdata(vis=[mySDM],
                        session=['default'],
                        specline_spws='auto',
                        ocorr_mode='co',
                        nocopy=False,
                        createmms='automatic',
                        asis='Receiver CalAtmosphere',
                        overwrite=False)

        # Fail now, before any calibration, if the importer labeled a window
        # as spectral line. That would change the hanning and statwt handling
        # of that window and we are not set up to protect line ranges here.
        try:
            tagged_line_spws = [spw.id for this_ms in context.observing_run.measurement_sets
                                for spw in this_ms.get_spectral_windows(science_windows_only=False)
                                if getattr(spw, 'specline_window', False)]

        except Exception as ex:
            tagged_line_spws = []
            casalog.post("Unable to check the specline SPW tagging: {}".format(ex))

        if len(tagged_line_spws) > 0:
            raise ValueError("hifv_importdata tagged SPWs {0} as spectral line, but this pipeline is"
                             " for continuum-only tracks. Use lband_reduction_pipeline.py or set"
                             " specline_spws.".format(tagged_line_spws))

        hifv_hanning()
        h_save()

        hifv_flagdata(intents='*POINTING*,*FOCUS*,*ATMOSPHERE*,*SIDEBAND_RATIO*, \
                    *UNKNOWN*, *SYSTEM_CONFIGURATION*, \
                    *UNSPECIFIED#UNSPECIFIED*',
                      flagbackup=False,
                      scan=True,
                      baseband=True,
                      clip=True,
                      autocorr=True,
                      template=True,
                      filetemplate="manual_flagging.txt",
                      online=True,
                      hm_tbuff='1.5int',
                      tbuff=0.0,
                      fracspw=0.01,
                      shadow=True,
                      quack=True,
                      edgespw=True)
        h_save()

        hifv_vlasetjy(pipelinemode="automatic")

        # Remove existing iono correction images if they exist.
        os.system("rm -r iono.*.im")

        hifv_priorcals(pipelinemode="automatic")
        h_save()

        # Check offline tables (updated before each run) for antenna corrections
        # If the online tables were accessed and the correction table already exists,
        # skip remaking.
        make_offline_antpos_table(myvis,
                                  data_folder="VLA_antcorr_tables",
                                  skip_existing=True)

        hifv_syspower(pipelinemode="automatic",
                      apply=True)

        hifv_testBPdcals(pipelinemode="automatic",
                         weakbp=False,
                         refantignore=refantignore,
                         refant=refant)
        h_save()

        hifv_checkflag(checkflagmode='bpd-vla')
        h_save()

        hifv_semiFinalBPdcals(pipelinemode="automatic",
                              weakbp=False,
                              refantignore=refantignore,
                              refant=refant)

        hifv_checkflag(checkflagmode='allcals-vla')
        h_save()

        hifv_solint(pipelinemode="automatic",
                    refantignore=refantignore,
                    refant=refant)

        hifv_fluxboot(pipelinemode="automatic",
                      refantignore=refantignore,
                      refant=refant)
        h_save()

        hifv_finalcals(pipelinemode="automatic",
                       weakbp=False,
                       refantignore=refantignore,
                       refant=refant)

        hifv_applycals(pipelinemode="automatic",
                       flagdetailedsum=True,
                       gainmap=False,
                       flagbackup=True,
                       flagsum=True)
        h_save()

        hifv_checkflag(checkflagmode='target-vla')
        h_save()

        hifv_statwt(datacolumn='corrected')
        h_save()

        hifv_plotsummary(pipelinemode="automatic")

        # Stock imaging of the calibrators only. The targets are imaged in the
        # quicklook step below.
        hif_makeimlist(nchan=-1,
                       calcsb=False,
                       intent='PHASE,BANDPASS',
                       robust=-999.0,
                       parallel='automatic',
                       per_eb=False,
                       calmaxpix=300,
                       specmode='cont',
                       clearlist=True)

        hif_makeimages(hm_masking='centralregion')
        h_save()

        # Make a folder of products for restoring the pipeline solution
        if not os.path.exists(products_folder):
            os.mkdir(products_folder + '/')

        hifv_exportdata(products_dir=products_folder + '/',
                        gainmap=False,
                        exportmses=False,
                        exportcalprods=True)

    except Exception as ex:
        casalog.post("Encountered exception: {}".format(ex))

        casalog.post("Traceback: {}".format(traceback.print_exc()))

        h_save()

        print("Encountered exception: {}. Exiting with error code 1".format(ex))

        sys.exit(1)

    finally:

        h_save()


# Every SPW is continuum here.
spw_dict = create_spw_dict(myvis,
                           continuum_only=True,
                           save_spwdict=True,
                           spwdict_filename=spwdict_filename)

# Copy the SPW dictionary file into products
if os.path.exists(spwdict_filename):
    os.system(f"cp {spwdict_filename} products/")

# --------------------------------
# Split the calibrated column out into target and calibrator parts.
# --------------------------------
split_ms_final_all(myvis,
                   spw_dict,
                   split_type='continuum',
                   data_column='CORRECTED',
                   target_name_prefix="",
                   time_bin='0s',
                   keep_flags=True,
                   overwrite=False)

# --------------------------------
# Make quicklook images of targets
# --------------------------------
# Dirty imaging with a light clean threshold, as it can really highlight
# which SPWs have significant RFI.
quicklook_continuum_imaging(myvis, spw_dict,
                            niter=0, nsigma=5.)

os.system("cp -r {0} {1}".format('quicklook_imaging', products_folder))

# ----------------------------
# Now make additional QA plots:
# -----------------------------
make_all_caltable_txt(myvis)

make_qa_tables(myvis,
               output_folder='scan_plots_txt',
               outtype='ecsv', overwrite=False,
               chanavg=4096,)

# Move these folders to the products folder.
os.system("cp -r {0} {1}".format('final_caltable_txt', products_folder))
os.system("cp -r {0} {1}".format('scan_plots_txt', products_folder))
