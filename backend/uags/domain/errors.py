"""Domain exceptions.

Layer: L4 pure domain (Ch. 7.2, Ch. 39.2).
"""

from __future__ import annotations


class DomainError(Exception):
    """Base error for domain invariant violations."""


class IllegalTransition(DomainError):
    """Raised when a state machine transition violates its transition table."""

    def __init__(self, entity: str, from_state: str, to_state: str) -> None:
        self.entity = entity
        self.from_state = from_state
        self.to_state = to_state
        super().__init__(f"Illegal {entity} transition: {from_state} -> {to_state}")


class InvariantViolation(DomainError):
    """Raised when a domain entity invariant is broken."""
