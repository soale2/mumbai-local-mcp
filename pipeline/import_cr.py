"""Parse the timetable PDFs for the Central main line into rail-view JSON.

Usage:
    python -m pipeline.import_cr --pdf PATH [--pdf PATH] --effective YYYY-MM-DD --out FILE

The copied rail-view parser does the work. This module gives it the PDF paths.
This module does not edit the copied code.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pipeline.vendor import railview_import as railview


def main_line_sources(pdfs: list[Path], effective: str) -> tuple[railview.Source, ...]:
    """Return one rail-view source for each PDF of the Central main line.

    The direction is None, so the parser finds the direction of each page from its station order.
    """
    return tuple(
        railview.Source(
            file=pdf.name,
            url="",
            railway="CR",
            line="main",
            valid_from=effective,
            direction=None,
        )
        for pdf in pdfs
    )


def point_parser_at(pdf_dir: Path, sources: tuple[railview.Source, ...]) -> None:
    """Replace the fixed rail-view PDF folder and source list."""
    # The copied import_source and to_json read these module globals.
    railview.PDF_DIR = pdf_dir
    railview.SOURCES = sources


def parse_main_line(pdfs: list[Path], effective: str) -> dict[str, Any]:
    """Return the rail-view timetable document for the PDFs."""
    pdf_dirs = {pdf.resolve().parent for pdf in pdfs}
    if len(pdf_dirs) != 1:
        raise railview.TimetableImportError("put all the PDFs in one folder")
    sources = main_line_sources(pdfs, effective)
    point_parser_at(pdf_dirs.pop(), sources)
    trains: list[railview.ParsedTrain] = []
    outside: list[railview.OutsideStations] = []
    for source in sources:
        parsed, beyond = railview.import_source(source)
        print(f"  {source.file}: {len(parsed)} trains")
        trains.extend(parsed)
        outside.extend(beyond)
    return railview.to_json(railview.stitch_split_trains(trains), outside)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, action="append", required=True)
    parser.add_argument("--effective", required=True, help="date the timetable starts, YYYY-MM-DD")
    parser.add_argument("--out", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Run the import. Write the result to the JSON file."""
    args = parse_args(argv)
    try:
        document = parse_main_line(args.pdf, args.effective)
    except railview.TimetableImportError as exc:
        sys.exit(f"import failed: {exc}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
    print(f"  wrote {args.out} ({len(document['trains'])} trains)")


if __name__ == "__main__":
    main()
