import io

from bridge.main import JsonLineWriter, iter_lines


def test_iter_lines_handles_partial_lines():
    stream = io.StringIO('{"a":1}\n{"b":2}\n')
    assert list(iter_lines(stream)) == ['{"a":1}\n', '{"b":2}\n']


def test_json_line_writer_writes_single_line():
    buffer = io.StringIO()
    writer = JsonLineWriter(buffer)
    writer.send({"type": "ready"})
    assert buffer.getvalue() == '{"type":"ready"}\n'
