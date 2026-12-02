"""Offline audit of an explicit synthetic, completed observation snapshot."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys


def report(diagnostics, count, complete=False):
    diagnostics.sort(key=lambda item: json.dumps(item, sort_keys=True))
    return {"diagnostics": diagnostics, "graph_complete": complete,
            "observation_count": count, "ok": not diagnostics}


def audit(snapshot):
    """Validate fields first; withhold graph claims on incomplete input."""
    if not isinstance(snapshot, list):
        return report([{"code": "invalid_snapshot"}], 0)
    diagnostics = []
    for record in snapshot:
        if not isinstance(record, dict):
            diagnostics.append({"code": "invalid_observation"})
            continue
        identity = {"id": record["id"]} if isinstance(record.get("id"), str) else {}
        for field, suffix in (("id", "observation_id"), ("traceId", "trace_id"),
                              ("parentObservationId", "parent_observation_id")):
            if field not in record:
                diagnostics.append({"code": "missing_" + suffix, **identity})
            elif field == "traceId" and record[field] is None:
                diagnostics.append({"code": "unsupported_null_trace_id", **identity})
            elif field == "parentObservationId" and record[field] is None:
                continue
            elif not isinstance(record[field], str):
                diagnostics.append({"code": "invalid_" + suffix, **identity})
    if diagnostics:
        return report(diagnostics, len(snapshot))

    counts = Counter(record["id"] for record in snapshot)
    for identity, count in counts.items():
        if count > 1:
            diagnostics.append({"code": "duplicate_observation_id", "id": identity,
                                "count": count})
    if diagnostics:
        return report(diagnostics, len(snapshot))

    records = {record["id"]: record for record in snapshot}
    edges = {}
    for identity, record in records.items():
        parent = record["parentObservationId"]
        if parent is None:
            continue
        if parent not in records:
            diagnostics.append({"code": "orphan_parent", "id": identity,
                                "parentObservationId": parent})
        else:
            edges[identity] = parent
            if record["traceId"] != records[parent]["traceId"]:
                diagnostics.append({"code": "cross_trace_parent", "id": identity,
                                    "parentObservationId": parent})

    # A functional graph permits iterative, linear traversal without recursion.
    done = set()
    for start in sorted(records):
        path = []
        positions = {}
        current = start
        while current not in done and current not in positions:
            positions[current] = len(path)
            path.append(current)
            if current not in edges:
                break
            current = edges[current]
        else:
            if current in positions:
                diagnostics.append({"code": "parent_cycle",
                                    "ids": sorted(path[positions[current]:])})
        done.update(path)
    return report(diagnostics, len(snapshot), complete=True)


def reject_constant(_value):
    raise ValueError("Non-JSON numeric constant")


def unique_keys(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError("Duplicate JSON object key")
        record[key] = value
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", help="explicit synthetic JSON array file")
    args = parser.parse_args(argv)
    try:
        with Path(args.snapshot).open(encoding="utf-8") as source:
            snapshot = json.load(source, parse_constant=reject_constant,
                                 object_pairs_hook=unique_keys)
        result = audit(snapshot)
    except (ValueError, RecursionError):
        result = report([{"code": "invalid_json"}], 0)
    except OSError:
        result = report([{"code": "input_read_error"}], 0)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
