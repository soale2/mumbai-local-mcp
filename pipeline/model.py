"""Define the train records and read them from the rail-view JSON file."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mumbai_local_mcp.timeutil import hhmm_to_min

# The importer names the railway and its own name of the line. The database uses one line id.
_LINE_BY_RAILWAY_LINE = {
    ("CR", "main"): "central",
    ("CR", "harbour"): "harbour",
    ("CR", "transharbour"): "trans_harbour",
    ("WR", "western"): "western",
}


@dataclass
class Stop:
    """One call of a train at a station. Times are minutes after midnight."""

    station: str
    arr: int | None
    dep: int | None


@dataclass
class TrainRecord:
    """One train with its timetable data and its stops in the order of the stations."""

    number: str
    code: str | None
    line: str
    direction: str
    direction_changes_at: str | None
    ac: bool
    non_ac_at_weekends: bool
    cars: int
    days: str
    ladies_special: bool
    stops: list[Stop]


def _minutes(value: int | str | None) -> int | None:
    return hhmm_to_min(value) if isinstance(value, str) else value


def load_railview_json(path: Path) -> list[TrainRecord]:
    """Read the trains from a rail-view JSON file."""
    document = json.loads(path.read_text(encoding="utf-8"))
    return [_train_from_json(item) for item in document["trains"]]


def load_start_dates(path: Path) -> dict[str, str]:
    """Read the timetable start date of each line, by line id, from a rail-view JSON file.

    If the PDFs of a line have different dates, use the oldest date.
    """
    document = json.loads(path.read_text(encoding="utf-8"))
    dates: dict[str, str] = {}
    for source in document["sources"]:
        line_id = _line_id(source, "timetable source")
        dates[line_id] = min(source["valid_from"], dates.get(line_id, source["valid_from"]))
    return dates


def _line_id(item: dict[str, Any], label: str) -> str:
    railway, line = item["railway"], item["line"]
    if (railway, line) not in _LINE_BY_RAILWAY_LINE:
        raise ValueError(f"{label}: unknown line {line!r} of railway {railway!r}")
    return _LINE_BY_RAILWAY_LINE[railway, line]


def _train_from_json(item: dict[str, Any]) -> TrainRecord:
    return TrainRecord(
        number=item["number"],
        code=item.get("code"),
        line=_line_id(item, f"train {item['number']}"),
        direction=item["direction"],
        direction_changes_at=item.get("direction_changes_at"),
        ac=item["ac"],
        non_ac_at_weekends=item["non_ac_at_weekends"],
        cars=item["cars"],
        days=item["days"],
        ladies_special=item["ladies_special"],
        stops=[Stop(name, _minutes(arr), _minutes(dep)) for name, arr, dep in item["stops"]],
    )
