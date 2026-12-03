from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class TraceEvent:
    type: str
    data: dict[str, Any] = field(default_factory=dict)


class Tracer(Protocol):
    def record(self, event: TraceEvent) -> None: ...


class NullTracer:
    def record(self, event: TraceEvent) -> None:
        pass
