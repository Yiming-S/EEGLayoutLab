"""The host's own code of plugins (design 0006, sections 3 to 5; plan 0006): private, so that its mechanics can change
without a new ``eeglayoutlab.plugins.API_VERSION``. A plugin imports none of it; the conformance kit may.

- ``options``: the check of a plugin's declarations and the canonical form of its options (slice 2).

Discovery, loading and a plugin's identity join this package in later slices. No worker imports it yet, so it is in
no worker's closure and changes no key.
"""
