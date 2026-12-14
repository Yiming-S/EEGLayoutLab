"""The conformance kit of plugins (design 0006, section 9): plain functions that a plugin's own tests call, and that
``eeglayoutlab plugins check`` is to run. Each checks one rule of ``eeglayoutlab.plugins`` and raises
``AssertionError`` that says what failed, so that a test runner reports a failure; it returns ``None`` when the rule
holds.

This is its start (plan 0006, slice 1): the range of interface versions a plugin declares. The declarations and the
canonical form of options, the values a plugin returns, repeated and reordered calls, the resolver's report and the
contract join it as the host gains them.

The kit may call the host's private code (the canonical form, the resolver), which a plugin itself never imports. It
imports that code inside its functions only, so that importing the kit loads nothing of the host and sets nothing
(tests/cli/test_package_layers.py, tests/test_science_import.py).
"""
from __future__ import annotations

from typing import Any

from . import API_VERSION, _accepts

__all__ = ['check_api_range']


def _name(plugin: Any) -> str:
    return getattr(plugin, '__qualname__', None) or type(plugin).__qualname__


def check_api_range(plugin: Any) -> None:
    """``plugin``, a plugin class, declares ``api``: a range in the grammar of a data package's ``accepts_code``,
    every clause of it in the grammar, that this interface's ``API_VERSION`` meets."""
    declared = getattr(plugin, 'api', None)
    if not isinstance(declared, str):
        raise AssertionError(f"{_name(plugin)} declares no 'api', the range of interface versions it accepts "
                             f"(such as '>=0.1.0,<0.2.0')")
    # Clause by clause, since the grammar's reader stops at the first clause that fails.
    for clause in declared.split(','):
        try:
            _accepts(clause, API_VERSION)
        except ValueError:
            raise AssertionError(f'{_name(plugin)}.api {declared!r} has a clause outside the grammar: {clause!r}') \
                from None
    if not _accepts(declared, API_VERSION):
        raise AssertionError(f'{_name(plugin)}.api {declared!r} does not accept this interface, {API_VERSION}')
