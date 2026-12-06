"""
Draw a reproducible, confidence-stratified sample of CALLS edges for manual review.

Edges are read from Neo4j for one repo_id, sorted deterministically, grouped by
confidence, and sampled with random.Random(seed). For each edge the script prints
the caller, the callee FQN and the source line the edge points at, so a reviewer
can mark it correct / wrong / unclear.

Usage:
    python scripts/sample_call_edges.py --repo-id bench_flask --repo-root .bench/repos/flask \\
        [--total 50] [--seed 20261206] [--json sample.json]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from graphrag.mcp.server import _run_records_read_only

LEVELS = (1.0, 0.9, 0.7, 0.2)


def fetch_edges(repo_id: str) -> list[dict]:
    # query_graph_raw caps output at 100 rows, so use the same read-only runner directly.
    rows = _run_records_read_only(
        """
        MATCH (a:Method {repo_id: $repo_id})-[r:CALLS]->(b:Method {repo_id: $repo_id})
        RETURN a.fqn AS caller, a.file AS file, r.line AS line,
               b.fqn AS callee, b.file AS callee_file, b.line AS callee_line,
               r.confidence AS confidence
        """,
        repo_id=repo_id,
    )
    if isinstance(rows, dict):
        raise SystemExit(rows["error"])
    return sorted(rows, key=lambda row: (row["caller"], row["callee"], row["line"] or 0))


def allocate(total: int, levels: tuple[float, ...]) -> dict[float, int]:
    base, extra = divmod(total, len(levels))
    return {level: base + (1 if index < extra else 0) for index, level in enumerate(levels)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--repo-id", required=True)
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--total", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261206)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()

    edges = fetch_edges(args.repo_id)
    by_level: dict[float, list[dict]] = defaultdict(list)
    for edge in edges:
        by_level[round(float(edge["confidence"]), 2)].append(edge)

    print(f"{len(edges)} CALLS edges in repo_id={args.repo_id}")
    for level in LEVELS:
        print(f"  confidence {level}: {len(by_level[level])}")

    rng = random.Random(args.seed)
    sample = []
    for level, count in allocate(args.total, LEVELS).items():
        sample.extend(rng.sample(by_level[level], count))

    repo_root = Path(args.repo_root).resolve()
    print(f"\nSample of {len(sample)} (seed {args.seed}):")
    for index, edge in enumerate(sample, start=1):
        file_path = Path(edge["file"])
        source_line = ""
        if file_path.exists() and edge["line"]:
            source_line = file_path.read_text(encoding="utf-8").splitlines()[edge["line"] - 1].strip()
        edge["source_line"] = source_line
        edge["id"] = f"E{index:02d}"
        rel = file_path.resolve().relative_to(repo_root).as_posix() if file_path.exists() else edge["file"]
        edge["rel_file"] = rel
        print(f"\n{edge['id']} conf={edge['confidence']} {rel}:{edge['line']}")
        print(f"   caller: {edge['caller']}")
        print(f"   callee: {edge['callee']}")
        print(f"   source: {source_line}")

    if args.json:
        args.json.write_text(json.dumps(sample, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
