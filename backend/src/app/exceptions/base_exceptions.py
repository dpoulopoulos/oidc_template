class ServiceError(Exception):
    """Signal that the service layer refused or failed to do something.

    Services raise subclasses of this error. The API layer maps each subclass to an HTTP status code,
    so services never deal with HTTP.
    """

    def __init__(self, message: str) -> None:
        """Initialize a ServiceError.

        Args:
            message: A message that is safe to return to the client.
        """
        super().__init__(message)
        self.message = message

    @staticmethod
    def _with_detail(message: str, detail: str | None) -> str:
        """Append an optional detail to a message.

        Args:
            message: The base message.
            detail: Extra context, if any.

        Returns:
            The message, followed by ": <detail>" when a detail is given.
        """
        return f"{message}: {detail}" if detail else message


class NotFoundError(ServiceError):
    """Signal that a resource does not exist."""

    def __init__(self, resource: str, detail: str | None = None) -> None:
        """Initialize a NotFoundError.

        Args:
            resource: The kind of resource that was not found, for example "User".
            detail: Extra context, if any.
        """
        super().__init__(self._with_detail(f"{resource} not found.", detail))
        self.resource = resource


class ValidationError(ServiceError):
    """Signal that a request breaks a business rule."""


class ConflictError(ServiceError):
    """Signal that a resource with the same unique identifier already exists."""

    def __init__(self, resource: str, identifier: str, detail: str | None = None) -> None:
        """Initialize a ConflictError.

        Args:
            resource: The kind of resource, for example "User".
            identifier: The unique value that is already taken.
            detail: Extra context, if any.
        """
        message = f"{resource} with unique identifier '{identifier}' already exists."
        super().__init__(self._with_detail(message, detail))
        self.resource = resource
        self.identifier = identifier


class AuthenticationError(ServiceError):
    """Signal that the request does not prove who the user is.

    The message never says which check failed, so a client cannot learn what to change in a forged token.
    """

    def __init__(self, message: str = "Could not validate the credentials.") -> None:
        """Initialize an AuthenticationError.

        Args:
            message: A message that is safe to return to the client.
        """
        super().__init__(message)


class PermissionDeniedError(ServiceError):
    """Signal that the user is signed in, but is not allowed to do the action."""

    def __init__(self, message: str = "You do not have permission to do this.") -> None:
        """Initialize a PermissionDeniedError.

        Args:
            message: A message that is safe to return to the client.
        """
        super().__init__(message)
