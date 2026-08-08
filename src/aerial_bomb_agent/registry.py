"""Explicit registry for experiment method implementations."""

from __future__ import annotations

from collections.abc import Iterable

from .contracts import DesignMethod


class DuplicateMethodError(ValueError):
    """Raised when a method ID is registered more than once."""


class UnknownMethodError(KeyError):
    """Raised when a method ID is absent from the registry."""


class MethodRegistry:
    def __init__(self, methods: Iterable[DesignMethod] = ()) -> None:
        self._methods: dict[str, DesignMethod] = {}
        for method in methods:
            self.register(method)

    def register(self, method: DesignMethod) -> None:
        if not isinstance(method, DesignMethod):
            raise TypeError("method must satisfy the DesignMethod protocol")
        method_id = method.method_id
        if not isinstance(method_id, str) or not method_id.strip():
            raise TypeError("DesignMethod.method_id must be a non-empty string")
        if method_id != method_id.strip():
            raise TypeError("DesignMethod.method_id cannot contain outer whitespace")
        if method_id in self._methods:
            raise DuplicateMethodError(f"method already registered: {method_id}")
        self._methods[method_id] = method

    def get(self, method_id: str) -> DesignMethod:
        try:
            return self._methods[method_id]
        except KeyError as error:
            raise UnknownMethodError(method_id) from error

    def method_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._methods))

    def __contains__(self, method_id: object) -> bool:
        return isinstance(method_id, str) and method_id in self._methods

    def __len__(self) -> int:
        return len(self._methods)
