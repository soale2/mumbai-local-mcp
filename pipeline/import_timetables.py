"""Parse the timetable PDFs of every line into rail-view JSON.

Usage:
    python -m pipeline.import_timetables --pdf-dir DIR --out FILE
        [--cr-effective YYYY-MM-DD] [--wr-effective YYYY-MM-DD]

The copied rail-view parser does the work. This module gives it the PDF folder.
Each PDF keeps the start date that the copied parser has for it. Give
--cr-effective or --wr-effective only to replace that date for the PDFs of one
railway, for example when your PDF is newer.
This module does not edit the copied code.
"""

import argparse
import json
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

from pipeline.vendor import railview_import as railview


def sources_with_dates(
    sources: tuple[railview.Source, ...], cr_effective: str | None, wr_effective: str | None
) -> tuple[railview.Source, ...]:
    """Return the sources. A given date replaces the start date for the sources of its railway.

    A source keeps its own start date when no date is given for its railway.
    """
    overrides = {"CR": cr_effective, "WR": wr_effective}
    return tuple(
        replace(source, valid_from=overrides[source.railway])
        if overrides[source.railway]
        else source
        for source in sources
    )


def present_sources(
    pdf_dir: Path, sources: tuple[railview.Source, ...]
) -> tuple[railview.Source, ...]:
    """Return the sources with a PDF in the folder. Print a note for each missing PDF."""
    present = []
    for source in sources:
        if (pdf_dir / source.file).is_file():
            present.append(source)
        else:
            print(f"  {source.file}: not found, skipped")
    return tuple(present)


def point_parser_at(pdf_dir: Path, sources: tuple[railview.Source, ...]) -> None:
    """Replace the fixed rail-view PDF folder and source list."""
    # The copied import_source and to_json read these module globals.
    railview.PDF_DIR = pdf_dir
    railview.SOURCES = sources


def parse_timetables(
    pdf_dir: Path, cr_effective: str | None = None, wr_effective: str | None = None
) -> dict[str, Any]:
    """Return the rail-view timetable document for the PDFs in the folder."""
    dated = sources_with_dates(railview.SOURCES, cr_effective, wr_effective)
    sources = present_sources(pdf_dir, dated)
    if not sources:
        raise railview.TimetableImportError(f"no timetable PDF found in {pdf_dir}")
    point_parser_at(pdf_dir, sources)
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
    parser.add_argument(
        "--pdf-dir", type=Path, required=True, help="folder with the timetable PDFs"
    )
    parser.add_argument(
        "--cr-effective",
        type=date.fromisoformat,
        default=None,
        help="replace the start date of the Central PDFs, YYYY-MM-DD",
    )
    parser.add_argument(
        "--wr-effective",
        type=date.fromisoformat,
        default=None,
        help="replace the start date of the Western PDFs, YYYY-MM-DD",
    )
    parser.add_argument("--out", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Run the import. Write the result to the JSON file."""
    args = parse_args(argv)
    try:
        document = parse_timetables(
            args.pdf_dir,
            args.cr_effective.isoformat() if args.cr_effective else None,
            args.wr_effective.isoformat() if args.wr_effective else None,
        )
    except railview.TimetableImportError as exc:
        sys.exit(f"import failed: {exc}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
    print(f"  wrote {args.out} ({len(document['trains'])} trains)")


if __name__ == "__main__":
    main()
