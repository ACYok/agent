from apps.bridge.diffing import snippet_diff, unified_diff_text


def test_unified_diff_shows_changes():
    diff = unified_diff_text("a\nb\n", "a\nc\n", "file.txt")
    assert "-b" in diff
    assert "+c" in diff


def test_unified_diff_new_file_all_plus():
    diff = unified_diff_text("", "hello\n", "new.txt")
    assert "+hello" in diff


def test_unified_diff_truncates():
    diff = unified_diff_text("", "x" * 50_000, "big.txt", limit=100)
    assert "已截断" in diff
    assert len(diff) <= 100 + 20


def test_snippet_diff_marks_lines():
    assert snippet_diff("old line", "new line") == "- old line\n+ new line"


def test_snippet_diff_multiline():
    assert snippet_diff("a\nb", "a\nc") == "- a\n- b\n+ a\n+ c"


def test_snippet_diff_truncates():
    diff = snippet_diff("o" * 50_000, "n" * 50_000, limit=100)
    assert "已截断" in diff
