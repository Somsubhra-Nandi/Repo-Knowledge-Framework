import os
from pathlib import Path
from unittest.mock import MagicMock, patch


def _target_path(name: str) -> Path:
    target_dir = Path("tests") / ".tmp_sync"
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir / name


def _cleanup_target(target: Path) -> None:
    target.unlink(missing_ok=True)
    target.parent.rmdir()


def test_validate_syntax_rejects_broken_python() -> None:
    from graphrag.graph.sync import validate_syntax

    errors = validate_syntax("test.py", "def broken(:\n    pass")
    assert len(errors) > 0


def test_validate_syntax_accepts_valid_python() -> None:
    from graphrag.graph.sync import validate_syntax

    errors = validate_syntax("test.py", "def valid():\n    return True\n")
    assert errors == []


def test_validate_syntax_accepts_unsupported_extension() -> None:
    from graphrag.graph.sync import validate_syntax

    errors = validate_syntax("file.unknown", "any content here")
    assert errors == []


def test_safe_write_file_rejects_syntax_errors() -> None:
    from graphrag.graph.sync import safe_write_file

    target = _target_path("reject.py")
    try:
        result = safe_write_file(str(target), "def broken(:\n    pass")
        assert result.success is False
        assert len(result.syntax_errors) > 0
        assert not target.exists()
    finally:
        _cleanup_target(target)


def test_safe_write_file_writes_valid_content() -> None:
    from graphrag.graph.sync import safe_write_file

    target = _target_path("valid.py")
    try:
        with patch("graphrag.graph.sync.auto_sync_graph") as mock_sync:
            mock_sync.return_value = MagicMock(
                nodes_added=1,
                nodes_removed=0,
                nodes_updated=0,
                edges_added=0,
                git_sha="abc123",
            )
            result = safe_write_file(
                str(target), "def valid():\n    return True\n", repo_root=Path.cwd()
            )
        assert result.success is True
        assert target.exists()
        assert target.read_text() == "def valid():\n    return True\n"
    finally:
        _cleanup_target(target)


def test_safe_write_file_does_not_write_on_error() -> None:
    from graphrag.graph.sync import safe_write_file

    target = _target_path("no_write.py")
    try:
        result = safe_write_file(str(target), "class Broken(:\n    pass")
        assert result.success is False
        assert not target.exists()
    finally:
        _cleanup_target(target)


def test_get_git_sha_returns_string() -> None:
    from graphrag.graph.sync import _get_git_sha

    sha = _get_git_sha()
    assert isinstance(sha, str)
    assert len(sha) > 0


def test_mcp_safe_write_tool_returns_correct_shape() -> None:
    from graphrag.mcp.server import safe_write_file as mcp_safe_write

    mock_result = MagicMock(
        success=False,
        file_path="test.py",
        message="Syntax errors found",
        syntax_errors=["ERROR at line 1"],
        graph_updated=False,
    )
    with patch("graphrag.mcp.server._safe_write_file_impl", return_value=mock_result):
        result = mcp_safe_write("test.py", "broken code")
    assert "success" in result
    assert "syntax_errors" in result


def test_resolve_within_root_accepts_nested_path(tmp_path: Path) -> None:
    from graphrag.graph.sync import resolve_within_root

    resolved = resolve_within_root("pkg/mod.py", tmp_path)
    assert resolved == Path(os.path.realpath(tmp_path)) / "pkg" / "mod.py"


def test_safe_write_file_refuses_dotdot_escape(tmp_path: Path) -> None:
    from graphrag.graph.sync import safe_write_file

    root = tmp_path / "repo"
    root.mkdir()
    with patch("graphrag.graph.sync.auto_sync_graph") as mock_sync:
        result = safe_write_file("../escaped.py", "x = 1\n", repo_root=root)
        abs_result = safe_write_file(str(root / "a" / ".." / ".." / "escaped2.py"), "x = 1\n", repo_root=root)
    assert result.success is False
    assert "outside" in result.message
    assert abs_result.success is False
    assert not (tmp_path / "escaped.py").exists()
    assert not (tmp_path / "escaped2.py").exists()
    mock_sync.assert_not_called()


def test_safe_write_file_refuses_absolute_path_outside_root(tmp_path: Path) -> None:
    from graphrag.graph.sync import safe_write_file

    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside.py"
    result = safe_write_file(str(outside), "x = 1\n", repo_root=root)
    assert result.success is False
    assert not outside.exists()


def test_safe_write_file_refuses_symlinked_dir_escape(tmp_path: Path) -> None:
    from graphrag.graph.sync import safe_write_file

    root = tmp_path / "repo"
    root.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (root / "link").symlink_to(outside_dir, target_is_directory=True)

    with patch("graphrag.graph.sync.auto_sync_graph") as mock_sync:
        result = safe_write_file("link/evil.py", "x = 1\n", repo_root=root)
    assert result.success is False
    assert not (outside_dir / "evil.py").exists()
    mock_sync.assert_not_called()


def test_safe_write_file_refuses_symlinked_file_escape(tmp_path: Path) -> None:
    from graphrag.graph.sync import safe_write_file

    root = tmp_path / "repo"
    root.mkdir()
    outside_file = tmp_path / "victim.py"
    outside_file.write_text("original = True\n", encoding="utf-8")
    (root / "innocent.py").symlink_to(outside_file)

    result = safe_write_file("innocent.py", "x = 1\n", repo_root=root)
    assert result.success is False
    assert outside_file.read_text(encoding="utf-8") == "original = True\n"


def test_safe_write_file_writes_inside_root(tmp_path: Path) -> None:
    from graphrag.graph.sync import safe_write_file

    root = tmp_path / "repo"
    root.mkdir()
    with patch("graphrag.graph.sync.auto_sync_graph") as mock_sync:
        mock_sync.return_value = MagicMock(git_sha="abc123")
        result = safe_write_file("pkg/ok.py", "x = 1\n", repo_root=root)
    assert result.success is True
    assert (root / "pkg" / "ok.py").read_text(encoding="utf-8") == "x = 1\n"
    mock_sync.assert_called_once_with(os.path.realpath(root / "pkg" / "ok.py"), repo_id="default")
