import asyncio
import hashlib
import json
import os
import queue
import re
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx2
from mcp.client.auth import OAuthClientProvider
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthToken,
)
from mcp.shared.auth_utils import calculate_token_expiry

DEFAULT_REDIRECT_PORT = 8765
CALLBACK_PATH = "/callback"


def _safe_name(server_name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", server_name)[:40]
    return safe or "server"


def _file_key(url: str, client_id: str) -> str:
    digest = hashlib.sha1(f"{url}\0{client_id}".encode("utf-8")).hexdigest()
    return digest[:8]


def token_dir() -> Path:
    override = os.environ.get("AGENT_MCP_TOKEN_DIR", "")
    if override:
        return Path(override)
    db_path = os.environ.get("AGENT_DB_PATH", "")
    if db_path and db_path != ":memory:":
        return Path(db_path).resolve().parent / "mcp-tokens"
    return Path("mcp-tokens")


class FileTokenStorage:
    def __init__(
        self,
        server_name: str,
        url: str,
        *,
        client_id: str = "",
        directory: Path | None = None,
    ) -> None:
        base = directory if directory is not None else token_dir()
        name = f"{_safe_name(server_name)}-{_file_key(url, client_id)}.json"
        self.path = Path(base) / name
        self._server_name = server_name
        self._url = url

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        self._sweep_stale()

    def _sweep_stale(self) -> None:
        prefix = f"{_safe_name(self._server_name)}-"
        for entry in self.path.parent.iterdir():
            if (
                entry.name.startswith(prefix)
                and entry.name.endswith(".json")
                and entry != self.path
            ):
                try:
                    entry.unlink()
                except OSError:
                    pass

    def get_expires_at(self) -> float | None:
        value = self._read().get("expires_at")
        return float(value) if isinstance(value, (int, float)) else None

    async def get_tokens(self) -> OAuthToken | None:
        raw = self._read().get("tokens")
        if not isinstance(raw, dict):
            return None
        try:
            return OAuthToken.model_validate(raw)
        except Exception:
            return None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        data = self._read()
        data["server"] = self._server_name
        data["url"] = self._url
        data["tokens"] = tokens.model_dump(mode="json")
        data["expires_at"] = calculate_token_expiry(tokens.expires_in)
        self._write(data)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        raw = self._read().get("client_info")
        if not isinstance(raw, dict):
            return None
        try:
            return OAuthClientInformationFull.model_validate(raw)
        except Exception:
            return None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        data = self._read()
        data["server"] = self._server_name
        data["url"] = self._url
        data["client_info"] = client_info.model_dump(mode="json")
        self._write(data)

    async def clear_client_info(self) -> None:
        data = self._read()
        if "client_info" not in data:
            return
        data["client_info"] = None
        self._write(data)


def _matches_redirect(info: OAuthClientInformationFull, redirect_uri: str) -> bool:
    if not info.redirect_uris:
        return False
    return redirect_uri in {str(uri) for uri in info.redirect_uris}


async def ensure_static_client(
    storage: FileTokenStorage,
    *,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> None:
    if not client_id:
        return
    existing = await storage.get_client_info()
    if (
        existing is not None
        and existing.client_id == client_id
        and (existing.client_secret or "") == (client_secret or "")
        and _matches_redirect(existing, redirect_uri)
    ):
        return
    await storage.set_client_info(
        OAuthClientInformationFull(
            client_id=client_id,
            client_secret=client_secret or None,
            token_endpoint_auth_method=(
                "client_secret_post" if client_secret else "none"
            ),
            redirect_uris=[redirect_uri],
        )
    )


async def ensure_client_redirect(
    storage: FileTokenStorage, redirect_uri: str
) -> None:
    info = await storage.get_client_info()
    if info is not None and info.redirect_uris and not _matches_redirect(
        info, redirect_uri
    ):
        await storage.clear_client_info()


class MiniAgentOAuthProvider(OAuthClientProvider):
    def __init__(
        self, *args: object, expires_at: float | None = None, **kwargs: object
    ) -> None:
        super().__init__(*args, **kwargs)
        self._expires_at = expires_at
        self.last_status: int | None = None
        self.saw_401 = False

    def record_status(self, status: int) -> None:
        self.last_status = status
        if status == 401:
            self.saw_401 = True

    async def _initialize(self) -> None:
        await super()._initialize()
        if self._expires_at is not None:
            self.context.token_expiry_time = self._expires_at

    async def _exchange_token_authorization_code(
        self, auth_code: str, code_verifier: str
    ) -> httpx2.Request:
        request = await super()._exchange_token_authorization_code(
            auth_code, code_verifier
        )
        request.headers["Accept"] = "application/json"
        return request

    async def _refresh_token(self) -> httpx2.Request:
        request = await super()._refresh_token()
        request.headers["Accept"] = "application/json"
        return request


class CallbackPortError(RuntimeError):
    pass


class CallbackTimeout(RuntimeError):
    pass


class OAuthDenied(RuntimeError):
    pass


class AuthRequired(RuntimeError):
    pass


class _CallbackHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


class LoopbackCallbackServer:
    def __init__(
        self, port: int, *, strict_port: bool = False, timeout: float = 300.0
    ) -> None:
        self._requested_port = port
        self._strict = strict_port
        self._timeout = timeout
        self._port = port
        self._server: _CallbackHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue = queue.Queue(maxsize=1)

    @property
    def port(self) -> int:
        return self._port

    @property
    def redirect_uri(self) -> str:
        return f"http://127.0.0.1:{self._port}{CALLBACK_PATH}"

    def start(self) -> str:
        candidates = (
            [self._requested_port]
            if self._strict
            else list(range(self._requested_port, self._requested_port + 10))
        )
        last_error: OSError | None = None
        for candidate in candidates:
            try:
                server = _CallbackHTTPServer(
                    ("127.0.0.1", candidate), self._make_handler()
                )
            except OSError as exc:
                last_error = exc
                continue
            self._server = server
            self._port = server.server_address[1]
            self._thread = threading.Thread(
                target=server.serve_forever, daemon=True
            )
            self._thread.start()
            return self.redirect_uri
        raise CallbackPortError(
            f"无法绑定回调端口 {self._requested_port}: {last_error}。"
            "请释放该端口，或修改服务商注册的回调地址与 oauth_redirect_port"
        )

    async def wait(self) -> AuthorizationCodeResult:
        try:
            item = await asyncio.to_thread(
                self._queue.get, timeout=self._timeout
            )
        except queue.Empty:
            raise CallbackTimeout("等待授权超时") from None
        if isinstance(item, BaseException):
            raise item
        return item

    def stop(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            server.shutdown()
            server.server_close()

    def _make_handler(self):
        results = self._queue

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != CALLBACK_PATH:
                    self._respond(404, "未找到")
                    return
                params = urllib.parse.parse_qs(parsed.query)
                error = (params.get("error") or [""])[0]
                if error:
                    self._respond(400, f"授权失败：{error}")
                    self._put(OAuthDenied(error))
                    return
                code = (params.get("code") or [""])[0]
                state = (params.get("state") or [""])[0]
                if not code or not state:
                    self._respond(400, "缺少 code 或 state")
                    return
                iss = (params.get("iss") or [None])[0]
                self._respond(200, "<h1>授权完成，可以回到应用</h1>")
                self._put(
                    AuthorizationCodeResult(code=code, state=state, iss=iss)
                )

            def _put(self, item) -> None:
                try:
                    results.put_nowait(item)
                except queue.Full:
                    pass

            def _respond(self, status: int, message: str) -> None:
                body = (
                    "<!doctype html><meta charset='utf-8'>"
                    f"<body>{message}</body>"
                ).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        return Handler
