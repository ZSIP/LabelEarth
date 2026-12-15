"""Regression tests for the "skip rejected" filter used by all exporters."""

import unicodedata

from libs.project import Project, stem_key
from libs.segmentation_io import SEG_TXT_EXT


def _project(stat):
    p = Project()
    p.stat = stat
    return p


def test_seg_label_suffix_is_stripped_whole():
    # os.path.splitext("a.seg.txt") would give "a.seg" and never match "a.png"
    rejected = _project({"tile_0_1.png": {"rejected": True}}).rejected_stems()
    assert stem_key("tile_0_1.seg.txt", SEG_TXT_EXT) in rejected
    assert stem_key("tile_0_1.txt", ".txt") in rejected


def test_unicode_normalisation_nfd_vs_nfc():
    nfc = unicodedata.normalize("NFC", "1809042_Lubaczów_0_0.png")
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd
    rejected = _project({nfd: {"rejected": True}}).rejected_stems()
    assert stem_key(nfc) in rejected


def test_case_insensitive_and_extension_independent():
    rejected = _project({"Tile_A.PNG": {"rejected": True}}).rejected_stems()
    assert stem_key("tile_a.tif") in rejected


def test_only_rejected_entries_and_string_flags():
    rejected = _project(
        {
            "a.png": {"rejected": False},
            "b.png": {"rejected": "False"},
            "c.png": {"rejected": "True"},
            "d.png": {},
        }
    ).rejected_stems()
    assert rejected == {"c"}
