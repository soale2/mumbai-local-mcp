import pytest

from pipeline import import_timetables
from pipeline.import_timetables import parse_timetables, present_sources, sources_with_dates
from pipeline.vendor import railview_import as railview
from pipeline.vendor.railview_import import TimetableImportError


def test_sources_with_dates_use_the_date_of_the_railway_of_each_source():
    sources = sources_with_dates(railview.SOURCES, "2026-06-29", "2026-07-01")
    assert {source.railway for source in sources} == {"CR", "WR"}
    for source in sources:
        expected = "2026-06-29" if source.railway == "CR" else "2026-07-01"
        assert source.valid_from == expected


def test_sources_without_dates_keep_the_date_of_each_source():
    assert sources_with_dates(railview.SOURCES, None, None) == railview.SOURCES


def test_one_date_changes_only_the_sources_of_its_railway():
    sources = sources_with_dates(railview.SOURCES, "2030-01-01", None)
    for new, old in zip(sources, railview.SOURCES, strict=True):
        if old.railway == "CR":
            assert new.valid_from == "2030-01-01"
        else:
            assert new == old


def test_present_sources_skips_and_reports_a_missing_pdf(tmp_path, capsys):
    first, second = railview.SOURCES[:2]
    (tmp_path / first.file).write_bytes(b"")
    assert present_sources(tmp_path, (first, second)) == (first,)
    assert f"{second.file}: not found, skipped" in capsys.readouterr().out


def test_parse_timetables_rejects_a_folder_without_pdfs(tmp_path):
    with pytest.raises(TimetableImportError):
        parse_timetables(tmp_path, "2026-06-29", "2026-07-01")


def test_parse_timetables_parses_only_the_present_pdfs(tmp_path, monkeypatch):
    present = railview.SOURCES[0]
    (tmp_path / present.file).write_bytes(b"")
    parsed_files: list[str] = []

    def fake_import_source(source):
        parsed_files.append(source.file)
        return [], []

    monkeypatch.setattr(railview, "import_source", fake_import_source)
    monkeypatch.setattr(railview, "to_json", lambda trains, outside: {"trains": trains})
    monkeypatch.setattr(import_timetables.railview, "PDF_DIR", railview.PDF_DIR)
    monkeypatch.setattr(import_timetables.railview, "SOURCES", railview.SOURCES)
    parse_timetables(tmp_path, "2026-06-29", "2026-07-01")
    assert parsed_files == [present.file]


def test_main_rejects_a_bad_date(tmp_path):
    arguments = [
        "--pdf-dir",
        str(tmp_path),
        "--cr-effective",
        "not-a-date",
        "--wr-effective",
        "2026-07-01",
        "--out",
        str(tmp_path / "out.json"),
    ]
    with pytest.raises(SystemExit) as exit_info:
        import_timetables.main(arguments)
    assert exit_info.value.code == 2
