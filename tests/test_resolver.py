import os
import random
import subprocess
import sys
from pathlib import Path

from graphrag.graph.resolver import CallResolver

CANDIDATES = [
    "pkg.alpha.save",
    "pkg.beta.save",
    "pkg.gamma.Repo.save",
    "pkg.delta.save",
    "other.zeta.save",
]


def test_prefers_candidate_in_callers_module() -> None:
    resolver = CallResolver(set(CANDIDATES), {})
    result = resolver.resolve("save", line=3, caller_fqn="pkg.delta.handler")
    assert result.callee_fqn == "pkg.delta.save"
    assert result.confidence == 0.7


def test_prefers_candidate_in_callers_class() -> None:
    resolver = CallResolver(set(CANDIDATES), {})
    result = resolver.resolve("self.save", line=3, caller_fqn="pkg.gamma.Repo.flush")
    assert result.callee_fqn == "pkg.gamma.Repo.save"
    assert result.confidence == 0.9


def test_falls_back_to_alphabetical_when_no_module_match() -> None:
    resolver = CallResolver(set(CANDIDATES), {})
    result = resolver.resolve("save", line=3, caller_fqn="unrelated.mod.fn")
    assert result.callee_fqn == "other.zeta.save"


def test_same_answer_regardless_of_set_construction_order() -> None:
    rng = random.Random(1234)
    answers = set()
    for _ in range(200):
        shuffled = CANDIDATES[:]
        rng.shuffle(shuffled)
        resolver = CallResolver(set(shuffled), {})
        answers.add(
            (
                resolver.resolve("save", line=1, caller_fqn="pkg.beta.caller").callee_fqn,
                resolver.resolve("save", line=1).callee_fqn,
                resolver.resolve("obj.save", line=1, caller_fqn="pkg.alpha.x").callee_fqn,
            )
        )
    assert answers == {("pkg.beta.save", "other.zeta.save", "pkg.alpha.save")}


def test_same_answer_across_processes_with_different_hash_seeds() -> None:
    """Set iteration order of str changes with PYTHONHASHSEED; the pick must not."""
    script = (
        "from graphrag.graph.resolver import CallResolver\n"
        f"r = CallResolver(set({CANDIDATES!r}), {{}})\n"
        "print(r.resolve('save', 1).callee_fqn, r.resolve('self.save', 1).callee_fqn)\n"
    )
    repo_root = Path(__file__).resolve().parent.parent
    outputs = set()
    for seed in range(8):
        env = {**os.environ, "PYTHONHASHSEED": str(seed), "PYTHONPATH": str(repo_root)}
        completed = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        outputs.add(completed.stdout.strip())
    assert outputs == {"other.zeta.save other.zeta.save"}
