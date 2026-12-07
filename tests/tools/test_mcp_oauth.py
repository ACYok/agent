import asyncio
import socket
import time
import urllib.error
import urllib.request

import pytest
from mcp.shared.auth import (
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)

from mini_agent.tools.mcp_oauth import (
    CallbackPortError,
    CallbackTimeout,
    FileTokenStorage,
    LoopbackCallbackServer,
    MiniAgentOAuthProvider,
    OAuthDenied,
    ensure_client_redirect,
    ensure_static_client,
    token_dir,
)

URL = "https://api.githubcopilot.com/mcp/"
REDIRECT = "http://127.0.0.1:8765/callback"


def _token(**over):
    data = {
        "access_token": "a1",
        "token_type": "Bearer",
        "refresh_token": "r1",
        "expires_in": 3600,
    }
    data.update(over)
    return OAuthToken(**data)


def test_storage_roundtrip_tokens_and_client_info(tmp_path):
    store = FileTokenStorage("gh", URL, client_id="c1", directory=tmp_path)
    asyncio.run(store.set_tokens(_token()))
    asyncio.run(
        store.set_client_info(
            OAuthClientInformationFull(client_id="c1", token_endpoint_auth_method="none")
        )
    )
    assert asyncio.run(store.get_tokens()).access_token == "a1"
    assert asyncio.run(store.get_client_info()).client_id == "c1"
    assert store.get_expires_at() > time.time()


def test_storage_corrupt_file_returns_none(tmp_path):
    store = FileTokenStorage("gh", URL, directory=tmp_path)
    store.path.write_text("{not json", encoding="utf-8")
    assert asyncio.run(store.get_tokens()) is None
    assert asyncio.run(store.get_client_info()) is None


def test_storage_atomic_write_leaves_no_temp(tmp_path):
    store = FileTokenStorage("gh", URL, directory=tmp_path)
    asyncio.run(store.set_tokens(_token()))
    assert [p.name for p in tmp_path.iterdir()] == [store.path.name]


def test_storage_key_changes_with_client_id_and_sweeps_old(tmp_path):
    first = FileTokenStorage("gh", URL, client_id="c1", directory=tmp_path)
    asyncio.run(first.set_tokens(_token()))
    second = FileTokenStorage("gh", URL, client_id="c2", directory=tmp_path)
    asyncio.run(second.set_tokens(_token(access_token="a2")))
    assert [p.name for p in tmp_path.iterdir()] == [second.path.name]


def test_ensure_static_client_sets_post_method_with_secret(tmp_path):
    store = FileTokenStorage("gh", URL, client_id="c1", directory=tmp_path)
    asyncio.run(
        ensure_static_client(
            store,
            client_id="c1",
            client_secret="s1",
            redirect_uri="http://127.0.0.1:8765/callback",
        )
    )
    info = asyncio.run(store.get_client_info())
    assert info.token_endpoint_auth_method == "client_secret_post"
    assert info.client_secret == "s1"
    assert str(info.redirect_uris[0]) == "http://127.0.0.1:8765/callback"


def test_ensure_static_client_uses_none_without_secret(tmp_path):
    store = FileTokenStorage("gh", URL, client_id="c1", directory=tmp_path)
    asyncio.run(
        ensure_static_client(
            store,
            client_id="c1",
            client_secret="",
            redirect_uri="http://127.0.0.1:8765/callback",
        )
    )
    assert asyncio.run(store.get_client_info()).token_endpoint_auth_method == "none"


def test_ensure_static_client_rewrites_when_secret_changes(tmp_path):
    store = FileTokenStorage("gh", URL, client_id="c1", directory=tmp_path)
    asyncio.run(
        ensure_static_client(
            store,
            client_id="c1",
            client_secret="s1",
            redirect_uri=REDIRECT,
        )
    )
    asyncio.run(
        ensure_static_client(
            store,
            client_id="c1",
            client_secret="s2",
            redirect_uri=REDIRECT,
        )
    )
    assert asyncio.run(store.get_client_info()).client_secret == "s2"


def test_ensure_client_redirect_clears_stale_registration(tmp_path):
    store = FileTokenStorage("gh", URL, directory=tmp_path)
    asyncio.run(
        store.set_client_info(
            OAuthClientInformationFull(
                client_id="dyn",
                redirect_uris=["http://127.0.0.1:8765/callback"],
            )
        )
    )
    asyncio.run(ensure_client_redirect(store, "http://127.0.0.1:8766/callback"))
    assert asyncio.run(store.get_client_info()) is None


def test_token_dir_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path))
    assert token_dir() == tmp_path


def _provider(store, expires_at=None):
    return MiniAgentOAuthProvider(
        URL,
        OAuthClientMetadata(client_name="mini-agent", redirect_uris=[REDIRECT]),
        store,
        expires_at=expires_at,
    )


def test_provider_hydrates_token_expiry(tmp_path):
    store = FileTokenStorage("gh", URL, directory=tmp_path)
    asyncio.run(store.set_tokens(_token()))
    provider = _provider(store, expires_at=time.time() + 120)
    asyncio.run(provider._initialize())
    assert provider.context.token_expiry_time == pytest.approx(
        time.time() + 120, abs=1
    )


def test_provider_accept_header_on_exchange(tmp_path):
    store = FileTokenStorage("gh", URL, directory=tmp_path)
    provider = _provider(store)
    provider.context.client_info = OAuthClientInformationFull(
        client_id="c1", redirect_uris=[REDIRECT]
    )
    request = asyncio.run(
        provider._exchange_token_authorization_code("code", "verifier")
    )
    assert request.headers["Accept"] == "application/json"


def test_provider_accept_header_on_refresh(tmp_path):
    store = FileTokenStorage("gh", URL, directory=tmp_path)
    provider = _provider(store)
    provider.context.current_tokens = _token()
    provider.context.client_info = OAuthClientInformationFull(client_id="c1")
    request = asyncio.run(provider._refresh_token())
    assert request.headers["Accept"] == "application/json"


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _get(url):
    return urllib.request.urlopen(url, timeout=5).read().decode()


def test_callback_receives_code_and_state():
    server = LoopbackCallbackServer(_free_port(), timeout=5)
    redirect = server.start()
    try:
        body = _get(f"{redirect}?code=abc&state=xyz&iss=https%3A%2F%2Fas")
        result = asyncio.run(server.wait())
    finally:
        server.stop()
    assert "授权完成" in body
    assert (result.code, result.state, result.iss) == ("abc", "xyz", "https://as")


def test_callback_access_denied_raises():
    server = LoopbackCallbackServer(_free_port(), timeout=5)
    redirect = server.start()
    try:
        with pytest.raises(urllib.error.HTTPError):
            _get(f"{redirect}?error=access_denied")
        with pytest.raises(OAuthDenied):
            asyncio.run(server.wait())
    finally:
        server.stop()


def test_callback_other_path_404():
    server = LoopbackCallbackServer(_free_port(), timeout=5)
    server.start()
    try:
        with pytest.raises(urllib.error.HTTPError) as exc:
            _get(server.redirect_uri.replace("/callback", "/nope"))
        assert exc.value.code == 404
    finally:
        server.stop()


def test_callback_timeout():
    server = LoopbackCallbackServer(_free_port(), timeout=0.1)
    server.start()
    try:
        with pytest.raises(CallbackTimeout):
            asyncio.run(server.wait())
    finally:
        server.stop()


def test_callback_strict_port_busy():
    port = _free_port()
    holder = socket.socket()
    holder.bind(("127.0.0.1", port))
    holder.listen(1)
    try:
        with pytest.raises(CallbackPortError):
            LoopbackCallbackServer(port, strict_port=True).start()
    finally:
        holder.close()


def test_callback_falls_back_when_port_busy():
    port = _free_port()
    holder = socket.socket()
    holder.bind(("127.0.0.1", port))
    holder.listen(1)
    try:
        server = LoopbackCallbackServer(port, timeout=1)
        redirect = server.start()
        try:
            assert f":{port + 1}/callback" in redirect
        finally:
            server.stop()
    finally:
        holder.close()
