import pytest

from apps.bridge.protocol import decode_line, encode_line


def test_encode_line_is_compact_utf8_json_with_newline():
    assert encode_line({"type": "ready"}) == '{"type":"ready"}\n'
    assert encode_line({"type": "x", "text": "你好"}) == '{"type":"x","text":"你好"}\n'


def test_decode_line_roundtrip():
    assert decode_line(encode_line({"type": "turn.start", "text": "嗨"})) == {
        "type": "turn.start",
        "text": "嗨",
    }


def test_decode_line_rejects_invalid_json():
    with pytest.raises(ValueError):
        decode_line("{oops")
