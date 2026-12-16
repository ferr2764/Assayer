"""Errors the user can act on. Anything else is a bug."""


class AssayerError(Exception):
    """Base class; the message is safe to show to the MCP client."""


class ConfigError(AssayerError):
    """An environment variable is missing or invalid."""


class DatasetError(AssayerError):
    """The dataset cannot be used at all."""


class ScorerError(AssayerError):
    """An unknown scorer was requested, or a case has none."""


class TargetError(AssayerError):
    """The target cannot be run, as opposed to one case failing."""


class CompareError(AssayerError):
    """Two runs have nothing to compare."""


class ReportError(AssayerError):
    """A report cannot be written."""


class StorageError(AssayerError):
    """A run cannot be read or written."""
