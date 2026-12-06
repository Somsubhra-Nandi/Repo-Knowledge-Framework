"""Call graph resolution utilities."""

from dataclasses import dataclass


@dataclass
class ResolvedCall:
    callee_fqn: str
    confidence: float
    resolved: bool
    line: int


def _shared_prefix_len(left: str, right: str) -> int:
    """Number of leading dotted FQN segments two names have in common."""
    count = 0
    for left_part, right_part in zip(left.split("."), right.split(".")):
        if left_part != right_part:
            break
        count += 1
    return count


class CallResolver:
    """
    Resolves raw callee names from CallInfo into fully-qualified FQNs.

    Resolution strategy (try each in order, stop at first match):
    1. Exact FQN match
    2. Suffix match
    3. Attribute chain match with receiver stripping
    4. Import-resolved match
    5. Unresolved fallback

    When several FQNs match, the one sharing the longest dotted prefix with the
    caller (same class, then same module/file, then same package) wins; ties are
    broken alphabetically so the choice never depends on set iteration order.
    """

    def __init__(self, known_fqns: set[str], import_map: dict[str, str]) -> None:
        self._known_fqns = known_fqns
        self._import_map = import_map

    def _suffix_candidates(self, name: str) -> list[str]:
        suffix = f".{name}"
        return [fqn for fqn in self._known_fqns if fqn.endswith(suffix)]

    @staticmethod
    def _rank_candidates(candidates: list[str], caller_fqn: str) -> list[str]:
        return sorted(
            candidates,
            key=lambda fqn: (-_shared_prefix_len(fqn, caller_fqn), fqn),
        )

    def _build_from_candidates(
        self,
        candidates: list[str],
        line: int,
        caller_fqn: str = "",
    ) -> ResolvedCall | None:
        if not candidates:
            return None
        if len(candidates) == 1:
            return ResolvedCall(callee_fqn=candidates[0], confidence=1.0, resolved=True, line=line)
        best = self._rank_candidates(candidates, caller_fqn)[0]
        return ResolvedCall(callee_fqn=best, confidence=0.7, resolved=True, line=line)

    def resolve(self, callee_name: str, line: int, caller_fqn: str = "") -> ResolvedCall:
        """Resolve a single raw callee name to a ResolvedCall."""
        if callee_name in self._known_fqns:
            return ResolvedCall(callee_fqn=callee_name, confidence=1.0, resolved=True, line=line)

        suffix_match = self._build_from_candidates(
            self._suffix_candidates(callee_name), line, caller_fqn
        )
        if suffix_match is not None:
            return suffix_match

        if "." in callee_name:
            parts = callee_name.split(".")
            if len(parts) >= 2:
                stripped = ".".join(parts[1:])
                stripped_candidates = self._suffix_candidates(stripped)
                if stripped_candidates:
                    return ResolvedCall(
                        callee_fqn=self._rank_candidates(stripped_candidates, caller_fqn)[0],
                        confidence=0.9,
                        resolved=True,
                        line=line,
                    )

                receiver = parts[0]
                if receiver in self._import_map:
                    return ResolvedCall(
                        callee_fqn=callee_name,
                        confidence=0.7,
                        resolved=True,
                        line=line,
                    )

        return ResolvedCall(
            callee_fqn=f"unresolved.{callee_name}",
            confidence=0.2,
            resolved=False,
            line=line,
        )
