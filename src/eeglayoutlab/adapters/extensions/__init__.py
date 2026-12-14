"""The host's own code of plugins (design 0006, sections 3 to 5; plan 0006): private, so that its mechanics can change
without a new ``eeglayoutlab.plugins.API_VERSION``. A plugin imports none of it; the conformance kit may.

- ``options``: the check of a plugin's declarations and the canonical form of its options (slice 2).
- ``resolver``: what a plugin runs, read from the installed files: its modules, resources, imports and dependencies,
  and what it refuses (slice 3).
- ``identity``: a plugin's entry of an identity's ``extensions`` member, its canonical text and digests (slice 3).

Discovery and loading join this package in later slices. No worker imports it yet, so it is in no worker's closure and
changes no key.
"""
