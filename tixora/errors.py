"""Application exceptions."""


class TixoraError(Exception):
    """An expected problem whose message is safe to show to the user."""


class DuplicateTicketError(TixoraError):
    """The user already has an open ticket in this server."""

    def __init__(self, message: str = "This user already has an open ticket.") -> None:
        super().__init__(message)
