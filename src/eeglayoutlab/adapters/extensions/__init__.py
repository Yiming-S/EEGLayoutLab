"""The host's own code of plugins (design 0006, sections 3 to 5; plan 0006): private, so that its mechanics can change
without a new ``eeglayoutlab.plugins.API_VERSION``. A plugin imports none of it; the conformance kit may.

- ``options``: the check of a plugin's declarations and the canonical form of its options (slice 2).
- ``resolver``: what a plugin runs, read from the installed files: its modules, resources, imports and dependencies,
  and what it refuses (slice 3).
- ``identity``: a plugin's entry of an identity's ``extensions`` member, its canonical text and digests, and the
  digest of the declaration a loaded class gives (slice 3; ``declaration_sha256``, the review of slice 7).
- ``loader``: the one loading boundary, the only ``EntryPoint.load()``, the declaration document of a loaded class
  (slice 5), and the loader that compiles a plugin's modules from the bytes it hashed (the review of slice 7).
- ``stamps``: the stamps of the catalog of plugins, which only the probe computes (slice 5).
- ``running``: what loads, calls and checks the plugins a request selects, in the worker that runs them and in the
  Python interface (slice 7).

The probe of plugins (``eeglayoutlab.workers.extension_probe``, slice 5) imports ``identity``, ``loader``,
``resolver``, ``stamps`` and what they import, and the design-evaluation worker (slice 7) imports ``running`` and what
it imports, so they are in those workers' closures: a change of one of them changes the key of every design
evaluation. The service imports none of them but ``options``, which needs the service's schemas and stays the
service's (the task system imports no module a worker runs).
"""
