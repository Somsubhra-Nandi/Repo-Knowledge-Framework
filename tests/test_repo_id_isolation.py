import os
from collections.abc import Generator
from pathlib import Path

import pytest
from neo4j import Driver

from graphrag.graph.writer import Neo4jWriter
from graphrag.ingestion.walker import RepoWalker
from graphrag.mcp.server import (
    explore_architecture,
    find_endpoints,
    query_graph_raw,
    search_ontology,
)
from graphrag.parser.factory import parse_file

FIXTURES = Path(__file__).parent / "fixtures"
REPO_A = "isolation_test_a"
REPO_B = "isolation_test_b"


def _ingest(root: Path, repo_id: str) -> int:
    writer = Neo4jWriter(
        uri=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        username=os.getenv("NEO4J_USERNAME", "neo4j"),
        password=os.getenv("NEO4J_PASSWORD", "neo4j_password"),
        repo_id=repo_id,
    )
    files = RepoWalker(str(root)).discover()
    try:
        for file_path in files:
            writer.ingest_file(parse_file(file_path, repo_id))
    finally:
        writer.close()
    return len(files)


@pytest.fixture(scope="module")
def two_repos(neo4j_driver: Driver) -> Generator[tuple[int, int], None, None]:
    def _cleanup() -> None:
        with neo4j_driver.session() as session:
            session.run(
                "MATCH (n) WHERE n.repo_id IN $ids DETACH DELETE n", ids=[REPO_A, REPO_B]
            )

    _cleanup()
    count_a = _ingest(FIXTURES / "fullstack_app", REPO_A)
    count_b = _ingest(FIXTURES / "mini_repo", REPO_B)
    yield count_a, count_b
    _cleanup()


def _parsed_file_count(repo_id: str) -> int:
    # Import targets are stored as placeholder File nodes with no language; skip them.
    languages = explore_architecture(repo_id=repo_id)["languages"]
    return sum(count for language, count in languages.items() if language != "unknown")


def test_explore_architecture_counts_only_requested_repo(two_repos: tuple[int, int]) -> None:
    count_a, count_b = two_repos
    assert _parsed_file_count(REPO_A) == count_a
    assert _parsed_file_count(REPO_B) == count_b


def test_find_endpoints_filters_by_repo(two_repos: tuple[int, int]) -> None:
    endpoints_a = find_endpoints(repo_id=REPO_A)["endpoints"]
    assert endpoints_a, "fullstack fixture should expose endpoints"
    assert all("fullstack_app" in endpoint["file"] for endpoint in endpoints_a)
    assert find_endpoints(repo_id=REPO_B)["count"] == 0


def test_search_ontology_filters_by_repo(two_repos: tuple[int, int]) -> None:
    results = search_ontology("mini_repo", repo_id=REPO_A)["results"]
    assert results == []
    assert search_ontology("mini_repo", repo_id=REPO_B)["count"] > 0


def test_query_graph_raw_exposes_repo_id_parameter(two_repos: tuple[int, int]) -> None:
    result = query_graph_raw(
        "MATCH (f:File {repo_id: $repo_id}) WHERE f.checksum IS NOT NULL RETURN count(f) AS n",
        repo_id=REPO_B,
    )
    assert result["results"] == [{"n": two_repos[1]}]
