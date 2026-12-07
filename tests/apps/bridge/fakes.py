from mini_agent.tools.mcp import McpToolInfo


class FakeMcpManager:
    def __init__(self, infos=None):
        self.reloads = []
        self.calls = []
        self.authorized = []
        self.authorize_error = None
        self._infos = list(infos) if infos is not None else None

    def reload(self, configs):
        self.reloads.append(configs)

    def authorize(self, name):
        if self.authorize_error is not None:
            raise self.authorize_error
        self.authorized.append(name)

    def wait_ready(self, timeout=20.0):
        return None

    def tools(self):
        if self._infos is not None:
            return list(self._infos)
        return [
            McpToolInfo(
                namespaced="demo__echo",
                server="demo",
                name="echo",
                description="回显",
                parameters={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
            )
        ]

    def call(self, namespaced, arguments):
        self.calls.append((namespaced, arguments))
        return str(arguments.get("text", ""))

    def status(self):
        return []

    def stop(self):
        return None
