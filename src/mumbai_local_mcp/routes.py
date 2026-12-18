"""Plan a trip between two stations across lines and branches."""

import heapq
import sqlite3
from dataclasses import dataclass
from itertools import pairwise
from typing import NamedTuple

from mumbai_local_mcp.db import line_paths, station_name

TRANSFER_COST = 6

PathKey = tuple[str, str]
State = tuple[str, str, str]
Cost = tuple[int, int]
ChangeRank = tuple[bool, int, str]


@dataclass
class Leg:
    """A part of a trip on one branch of one line, without a change."""

    line: str
    branch: str
    board: str
    alight: str
    stops: int


@dataclass
class RoutePlan:
    """A trip from one station to another station, with the stations where you change."""

    legs: list[Leg]
    changes: list[str]
    total_stops: int


@dataclass
class _Segment:
    path: PathKey
    stations: list[str]


class _Rank(NamedTuple):
    # The tuples are in sorted order, so a trip and its return have the same rank.
    cost: Cost
    minor_changes: int
    changes: tuple[ChangeRank, ...]
    paths: tuple[PathKey, ...]


@dataclass
class _Network:
    paths: dict[PathKey, list[str]]
    paths_at: dict[str, list[PathKey]]
    interchanges: set[str]


def plan_route(conn: sqlite3.Connection, from_id: str, to_id: str) -> RoutePlan | None:
    """Return the trip with the lowest cost between two stations.

    Each station travelled costs 1. Each change costs TRANSFER_COST.
    When two trips have the same cost, prefer fewer changes. Then prefer changes
    at interchange stations, and then at the stations with the most branches.

    Returns:
        The trip, or None when no trip connects the two stations.
    """
    network = _network(conn)
    states = _best_states(network, from_id, to_id)
    if states is None:
        return None
    line_names = {row["id"]: row["name"] for row in conn.execute("SELECT id, name FROM lines")}
    legs = [_leg(conn, segment, network.paths, line_names) for segment in _segments(states)]
    return RoutePlan(
        legs=legs,
        changes=[leg.board for leg in legs[1:]],
        total_stops=sum(leg.stops for leg in legs),
    )


def _network(conn: sqlite3.Connection) -> _Network:
    paths = line_paths(conn)
    paths_at: dict[str, list[PathKey]] = {}
    for key, stations in paths.items():
        for station_id in stations:
            paths_at.setdefault(station_id, []).append(key)
    rows = conn.execute("SELECT id FROM stations WHERE interchange = 1")
    return _Network(paths, paths_at, {row["id"] for row in rows})


def _best_states(network: _Network, from_id: str, to_id: str) -> list[State] | None:
    best: dict[State, _Rank] = {
        (from_id, *key): _Rank((0, 0), 0, (), (key,)) for key in network.paths_at.get(from_id, [])
    }
    previous: dict[State, State] = {}
    queue = [(rank, state) for state, rank in best.items()]
    heapq.heapify(queue)
    while queue:
        rank, state = heapq.heappop(queue)
        if rank > best[state]:
            continue
        if state[0] == to_id:
            return _walk_back(previous, state)
        for neighbour, new_rank in _rides(network, state, rank) + _changes(network, state, rank):
            if neighbour not in best or new_rank < best[neighbour]:
                best[neighbour] = new_rank
                previous[neighbour] = state
                heapq.heappush(queue, (new_rank, neighbour))
    return None


def _rides(network: _Network, state: State, rank: _Rank) -> list[tuple[State, _Rank]]:
    station_id, line_id, branch = state
    stations = network.paths[(line_id, branch)]
    index = stations.index(station_id)
    cost, changes = rank.cost
    new_rank = rank._replace(cost=(cost + 1, changes))
    return [
        ((stations[near], line_id, branch), new_rank)
        for near in (index - 1, index + 1)
        if 0 <= near < len(stations)
    ]


def _changes(network: _Network, state: State, rank: _Rank) -> list[tuple[State, _Rank]]:
    station_id, line_id, branch = state
    keys = network.paths_at[station_id]
    is_minor = station_id not in network.interchanges
    change = (is_minor, -len(keys), station_id)
    cost, changes = rank.cost
    new_rank = rank._replace(
        cost=(cost + TRANSFER_COST, changes + 1),
        minor_changes=rank.minor_changes + is_minor,
        changes=tuple(sorted((*rank.changes, change))),
    )
    return [
        ((station_id, *key), new_rank._replace(paths=tuple(sorted((*rank.paths, key)))))
        for key in keys
        if key != (line_id, branch)
    ]


def _walk_back(previous: dict[State, State], state: State) -> list[State]:
    states = [state]
    while states[-1] in previous:
        states.append(previous[states[-1]])
    return states[::-1]


def _segments(states: list[State]) -> list[_Segment]:
    segments: list[_Segment] = []
    for station_id, line_id, branch in states:
        if segments and segments[-1].path == (line_id, branch):
            segments[-1].stations.append(station_id)
        else:
            segments.append(_Segment((line_id, branch), [station_id]))
    return [segment for segment in segments if len(segment.stations) > 1]


def _shortest_branch(segment: _Segment, paths: dict[PathKey, list[str]]) -> str:
    # Branches share a trunk. The shortest branch is the clearest name for a trip on the trunk.
    _, shortest = min(
        (len(path), branch)
        for (line_id, branch), path in paths.items()
        if line_id == segment.path[0] and _runs_in_one_direction(segment.stations, path)
    )
    return shortest


def _runs_in_one_direction(stations: list[str], path: list[str]) -> bool:
    if not all(station_id in path for station_id in stations):
        return False
    positions = [path.index(station_id) for station_id in stations]
    return {b - a for a, b in pairwise(positions)} in ({1}, {-1})


def _leg(
    conn: sqlite3.Connection,
    segment: _Segment,
    paths: dict[PathKey, list[str]],
    line_names: dict[str, str],
) -> Leg:
    return Leg(
        line=line_names[segment.path[0]],
        branch=_shortest_branch(segment, paths),
        board=station_name(conn, segment.stations[0]),
        alight=station_name(conn, segment.stations[-1]),
        stops=len(segment.stations) - 1,
    )
