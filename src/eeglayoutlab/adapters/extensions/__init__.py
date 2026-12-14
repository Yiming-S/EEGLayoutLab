"""The host's own code of plugins (design 0006, sections 3 to 5; plan 0006): private, so that its mechanics can change
without a new ``eeglayoutlab.plugins.API_VERSION``. A plugin imports none of it; the conformance kit may.

- ``options``: the check of a plugin's declarations and the canonical form of its options (slice 2).
- ``resolver``: what a plugin runs, read from the installed files: its modules, resources, imports and dependencies,
  and what it refuses (slice 3).
- ``identity``: a plugin's entry of an identity's ``extensions`` member, its canonical text and digests (slice 3).
- ``loader``: the one loading boundary, the only ``EntryPoint.load()``, and the declaration document of a loaded class
  (slice 5).
- ``stamps``: the stamps of the catalog of plugins, which only the probe computes (slice 5).

The probe of plugins (``eeglayoutlab.workers.extension_probe``, slice 5) imports ``loader``, ``resolver``, ``stamps``
and what they import, so they are in its closure; no other worker imports this package yet, so no key of a
calculation changes. ``options`` needs the service's schemas and stays the service's.
"""
