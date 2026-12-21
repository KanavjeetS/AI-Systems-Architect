"""Exceptions shared by the core modules.

Core functions raise :class:`InputError` for anything the caller can fix (a bad path,
an unparseable manifest, an empty document). The MCP layer turns these into tool
errors the model can read; anything else is treated as a bug.
"""

from __future__ import annotations


class SynapseError(Exception):
    """Base class for SYNAPSE-X errors."""


class InputError(SynapseError, ValueError):
    """The caller supplied input that cannot be processed."""


class ConfigError(SynapseError):
    """The process environment is misconfigured (e.g. a provider without a key)."""
