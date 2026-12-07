import socket
import threading
import time
from urllib.parse import quote, urlencode

import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_port(port: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.05)
    return False


class OAuthTestServer:
    def __init__(self, server, thread, state, base_url, port):
        self._server = server
        self._thread = thread
        self._state = state
        self.base_url = base_url
        self.port = port

    @property
    def authorize_hits(self) -> int:
        with self._state["lock"]:
            return self._state["authorize_hits"]

    @property
    def refresh_hits(self) -> int:
        with self._state["lock"]:
            return self._state["refresh_hits"]

    @property
    def token_accept_headers(self) -> list[str]:
        with self._state["lock"]:
            return list(self._state["token_accept_headers"])

    def revoke(self) -> None:
        with self._state["lock"]:
            self._state["revoked"] = True

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)


class _AuthMiddleware:
    def __init__(self, app, state):
        self.app = app
        self.state = state

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/mcp"):
            headers = {
                key.decode("latin-1").lower(): value.decode("latin-1")
                for key, value in scope.get("headers", [])
            }
            with self.state["lock"]:
                revoked = self.state["revoked"]
            if revoked or headers.get("authorization") != "Bearer good":
                response = Response(
                    "unauthorized",
                    status_code=401,
                    headers={
                        "WWW-Authenticate": (
                            'Bearer resource_metadata="'
                            f'{self.state["base_url"]}/.well-known/'
                            'oauth-protected-resource"'
                        )
                    },
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def start_oauth_server(
    *,
    register: bool = True,
    form_encoded_token: bool = False,
    expires_in: int = 3600,
    deny: bool = False,
    reject_refresh: bool = False,
) -> OAuthTestServer:
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    state = {
        "base_url": base,
        "lock": threading.Lock(),
        "authorize_hits": 0,
        "refresh_hits": 0,
        "token_accept_headers": [],
        "revoked": False,
    }

    mcp = MCPServer("oauth")

    @mcp.tool()
    def echo(text: str) -> str:
        return text

    app = mcp.streamable_http_app()

    async def protected_resource(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "resource": f"{base}/mcp",
                "authorization_servers": [base],
            }
        )

    async def auth_server_metadata(_request: Request) -> JSONResponse:
        metadata = {
            "issuer": base,
            "authorization_endpoint": f"{base}/authorize",
            "token_endpoint": f"{base}/token",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": [
                "none",
                "client_secret_post",
            ],
        }
        if register:
            metadata["registration_endpoint"] = f"{base}/register"
        return JSONResponse(metadata)

    async def register_client(request: Request) -> JSONResponse:
        body = await request.json()
        return JSONResponse(
            {
                "client_id": "dyn",
                "token_endpoint_auth_method": "none",
                "redirect_uris": body.get("redirect_uris", []),
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
            }
        )

    async def authorize(request: Request) -> Response:
        params = request.query_params
        redirect_uri = params.get("redirect_uri", "")
        state_value = params.get("state", "")
        with state["lock"]:
            state["authorize_hits"] += 1
        if deny:
            target = (
                f"{redirect_uri}?error=access_denied"
                f"&state={quote(state_value)}&iss={quote(base)}"
            )
            return RedirectResponse(target, status_code=302)
        target = (
            f"{redirect_uri}?code=goodcode&state={quote(state_value)}"
            f"&iss={quote(base)}"
        )
        return RedirectResponse(target, status_code=302)

    async def token(request: Request) -> Response:
        form = await request.form()
        grant = form.get("grant_type", "")
        accept = request.headers.get("accept", "")
        with state["lock"]:
            state["token_accept_headers"].append(accept)
            if grant == "refresh_token":
                state["refresh_hits"] += 1
                if reject_refresh:
                    return JSONResponse(
                        {"error": "invalid_grant"}, status_code=400
                    )
            elif form.get("code") != "goodcode":
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
        payload = {
            "access_token": "good",
            "token_type": "Bearer",
            "expires_in": expires_in,
            "refresh_token": "refresh1",
            "scope": "mcp",
        }
        if form_encoded_token and "application/json" not in accept:
            body = urlencode(payload)
            return Response(
                body,
                media_type="application/x-www-form-urlencoded",
            )
        return JSONResponse(payload)

    app.router.routes.extend(
        [
            Route(
                "/.well-known/oauth-protected-resource",
                protected_resource,
            ),
            Route(
                "/.well-known/oauth-protected-resource/mcp",
                protected_resource,
            ),
            Route(
                "/.well-known/oauth-authorization-server",
                auth_server_metadata,
            ),
            Route("/register", register_client, methods=["POST"]),
            Route("/authorize", authorize),
            Route("/token", token, methods=["POST"]),
        ]
    )
    app.add_middleware(_AuthMiddleware, state=state)

    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="error", lifespan="on"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    if not _wait_port(port):
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError("OAuth 测试服务器启动失败")
    return OAuthTestServer(server, thread, state, base, port)
