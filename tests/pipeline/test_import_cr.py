from pathlib import Path

import pytest

from pipeline.import_cr import main_line_sources, parse_main_line
from pipeline.vendor.railview_import import TimetableImportError


def test_main_line_sources_has_one_source_for_each_pdf():
    pdfs = [Path("a/cr_main_up.pdf"), Path("a/cr_main_dn.pdf")]
    sources = main_line_sources(pdfs, "2026-06-29")
    assert [source.file for source in sources] == ["cr_main_up.pdf", "cr_main_dn.pdf"]
    for source in sources:
        assert source.railway == "CR"
        assert source.line == "main"
        assert source.valid_from == "2026-06-29"
        assert source.direction is None


def test_parse_main_line_rejects_pdfs_in_two_folders(tmp_path):
    pdfs = [tmp_path / "one" / "a.pdf", tmp_path / "two" / "b.pdf"]
    with pytest.raises(TimetableImportError):
        parse_main_line(pdfs, "2026-06-29")
