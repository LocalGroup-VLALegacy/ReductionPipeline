'''
Reference antenna input files. Pure Python: runs without CASA.
'''

import pytest

from lband_pipeline.refant_inputs import (read_refant_inputs, read_antenna_list,
                                          IGNORE_FILENAME, KEEP_FILENAME)


def write(folder, name, text):
    (folder / name).write_text(text)


def test_no_files(tmp_path):
    assert read_refant_inputs(tmp_path) == ("", "")


def test_ignore_only(tmp_path):
    write(tmp_path, IGNORE_FILENAME, "ea26,ea10\n")
    assert read_refant_inputs(tmp_path) == ("ea26,ea10", "")


def test_keep_only_keeps_order(tmp_path):
    write(tmp_path, KEEP_FILENAME, "ea07,ea05,ea02\n")
    assert read_refant_inputs(tmp_path) == ("", "ea07,ea05,ea02")


def test_both_files(tmp_path):
    write(tmp_path, IGNORE_FILENAME, "ea26\n")
    write(tmp_path, KEEP_FILENAME, "ea07,ea05\n")
    assert read_refant_inputs(tmp_path) == ("ea26", "ea07,ea05")


def test_overlap_is_an_error(tmp_path):
    write(tmp_path, IGNORE_FILENAME, "ea26,ea07\n")
    write(tmp_path, KEEP_FILENAME, "ea07,ea05\n")
    with pytest.raises(ValueError, match="ea07"):
        read_refant_inputs(tmp_path)


def test_whitespace_and_repeats(tmp_path):
    write(tmp_path, KEEP_FILENAME, " ea07, ea05\nea07 ea02 \n")
    assert read_antenna_list(tmp_path / KEEP_FILENAME) == ["ea07", "ea05", "ea02"]


@pytest.mark.parametrize("text", ["ea7", "EA07", "ea07;ea05", "ant1"])
def test_bad_names(tmp_path, text):
    write(tmp_path, KEEP_FILENAME, text)
    with pytest.raises(ValueError):
        read_refant_inputs(tmp_path)


def test_empty_file_is_no_list(tmp_path):
    write(tmp_path, KEEP_FILENAME, "\n")
    assert read_refant_inputs(tmp_path) == ("", "")
