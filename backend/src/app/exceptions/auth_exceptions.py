from .base_exceptions import ConflictError, ServiceError


class IdentityInUseError(ConflictError):
    """Signal that a provider account is already linked to another user."""

    def __init__(self, provider: str) -> None:
        """Initialize an IdentityInUseError.

        Args:
            provider: The provider of the account, for example "google".
        """
        # Skip ConflictError's message, which would name the unique value.
        ServiceError.__init__(self, "This account is already linked to another user.")
        self.resource = "Identity"
        self.identifier = provider
