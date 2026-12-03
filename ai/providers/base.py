"""Common provider interface.

Every adapter exposes the same surface: ``supports``, ``execute`` and
``test_connection``.  The router and higher-level modules never import a
concrete SDK directly, so a provider can be swapped without touching them.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderConfig:
    name: str
    api_key: str = ""
    model: str = ""
    endpoint: str = ""
    options: dict[str, Any] = field(default_factory=dict)
    active: bool = True
    key_source: str = "none"


@dataclass
class ProviderResult:
    data: Any
    usage: dict[str, Any] = field(default_factory=dict)
    model: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class AIProvider(ABC):
    name = "base"
    label = "Base"
    operations: tuple[str, ...] = ()

    def __init__(self, config: ProviderConfig):
        self.config = config

    def require_key(self) -> str:
        if not self.config.api_key:
            raise RuntimeError(f"{self.label} API anahtarı yapılandırılmamış.")
        return self.config.api_key

    def api_key(self) -> str:
        """Key accessor that always raises the provider-level error type."""
        from ..http import ProviderError
        try:
            return self.require_key()
        except RuntimeError as exc:
            raise ProviderError(str(exc)) from exc

    def supports(self, operation: str) -> bool:
        return operation in self.operations

    def execute(self, operation: str, **kwargs: Any) -> ProviderResult:
        if not self.supports(operation):
            raise RuntimeError(f"{self.label} {operation} işlemini desteklemiyor.")
        method = getattr(self, f"_{operation}")
        return method(**kwargs)

    @abstractmethod
    def test_connection(self) -> ProviderResult:
        """Perform a small real API call; never return secret material."""
