from mini_agent.core.types import Message, ToolCall
from apps.bridge.sessions import SessionStore


def test_create_and_list(tmp_path):
    store = SessionStore(str(tmp_path / "sessions.db"))
    first = store.create()
    second = store.create(workspace="D:/work")
    assert first.title == "新对话"
    assert [s.id for s in store.list()] == [second.id, first.id]


def test_first_user_message_sets_title(tmp_path):
    store = SessionStore(str(tmp_path / "sessions.db"))
    session = store.create()
    store.append(session.id, Message(role="user", content="帮我改一下这个项目的登录逻辑，顺便优化一下错误提示文案"))
    assert store.list()[0].title == "帮我改一下这个项目的登录逻辑，顺便优化一下错误提示文案"[:30]


def test_roundtrip_messages_with_tool_calls_and_interrupted(tmp_path):
    store = SessionStore(str(tmp_path / "sessions.db"))
    session = store.create()
    call = ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"})
    store.append(session.id, Message(role="user", content="算一下"))
    store.append(session.id, Message(role="assistant", content="部分", tool_calls=[call], interrupted=True))
    loaded, messages = store.load(session.id)
    assert loaded.id == session.id
    assert messages[0] == Message(role="user", content="算一下")
    assert messages[1].content == "部分"
    assert messages[1].tool_calls == [call]
    assert messages[1].interrupted is True


def test_delete_removes_session_and_messages(tmp_path):
    store = SessionStore(str(tmp_path / "sessions.db"))
    session = store.create()
    store.append(session.id, Message(role="user", content="hi"))
    store.delete(session.id)
    assert store.list() == []
