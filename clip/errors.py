class ClipError(Exception):
    """An actionable failure, safe to show to the caller."""

    def __init__(self, message="", code=1):
        super().__init__(message)
        self.code = code
