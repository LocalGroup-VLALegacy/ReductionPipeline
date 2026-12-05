'''
Reference antenna inputs for a pipeline run, read from the working folder:

  refant_ignore.txt  antennas the pipeline must not choose (passed as `refantignore`)
  refant_keep.txt    the only antennas the pipeline may choose, in order of
                     preference (passed as `refant`)

Both hold a comma- or whitespace-separated list such as "ea07,ea05". When
`refant` is given, the VLA pipeline uses it as is and does not compute its own
list, so `refantignore` no longer affects the choice. That includes the
hifv_testBPdcals reruns, which otherwise drop the first reference antenna each
time a baseband looks bad.

Pure Python: no CASA needed to import or test.
'''

import os
import re

IGNORE_FILENAME = 'refant_ignore.txt'
KEEP_FILENAME = 'refant_keep.txt'

_ANTENNA_RE = re.compile(r"^ea\d\d$")


def _post(msg):
    try:
        from casatasks import casalog
        casalog.post(msg, origin='refant_inputs')
    except ImportError:
        print(msg)


def read_antenna_list(path):
    '''Antennas listed in `path`, in order and without repeats; [] if the file is absent.'''
    if not os.path.exists(path):
        return []
    with open(path, 'r') as f:
        names = [name for name in re.split(r"[\s,]+", f.read()) if name]
    bad = [name for name in names if not _ANTENNA_RE.match(name)]
    if bad:
        raise ValueError("{0}: {1} are not VLA antenna names (use e.g. ea07,ea05)".format(path, bad))
    return list(dict.fromkeys(names))


def read_refant_inputs(workdir='.'):
    '''
    Returns (refantignore, refant) as the CSV strings the hifv tasks take. Either
    is '' when its file is absent. An antenna in both files is an error.
    '''
    ignore = read_antenna_list(os.path.join(workdir, IGNORE_FILENAME))
    keep = read_antenna_list(os.path.join(workdir, KEEP_FILENAME))

    both = sorted(set(ignore) & set(keep))
    if both:
        raise ValueError("{0} are in both {1} and {2}".format(both, IGNORE_FILENAME, KEEP_FILENAME))

    if keep:
        _post("Reference antennas fixed to {0} ({1})".format(','.join(keep), KEEP_FILENAME))
        if ignore:
            _post("{0} ({1}) is not used: the fixed list in {2} takes precedence"
                  .format(','.join(ignore), IGNORE_FILENAME, KEEP_FILENAME))
    elif ignore:
        _post("Avoiding {0} as reference antennas ({1})".format(','.join(ignore), IGNORE_FILENAME))

    return ','.join(ignore), ','.join(keep)
