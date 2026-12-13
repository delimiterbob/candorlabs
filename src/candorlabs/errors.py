"""Typed failures, each tied to the CLI exit codes of PS-05."""

from __future__ import annotations


class CandorError(Exception):
    """Base class. `exit_code` is what the CLI returns."""

    exit_code = 1


class ConfigError(CandorError):
    """Invalid configuration, or a request for something this version does not implement."""

    exit_code = 2


class CapabilityError(CandorError):
    """A provider, credential or live-approval requirement is not met."""

    exit_code = 3


class BudgetError(CandorError):
    """Spending limits prevent the operation."""

    exit_code = 4


class IntegrityError(CandorError):
    """Stored evidence, hashes or scientific controls do not agree."""

    exit_code = 5


EXIT_INCOMPLETE = 6
