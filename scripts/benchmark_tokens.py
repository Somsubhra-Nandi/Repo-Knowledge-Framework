"""
Token benchmark: graph (MCP tool output) vs. baseline (files a developer would open).

For every question in scripts/benchmark_questions.py:
  graph    = the text the MCP server returns for each tool call that answers it,
             obtained through FastMCP's own call_tool (the exact text an agent receives).
  baseline = full contents of the files containing the subject and the functions in
             the ground-truth answer (not the whole repo).

Tokens are counted with tiktoken's cl100k_base encoding. That is OpenAI's tokenizer,
so counts for Claude are approximate.

Prerequisites (repo must be ingested under the repo_id used here):
    graphrag ingest tests/fixtures/fullstack_app --repo-id bench_fixture
    graphrag ingest .bench/repos/full-stack-fastapi-template --repo-id bench_fastapi_tpl
    graphrag ingest .bench/repos/flask --repo-id bench_flask

Usage:
    python scripts/benchmark_tokens.py [--repos fixture flask ...] [--dump DIR] [--json out.json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import tiktoken
from dotenv import load_dotenv

from graphrag.ingestion.walker import RepoWalker
from scripts.benchmark_questions import REPOS

load_dotenv()

ENCODING = tiktoken.get_encoding("cl100k_base")
TOKENIZER_NOTE = (
    "Tokenizer: tiktoken cl100k_base (OpenAI). Counts for Claude's tokenizer are approximate."
)


def count_tokens(text: str) -> int:
    return len(ENCODING.encode(text, disallowed_special=()))


def _module_prefix(repo_root: Path, relative_file: str) -> str:
    # Mirrors graphrag.parser.factory.parse_file: module = absolute path without suffix, "/" -> "."
    absolute = (repo_root / relative_file).resolve()
    return absolute.with_suffix("").as_posix().replace("/", ".")


def expand_fqns(value: Any, repo_root: Path) -> Any:
    """Expand "@rel/path.py::Name" into the absolute-path FQN the ingester produces."""
    if isinstance(value, str) and value.startswith("@"):
        relative_file, name = value[1:].split("::", 1)
        return f"{_module_prefix(repo_root, relative_file)}.{name}"
    if isinstance(value, dict):
        return {key: expand_fqns(item, repo_root) for key, item in value.items()}
    return value


def resolve_baseline_files(spec: list[str] | str, repo_root: Path) -> list[str]:
    if isinstance(spec, list):
        return spec
    if spec.startswith("IMPORTERS:"):
        package = spec.split(":", 1)[1]
        pattern = re.compile(rf"^\s*(from|import)\s+{re.escape(package)}\b", re.MULTILINE)
        files = []
        for path in RepoWalker(str(repo_root)).discover():
            if path.endswith(".py") and pattern.search(Path(path).read_text(encoding="utf-8")):
                files.append(Path(path).relative_to(repo_root.resolve()).as_posix())
        return files
    raise ValueError(f"Unknown baseline spec: {spec}")


def baseline_context(files: list[str], repo_root: Path) -> str:
    parts = []
    for relative_file in files:
        content = (repo_root / relative_file).read_text(encoding="utf-8")
        parts.append(f"=== {relative_file} ===\n{content}\n")
    return "".join(parts)


async def call_tool_text(name: str, arguments: dict[str, Any]) -> str:
    from graphrag.mcp.server import mcp

    result = await mcp.call_tool(name, arguments)
    # mcp>=1.10 returns (content_blocks, structured); older versions return the blocks only.
    blocks = result[0] if isinstance(result, tuple) else result
    return "\n".join(block.text for block in blocks if hasattr(block, "text"))


async def graph_context(calls: list[tuple[str, dict]], repo_root: Path, repo_id: str) -> str:
    outputs = []
    for tool_name, kwargs in calls:
        arguments = {**expand_fqns(kwargs, repo_root), "repo_id": repo_id}
        outputs.append(await call_tool_text(tool_name, arguments))
    return "\n".join(outputs)


def _summary(values: list[float]) -> str:
    return (
        f"median {statistics.median(values):.1f}%, "
        f"range {min(values):.1f}% to {max(values):.1f}%"
    )


async def run(repo_names: list[str], dump_dir: Path | None) -> dict[str, Any]:
    from graphrag.mcp.server import mcp

    if type(mcp).__module__.startswith("graphrag"):
        raise SystemExit("The real MCP SDK is not installed (pip install 'mcp[cli]>=1.0.0,<2').")

    report: dict[str, Any] = {"tokenizer": "cl100k_base", "repos": {}}
    for repo_name in repo_names:
        config = REPOS[repo_name]
        repo_root = (PROJECT_ROOT / config["path"]).resolve()
        rows = []
        for question in config["questions"]:
            files = resolve_baseline_files(question["baseline_files"], repo_root)
            graph_text = await graph_context(question["calls"], repo_root, config["repo_id"])
            base_text = baseline_context(files, repo_root)
            graph_tokens = count_tokens(graph_text)
            base_tokens = count_tokens(base_text)
            rows.append(
                {
                    "id": question["id"],
                    "question": question["question"],
                    "tools": [name for name, _ in question["calls"]],
                    "baseline_file_count": len(files),
                    "graph_tokens": graph_tokens,
                    "baseline_tokens": base_tokens,
                    "reduction_pct": round((1 - graph_tokens / base_tokens) * 100, 1),
                    "verdict": question["verdict"][0],
                    "verdict_note": question["verdict"][1],
                }
            )
            if dump_dir is not None:
                out = dump_dir / repo_name
                out.mkdir(parents=True, exist_ok=True)
                (out / f"{question['id']}.graph.json").write_text(graph_text, encoding="utf-8")
                (out / f"{question['id']}.baseline_files.txt").write_text(
                    "\n".join(files) + "\n", encoding="utf-8"
                )
        report["repos"][repo_name] = {"path": config["path"], "repo_id": config["repo_id"], "rows": rows}
    return report


def print_report(report: dict[str, Any]) -> None:
    print(TOKENIZER_NOTE)
    for repo_name, data in report["repos"].items():
        rows = data["rows"]
        print(f"\n== {repo_name} ({data['path']}, repo_id={data['repo_id']})")
        print(
            f"  {'id':<5} {'graph':>7} {'baseline':>9} {'files':>5} {'reduction':>10}  "
            f"{'verdict*':<8} tools"
        )
        for row in rows:
            print(
                f"  {row['id']:<5} {row['graph_tokens']:>7} {row['baseline_tokens']:>9} "
                f"{row['baseline_file_count']:>5} {row['reduction_pct']:>9.1f}%  "
                f"{row['verdict']:<8} {', '.join(row['tools'])}"
            )
        reductions = [row["reduction_pct"] for row in rows]
        correct = [row["reduction_pct"] for row in rows if row["verdict"] == "correct"]
        print(f"  reduction, all {len(rows)} questions: {_summary(reductions)}")
        if correct:
            print(f"  reduction, {len(correct)} answered correctly: {_summary(correct)}")
    print("\n* verdict = manual review of graph output vs. ground truth (benchmark_questions.py)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--repos", nargs="+", default=list(REPOS), choices=list(REPOS))
    parser.add_argument("--dump", type=Path, help="Write each graph output and baseline file list here")
    parser.add_argument("--json", type=Path, help="Write the results as JSON")
    args = parser.parse_args()

    report = asyncio.run(run(args.repos, args.dump))
    print_report(report)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
