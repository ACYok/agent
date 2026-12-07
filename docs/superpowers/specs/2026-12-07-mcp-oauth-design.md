# MCP HTTP OAuth 授权设计

- 日期：2026-12-07
- 状态：待确认

## 意图

让远程 MCP 服务器（Streamable HTTP）支持 OAuth 2.1 浏览器授权：没 token 时设置页显示「需要授权」，用户点一下打开浏览器完成登录，token 持久化并在过期时自动刷新。替代目前只能手贴 PAT 的做法。

目标场景是所有要求 OAuth 的 Streamable HTTP MCP 服务器，不绑定具体服务商。GitHub 的远程 MCP 是其中一个特殊案例（授权服务器不提供动态注册），作为预注册客户端的示例。

## 目标

- HTTP server 配置新增 `auth: "oauth"`，与静态 `headers` 并存（二选一使用）。
- 支持两种 OAuth 客户端来源：
  - 动态客户端注册（DCR，RFC 7591），适用于大多数 MCP 服务器，零配置。
  - 预注册静态客户端：配置 `oauth_client_id` / `oauth_client_secret`，适用于不提供 `registration_endpoint` 的授权服务器（例如 GitHub）。
- 授权由用户显式触发：状态为「需要授权」时出现「授权」按钮，点击后才打开浏览器；自动重连不弹窗。
- token 与客户端注册信息按 server 持久化，重启后仍能识别过期并自动刷新；刷新失败或 401 后回到「需要授权」。
- stdio 与现有 HTTP（静态 headers）行为完全不变。

## 非目标

- 不支持设备码（device code）流程。
- 不支持非 loopback 回调（不做自定义 scheme、不做公网回调）。
- 不加密 token 文件（与现有 settings.json 中的 MCP 配置一致）；Electron `safeStorage` 加密留作后续。
- 不做多账号切换，不提供「清除授权」独立操作（重新授权会覆盖；改 URL/client ID 会自然失效）。
- 不改工具命名、审批语义、stdio 配置。

## 约束

- Python 侧 MCP SDK 为 2.3.0，自带 `mcp.client.auth.OAuthClientProvider`（DCR + PKCE S256 + 刷新 + issuer 校验）。我们只实现它要求的 `TokenStorage` 与 `redirect_handler`/`callback_handler`。
- SDK 的两个已知缺口，必须由子类补：
  1. `_initialize()` 只加载 token，不恢复过期时间，导致 `is_token_valid()` 在重启后恒为真、不会主动刷新。
  2. token 交换与刷新的请求不带 `Accept` 头，而响应强制按 JSON 解析；部分授权服务器（如 GitHub）默认返回表单编码。
- SDK 会用服务器元数据覆盖构造时传入的 `scope`（`get_client_metadata_scopes`），因此不提供 scope 配置项。
- 授权流程运行在 `McpManager` 的 per-server asyncio 线程里，回调 HTTP 服务器必须绑定 `127.0.0.1`。
- wire 协议只做增量：新增一个请求类型与两个状态值，不改已有字段。
- 测试数量不减少（当前 Python 172、桌面端 62）。提交信息用中文。

## 方案

| 方案 | 说明 | 结论 |
|---|---|---|
| A. SDK `OAuthClientProvider` + 薄子类 | 用 SDK 的协议实现，子类只补 Accept 头和过期恢复 | **采用** |
| B. 手写 OAuth 2.1 | 自己实现元数据发现、DCR、PKCE、刷新、RFC 8707 | 否决：重复实现规范细节，易错，无收益 |
| C. 引入第三方 auth 库 | 例如 fastmcp 的客户端 auth | 否决：只为一个 provider 增加依赖，且与 SDK 类型不兼容 |

SDK 已处理：401 后的 `WWW-Authenticate` 解析、Protected Resource Metadata 发现、授权服务器元数据、DCR、PKCE、token 交换与刷新、issuer 校验。若存储里已有 `client_info`，SDK 跳过 DCR，因此静态客户端只需在首次连接前把一条 `OAuthClientInformationFull` 写入存储（`issuer` 留空，SDK 将其视为预注册凭据）。

## 授权流程

1. 建连时若 `auth == "oauth"`：
   - 读取该 server 的 token；没有 token 且用户未点过「授权」→ 状态置 `auth_required`，不进连接、不重连循环。
   - 用户点「授权」→ 下发 `mcp.authorize` → 管理器置 `auth_requested`，状态 `authorizing`，唤醒该 server 的循环。
2. 解析回调端口（见「回调端口」），在 `127.0.0.1` 上绑定回调服务器，得到 `redirect_uri`。
3. 构造 `OAuthClientMetadata`：`client_name="mini-agent"`、`redirect_uris=[redirect_uri]`、`response_types=["code"]`、`grant_types=["authorization_code","refresh_token"]`、`token_endpoint_auth_method="none"`、`scope` 不设置（由服务器元数据决定）。
4. 构造 `MiniAgentOAuthProvider` 并传给 `create_mcp_http_client(auth=provider)`；仅当本次是用户触发的授权才传入 handler，自动重连时传 `None`，SDK 会抛 `OAuthFlowError` 而不是弹浏览器。
5. `redirect_handler(url)` 调 `webbrowser.open(url)`；失败时把 URL 写进错误信息，状态回 `auth_required`。
6. 回调服务器收到 `GET /callback?code=&state=&iss=`，返回一页「授权完成，可以回到应用」，并把结果投递给等待中的协程；`error=access_denied` 时抛出 `OAuthDenied`。回调与换 token 合计超时 300 秒。
7. 成功后 SDK 写入 token 与 client_info；管理器置 `ready`，重置 `auth_requested`。之后重连只带 token，不再弹窗。
8. 刷新失败或 401 → 状态回 `auth_required`（见「失败映射」）。

```
设置页                    管理器                    浏览器
  │ 点「授权」               │                         │
  ├── mcp.authorize ───────►│                         │
  │                         ├── 绑定回调 :8765        │
  │                         ├── 发现元数据 / DCR      │
  │                         ├── webbrowser.open ─────►│
  │                         │                         ├─ 登录/同意
  │                         │◄── GET /callback ───────┘
  │                         ├── 换 token、落盘        │
  │◄── mcp.servers(ready) ──┤                         │
```

### 超时

`_run_client` 目前用 `asyncio.timeout(self._connect_timeout)`（15 秒）包住 `client.__aenter__()`，而整个 OAuth 流程发生在这第一个请求内。因此：

- 交互式授权（`auth_requested=True`）用 `AUTH_CONNECT_TIMEOUT = 330.0`（回调 300 + 交换余量）。
- 非交互连接维持 15 秒。
- `_serve_session` 首次 `list_tools()` 的超时参数相应传入同一个值。

### 回调端口

- `oauth_redirect_port` 缺省 8765，允许 1024–65535；**不允许 0**。
- 预注册静态客户端（配置了 `oauth_client_id`）：必须精确绑定该端口，被占用直接置 `error`，提示「回调端口 8765 被占用，请释放端口或修改服务商注册的回调地址与 oauth_redirect_port」。理由：授权服务器只接受注册时那个 URI。
- DCR 客户端：从该端口起顺延尝试 +1…+9；若最终端口与已存 `client_info.redirect_uris` 不一致，删除 `client_info`（保留 token）以便重新注册。

## 配置 schema

HTTP server 新增可选键（`mcp_config.py` 的 `_ALLOWED_KEYS` 同步扩充）：

```json
{
  "transport": "http",
  "url": "https://mcp.example.com/mcp",
  "auth": "oauth",
  "oauth_client_id": "Iv1.xxxx",
  "oauth_client_secret": "xxxx",
  "oauth_redirect_port": 8765,
  "headers": {},
  "enabled": true,
  "trusted": true
}
```

校验规则：

- `auth` 只允许 `"oauth"` 或省略；stdio 下出现即报错。
- `oauth_*` 字段只在 `auth="oauth"` 时允许。
- `oauth_client_id` 可单独存在（公开客户端，PKCE）；`oauth_client_secret` 必须与 `oauth_client_id` 同时存在。
- `oauth_redirect_port` 为 1024–65535 的整数；缺省 8765。
- `auth="oauth"` 时禁止在 `headers` 里出现 `Authorization`（大小写不敏感），避免两套凭据打架。

## 状态

`McpServerStatusValue` 增加：

- `auth_required`：需要用户授权（文案「需要授权」）。
- `authorizing`：浏览器授权进行中（文案「授权中」）。

`McpManager` 内部新增 per-server 标志 `auth_requested`；`_serve_forever` 在 `auth_required` 状态下等待 `auth_requested` 事件，不计入重连退避，也不重复尝试。

## 失败映射

| 情形 | 状态 | 说明 |
|---|---|---|
| 无 token，用户还没点授权 | `auth_required` | 正常初始状态 |
| 回调 300 秒超时 / 用户在浏览器拒绝 | `auth_required` | 错误信息提示重试 |
| 换 token 返回 `invalid_grant`（码过期/已用） | `auth_required` | 重新点授权可恢复 |
| 会话中 401 或 `insufficient_scope` | `auth_required` | 丢弃工具列表，当前调用返回 `McpError` |
| PRM/AS 元数据发现失败、网络错误 | `error` | 服务器或网络问题 |
| DCR 不支持 / 注册被拒 | `error` | 提示可能需要配置 `oauth_client_id` |
| 静态客户端端口被占用 | `error` | 附端口号与修改建议 |
| token 响应无法解析 | `error` | 附状态码与响应片段 |
| 浏览器打开失败 | `auth_required` | 错误信息里带上授权 URL，供手动复制 |

分类在 `_classify_auth_error` 中集中实现：`OAuthDenied`/`CallbackTimeout`/`invalid_grant`/会话 401 → `auth_required`，其余 → `error`。

## 组件

### `src/mini_agent/tools/mcp_oauth.py`（新增）

- `MiniAgentOAuthProvider(OAuthClientProvider)`：
  - 构造时接收 `expires_at: float | None`。
  - 重写 `_initialize()`：调用父类后，用 `expires_at` 回填 `context.token_expiry_time`，让重启后的过期判断与刷新生效。
  - 重写 `_exchange_token_authorization_code()` 与 `_refresh_token()`：在父类返回的请求上补 `Accept: application/json`（兼容默认返回表单编码的授权服务器，如 GitHub）。
- `FileTokenStorage(server_name, directory)`：实现 SDK 的 `TokenStorage` 协议，读写 `<dir>/<safe_name>-<key8>.json`；原子写（临时文件 + `os.replace`）；文件损坏或字段非法时按「无凭据」处理；额外提供 `get_expires_at()`。
  - 文件名键：`sha1(url + "\0" + (client_id or ""))[:8]`，因此改名不影响，改 URL 或 client ID 会自然换到新文件。
  - 写入成功后清理同 `<safe_name>` 前缀下键不同的旧文件（避免改配置后残留）。
- `ensure_static_client(storage, config, redirect_uri)`：有 `oauth_client_id` 时，若存储里没有 client_info（或 client_id 不同），写入
  `OAuthClientInformationFull(client_id=..., client_secret=..., token_endpoint_auth_method="client_secret_post" | "none", redirect_uris=[redirect_uri])`。
- `LoopbackCallbackServer(port, strict_port)`：`http.server` 线程 + `asyncio.Queue`，只处理 `/callback`；`strict_port=True` 时端口占用直接抛错，否则顺延；提供 `start()/stop()/wait(timeout)`；`redirect_uri` 属性。
- `token_dir()`：`AGENT_MCP_TOKEN_DIR` → `dirname(AGENT_DB_PATH)/mcp-tokens` → `./mcp-tokens`。
- 异常：`OAuthDenied`、`CallbackTimeout`。

存储格式：

```json
{
  "tokens": { "access_token": "...", "token_type": "Bearer", "refresh_token": "...", "expires_in": 3600, "scope": "..." },
  "expires_at": 1799999999.0,
  "client_info": { "client_id": "...", "client_secret": "...", "token_endpoint_auth_method": "client_secret_post", "redirect_uris": ["http://127.0.0.1:8765/callback"] }
}
```

`expires_at` 用 SDK 的 `calculate_token_expiry(expires_in)` 计算；`expires_in` 缺失时不写，表示不过期。
文件权限尽力设为 `0600`（POSIX）；Windows 依赖用户目录权限。

### `src/mini_agent/tools/mcp.py`（修改）

- `_connect_once` 的 HTTP 分支：`auth="oauth"` 时走上面的流程，构造 `auth=provider`；否则维持静态 headers。
- `_run_client` / `_serve_session` 接受 `timeout` 参数：交互式授权用 330 秒，其余 15 秒。
- 新增 `authorize(name)`：校验 server 存在且 `auth="oauth"`，置 `auth_requested`、状态 `authorizing`、唤醒循环。
- `_serve_forever`：`auth_required` 时阻塞等待授权，不做指数退避。
- 连接成功、会话建立后重置 `auth_requested`。
- `call()` 捕获到 OAuth 类异常时转 `_mark_auth_required(state)`：状态 `auth_required`、清空工具、唤醒循环；当前调用抛 `McpError("需要重新授权")`。
- 其余异常仍走 `_mark_call_failure`。

### `apps/bridge`（修改）

- `mcp.authorize` 请求 → `mcp_manager.authorize(server)`；未知 server 回 `error`。
- 其余不变；状态事件形状不变，只是状态值增多。

### 桌面端（修改）

- `shared/protocol.ts`：`AgentRequest` 增加 `{ type: "mcp.authorize"; server: string }`；`McpServerStatusValue` 增加两个状态；`McpServerConfig` 增加 `auth`、`oauth_client_id`、`oauth_client_secret`、`oauth_redirect_port`。
- `main/settings.ts`：`normalizeMcpServers` 透传新字段（当前实现会丢弃未知键），stdio 条目丢弃 `oauth_*`。
- `renderer/src/store/agentStore.ts`：新增 `authorizeMcp(server)` action，发送 `mcp.authorize`。
- `renderer/src/App.tsx`：给 `SettingsDialog` 传 `onAuthorize`。
- `SettingsDialog.tsx`：
  - HTTP 表单增加「使用 OAuth 授权」勾选；勾选后显示 Client ID、Client Secret、回调端口（占位提示可留空，缺省 8765）。
  - `auth="oauth"` 且 headers 里有 `Authorization` 时提示并阻止保存（或自动移除该行）。
  - server 行状态映射新增「需要授权」（琥珀色）与「授权中」（蓝色）；`auth_required` 时显示「授权」按钮，点击调用 `onAuthorize(name)`。

## 接入说明（写入 README）

通用步骤：

1. 新建 HTTP server，填 URL，勾选「使用 OAuth 授权」。
2. 支持动态注册的服务器：Client ID / Secret 留空，首次授权自动注册。
3. 需要预注册的服务器：先在服务商后台创建 OAuth 客户端，回调地址填
   `http://127.0.0.1:<oauth_redirect_port>/callback`，再把 Client ID / Secret 填入。
4. 保存 → 刷新工具 → 状态变「需要授权」→ 点「授权」→ 浏览器登录 → 状态变「运行中」。

以 GitHub 为例（其授权服务器不支持动态注册）：

1. GitHub → Settings → Developer settings → OAuth Apps → New OAuth App。
2. Authorization callback URL 填 `http://127.0.0.1:8765/callback`（与 `oauth_redirect_port` 一致）。
3. 新建 MCP server：URL `https://api.githubcopilot.com/mcp/`，勾选 OAuth，填 Client ID / Client secret。

不想用 OAuth 时，可在请求头填 `Authorization=Bearer <TOKEN>`，不勾选 OAuth。

## 测试

Python：

- `test_mcp_config.py`：新字段合法/非法组合（auth 与 stdio 冲突、secret 无 id、端口越界或为 0、OAuth 下带 Authorization 头）。
- `test_mcp_oauth.py`：
  - `FileTokenStorage` 往返（含 `expires_at`）、损坏文件降级、原子写残留清理、文件名键随 client_id 变化、静态 client 写入。
  - `LoopbackCallbackServer` 收到 code/state、处理 `error=access_denied`、忽略其它路径、超时、strict 端口被占用时报错。
  - `MiniAgentOAuthProvider`：`_initialize` 后 `token_expiry_time == expires_at`；换 token 请求带 `Accept: application/json`。
- `test_mcp.py`：
  - 无 token 且未触发授权 → 状态 `auth_required`，不弹浏览器（monkeypatch `webbrowser.open` 断言未调用）。
  - 预置有效 token → 连接成功，请求带 `Authorization: Bearer`（测试服务器校验该头）。
  - 预置已过期 token 且有 refresh_token → 先走刷新，不打开浏览器。
  - 完整授权流程：本地假授权服务器（元数据 + DCR 或无 DCR 静态客户端 + 表单编码 token 端点），`redirect_handler` 被替换为直接请求回调服务器，断言 session 建立、token 落盘、第二次连接不再走授权。

桌面端：

- `SettingsDialog.test.tsx`：`auth_required` 显示「授权」按钮并触发 `onAuthorize`；OAuth 字段保存后回显；Authorization 冲突提示。
- `settings.test.ts`：`normalizeMcpServers` 保留新字段，stdio 丢弃 `oauth_*`。

## 文件改动

- 新增 `src/mini_agent/tools/mcp_oauth.py`
- 修改 `src/mini_agent/tools/mcp_config.py`
- 修改 `src/mini_agent/tools/mcp.py`
- 修改 `apps/bridge/server.py`
- 修改 `desktop/src/shared/protocol.ts`
- 修改 `desktop/src/main/settings.ts`
- 修改 `desktop/src/renderer/src/store/agentStore.ts`
- 修改 `desktop/src/renderer/src/App.tsx`
- 修改 `desktop/src/renderer/src/components/SettingsDialog.tsx`
- 修改 `README.md`（MCP OAuth 配置步骤）
- 测试：`tests/tools/test_mcp_config.py`、`tests/tools/test_mcp_oauth.py`、`tests/tools/test_mcp.py`、`desktop/src/main/__tests__/settings.test.ts`、`desktop/src/renderer/src/components/__tests__/SettingsDialog.test.tsx`

## 留给实现者的决定

- 回调页面的 HTML 文案与样式。
- `authorizing` 状态下是否在 UI 显示回调 URL（当前只显示状态）。
- 测试用假授权服务器的具体实现方式（标准库 `http.server` 或 Starlette）。
- 假服务器 token 端点同时支持 JSON 与表单两种响应，以覆盖默认返回表单编码的授权服务器。
