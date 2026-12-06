from __future__ import annotations


class NodeError(Exception):
    """A node directory is invalid, or nodes are inconsistent with each other."""


class DuplicateError(NodeError):
    """Raised when a duplicate node is found."""


class NotFoundError(NodeError):
    """Raised when a node is not found."""
