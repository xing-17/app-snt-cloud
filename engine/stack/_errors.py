from __future__ import annotations


class StackError(Exception):
    """Base error for stack-related issues."""


class StackOutputError(StackError, ValueError):
    """A module returned an invalid output key or value."""
