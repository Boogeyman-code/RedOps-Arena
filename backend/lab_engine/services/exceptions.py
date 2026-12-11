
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
