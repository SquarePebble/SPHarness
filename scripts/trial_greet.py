"""The first piece of the trial's greeting tool: turn a name into a greeting."""

from __future__ import annotations


def hello(name: str) -> str:
    """Greet ``name``: ``Hello, <name>!``, the name as given.

    An empty name (empty, or only whitespace) gives ``Hello!``; this never raises. Every greeting ends with ``!``.
    """
    if not name.strip():
        return "Hello!"
    return f"Hello, {name}!"


def goodbye(name: str) -> str:
    """Take leave of ``name``: ``Goodbye, <name>!``, the name as given.

    An empty name follows the rule of ``hello``: it gives ``Goodbye!``, and this never raises.
    """
    if not name.strip():
        return "Goodbye!"
    return f"Goodbye, {name}!"
