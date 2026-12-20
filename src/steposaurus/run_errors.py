"""Errors that stop a run, in words for the person running it."""


class RunError(RuntimeError):
    """Why a run stopped, in words for the person running it."""


class Stopped(RunError):
    """The person said no to an ask: step."""


class _Blank:
    """An optional input the person left blank. A step setting given it as
    `$name` gets the setting's default; a formula that uses it is an error."""

    def __repr__(self):
        return "BLANK"

    def __bool__(self):
        return False


BLANK = _Blank()
