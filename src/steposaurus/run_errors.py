"""Errors that stop a run, in words for the person running it."""


class RunError(RuntimeError):
    """Why a run stopped, in words for the person running it."""


class Stopped(RunError):
    """The person said no to an ask: step."""
