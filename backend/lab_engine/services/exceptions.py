
class LabNotFoundError(ValueError):
    """Raised when a requested lab does not exist."""


class UserNotFoundError(ValueError):
    """Raised when a requested user does not exist."""


class LabNotPublishedError(ValueError):
    """Raised when a student tries to start an unpublished lab."""


class LabSessionNotFoundError(ValueError):
    """Raised when a requested lab session does not exist."""


class LabSessionNotActiveError(ValueError):
    """Raised when an operation requires an active session."""


class LifecycleStateError(ValueError):
    """Raised when a lifecycle transition is not permitted."""


class LifecycleLeaseError(ValueError):
    """Raised when a session lease cannot be created or extended."""


class RuntimeProviderError(RuntimeError):
    """Raised for a provider-side lifecycle failure."""


class RuntimeProviderTimeoutError(RuntimeProviderError):
    """Raised when a provider operation exceeds its bounded timeout."""


class LifecycleIdempotencyConflict(ValueError):
    """Raised when an idempotency key is reused outside its authorized scope."""


class RuntimeEnvironmentNotFoundError(RuntimeProviderError):
    """Raised when an expected provider environment is absent."""
