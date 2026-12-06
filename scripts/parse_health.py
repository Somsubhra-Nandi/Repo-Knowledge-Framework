"""
Parse health report.

For each repository, counts the files the ingestion walker finds, how many
`parse_file` handles without raising, how many raise, and how many produce a
Tree-sitter tree containing ERROR or MISSING nodes, broken down by language
and extension.

Usage:
    python scripts/parse_health.py REPO [REPO ...] [--json out.json] [--show-errors N]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tree_sitter import Node

from graphrag.ingestion.walker import RepoWalker
from graphrag.parser.factory import get_parser, parse_file
from graphrag.parser.languages import EXT_MAP


def _count_error_nodes(root: Node) -> tuple[int, int]:
    """Return (ERROR node count, MISSING node count) for a tree."""
    errors = missing = 0
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type == "ERROR":
            errors += 1
        elif node.is_missing:
            missing += 1
        if node.has_error:
            stack.extend(node.children)
    return errors, missing


def _empty_bucket() -> dict[str, int]:
    return {"found": 0, "parsed": 0, "failed": 0, "with_error_nodes": 0}


def analyze_repo(repo_root: str) -> dict:
    files = RepoWalker(repo_root).discover()
    by_language: dict[str, dict[str, int]] = defaultdict(_empty_bucket)
    by_extension: dict[str, dict[str, int]] = defaultdict(_empty_bucket)
    failures: list[dict[str, str]] = []
    error_files: list[dict] = []

    for file_path in files:
        extension = Path(file_path).suffix
        language = EXT_MAP[extension]
        buckets = (by_language[language], by_extension[extension])
        for bucket in buckets:
            bucket["found"] += 1

        try:
            parse_file(file_path)
        except Exception as exc:  # noqa: BLE001
            for bucket in buckets:
                bucket["failed"] += 1
            failures.append({"file": file_path, "error": f"{type(exc).__name__}: {exc}"[:200]})
            continue
        for bucket in buckets:
            bucket["parsed"] += 1

        tree = get_parser(file_path).parse(Path(file_path).read_bytes())
        if tree.root_node.has_error:
            error_count, missing_count = _count_error_nodes(tree.root_node)
            for bucket in buckets:
                bucket["with_error_nodes"] += 1
            error_files.append(
                {
                    "file": Path(file_path).relative_to(Path(repo_root).resolve()).as_posix(),
                    "error_nodes": error_count,
                    "missing_nodes": missing_count,
                }
            )

    totals = _empty_bucket()
    for bucket in by_language.values():
        for key in totals:
            totals[key] += bucket[key]

    return {
        "repo": repo_root,
        "totals": totals,
        "by_language": dict(sorted(by_language.items())),
        "by_extension": dict(sorted(by_extension.items())),
        "failures": failures,
        "error_files": sorted(error_files, key=lambda item: item["file"]),
    }


def _print_table(title: str, rows: dict[str, dict[str, int]]) -> None:
    print(f"  {title:<12} {'found':>7} {'parsed':>7} {'failed':>7} {'ERROR/MISSING':>14}")
    for key, row in rows.items():
        print(
            f"  {key:<12} {row['found']:>7} {row['parsed']:>7} {row['failed']:>7} "
            f"{row['with_error_nodes']:>14}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("repos", nargs="+")
    parser.add_argument("--json", help="Write full results (incl. per-file lists) to this path")
    parser.add_argument("--show-errors", type=int, default=10, help="List up to N files with error nodes")
    args = parser.parse_args()

    reports = []
    for repo in args.repos:
        report = analyze_repo(repo)
        reports.append(report)
        totals = report["totals"]
        print(f"\n== {repo}")
        print(
            f"  found={totals['found']} parsed={totals['parsed']} failed={totals['failed']} "
            f"with ERROR/MISSING nodes={totals['with_error_nodes']}"
        )
        _print_table("language", report["by_language"])
        _print_table("extension", report["by_extension"])
        for failure in report["failures"][: args.show_errors]:
            print(f"  FAILED {failure['file']}: {failure['error']}")
        for item in report["error_files"][: args.show_errors]:
            print(
                f"  ERROR-NODES {item['file']} "
                f"(ERROR={item['error_nodes']}, MISSING={item['missing_nodes']})"
            )

    if args.json:
        Path(args.json).write_text(json.dumps(reports, indent=2), encoding="utf-8")
        print(f"\nWrote {args.json}")


if __name__ == "__main__":
    main()
