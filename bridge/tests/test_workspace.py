import os

import pytest

from mini_agent.tools.workspace import (
    edit_file,
    list_dir,
    read_file,
    resolve_workspace_path,
    write_file,
)


def test_resolve_rejects_escape(tmp_path):
    with pytest.raises(ValueError):
        resolve_workspace_path(str(tmp_path), "../outside.txt")


def test_list_dir_shows_entries(tmp_path):
    (tmp_path / "a.txt").write_text("hi", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    output = list_dir(str(tmp_path), ".")
    assert "a.txt" in output
    assert "sub" in output


def test_read_file_returns_content(tmp_path):
    (tmp_path / "a.txt").write_text("你好", encoding="utf-8")
    assert read_file(str(tmp_path), "a.txt") == "你好"


def test_read_file_truncates_large_file(tmp_path):
    (tmp_path / "big.txt").write_text("x" * 200_000, encoding="utf-8")
    output = read_file(str(tmp_path), "big.txt")
    assert "已截断" in output
    assert len(output) < 200_000


def test_write_file_creates_parent_dirs(tmp_path):
    write_file(str(tmp_path), "sub/new.txt", "内容")
    assert (tmp_path / "sub" / "new.txt").read_text(encoding="utf-8") == "内容"


def test_write_file_guard_message(tmp_path):
    result = write_file(str(tmp_path), "a.txt", "内容")
    assert "已写入" in result


def test_edit_file_replaces_unique_occurrence(tmp_path):
    (tmp_path / "a.txt").write_text("timeout = 60\nother = 1\n", encoding="utf-8")
    edit_file(str(tmp_path), "a.txt", "timeout = 60", "timeout = 90")
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "timeout = 90\nother = 1\n"


def test_edit_file_rejects_missing_or_ambiguous(tmp_path):
    (tmp_path / "a.txt").write_text("a a", encoding="utf-8")
    with pytest.raises(ValueError):
        edit_file(str(tmp_path), "a.txt", "b", "c")
    with pytest.raises(ValueError):
        edit_file(str(tmp_path), "a.txt", "a", "c")
    with pytest.raises(ValueError):
        edit_file(str(tmp_path), "a.txt", "", "c")


def test_path_escape_via_nested_path(tmp_path):
    with pytest.raises(ValueError):
        read_file(str(tmp_path), "sub/../../secret.txt")


def test_symlink_escape_rejected(tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    link = tmp_path / "link.txt"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlink not available")
    with pytest.raises(ValueError):
        read_file(str(tmp_path), "link.txt")
