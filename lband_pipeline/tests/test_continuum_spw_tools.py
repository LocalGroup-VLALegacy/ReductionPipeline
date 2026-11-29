
'''
Tests for the band-agnostic continuum SPW handling.

Need a CASA environment (the modules import casatasks).
'''

import pytest

pytest.importorskip("casatasks")

from lband_pipeline.ms_split_tools import get_continuum_spws
from lband_pipeline.quicklook_imaging import round_cellsize


def make_dict(basebands):
    '''
    One continuum SPW per entry, numbered in order, plus one line SPW in the
    first baseband.
    '''
    spw_dict = {}
    for spwid, bb in enumerate(basebands):
        spw_dict[spwid] = {'label': f"continuum_{bb[0]}{spwid}",
                           'baseband': bb}

    spw_dict[len(basebands)] = {'label': 'HI', 'baseband': basebands[0]}

    return spw_dict


def test_continuum_lband_basebands():
    spw_dict = make_dict(['A0C0', 'A0C0', 'B0D0', 'B0D0'])

    assert get_continuum_spws(spw_dict, return_string=False) == [0, 1, 2, 3]
    assert get_continuum_spws(spw_dict, baseband='B0D0', return_string=False) == [2, 3]
    assert get_continuum_spws(spw_dict, baseband='A0C0') == "0,1"


@pytest.mark.parametrize("bbs", [['A1C1', 'B1D1'], ['A2C2', 'B2D2'], ['A1C1', 'A2C2', 'B1D1', 'B2D2']])
def test_continuum_other_band_basebands(bbs):
    spw_dict = make_dict(bbs)

    assert get_continuum_spws(spw_dict, return_string=False) == list(range(len(bbs)))
    assert get_continuum_spws(spw_dict, baseband=bbs[0], return_string=False) == [0]


def test_continuum_invalid_baseband():
    spw_dict = make_dict(['A1C1', 'B1D1'])

    with pytest.raises(ValueError):
        get_continuum_spws(spw_dict, baseband='A0C0')


def test_round_cellsize():
    assert round_cellsize(0) == 0.
    assert round_cellsize(1.23456) == 1.2
    assert round_cellsize(0.04321) == 0.043
    assert round_cellsize(12.34) == 12.
