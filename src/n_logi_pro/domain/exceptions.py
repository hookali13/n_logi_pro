class DomainError(Exception):
    """Base exception for domain-related errors."""


class CapacityExceededError(DomainError):
    """Raised when a capacity limit is exceeded."""


class ExpiredBatchError(DomainError):
    """Raised when attempting to use an expired batch."""


class InsufficientStockError(DomainError):
    """Raised when stock is insufficient for a request."""


class IncompatibleZoneError(DomainError):
    """Raised when a zone compatibility check fails."""
