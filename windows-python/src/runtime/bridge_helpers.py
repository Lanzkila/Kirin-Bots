"""Helpers for registering grouped Pycord bridge commands with legacy prefixes."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any


def grouped_bridge_command(
    bot: Any,
    group: Any,
    *,
    name: str,
    description: str,
) -> Callable[[Callable[..., Any]], Any]:
    """Register one slash subcommand and preserve its old root prefix command.

    Pycord bridge groups move the prefixed variant under the group as well.
    A detached copy keeps the historical prefix (for example, !warn) available
    while the slash command is organized as /moderation warn.
    """

    def decorate(callback: Callable[..., Any]) -> Any:
        command = group.command(name=name, description=description)(callback)
        ext_variant = getattr(command, "ext_variant", None)
        copier = getattr(ext_variant, "copy", None)
        if not callable(copier):
            raise TypeError(
                f"Bridge subcommand {name!r} does not expose a copyable prefix command."
            )

        prefix_alias = copier()
        if hasattr(prefix_alias, "parent"):
            prefix_alias.parent = None
        bot.add_command(prefix_alias)
        return command

    return decorate


__all__ = ["grouped_bridge_command"]