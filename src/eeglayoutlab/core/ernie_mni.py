"""Ernie native <-> MNI mapping and scalp surface projection (``webapp/lib/ernie-mni.ts``, U13): the names of
before, from the two parts the module became.

- Finding and reading ``ernie-mni-mapping.json``, ``models/ernie/scalp.bin`` and ``data/ernie-scalp-mni.bin`` under
  ``R/webapp/public`` and checking their digests: ``eeglayoutlab.adapters.model_data``.
- The surface and the transfer of points between the two frames: ``eeglayoutlab.core.geometry.ernie_surface``,
  which reads no file and knows no root.

New code imports from the two parts; this module only keeps its seven public names and ``MAPPING_REL``. The modules of ``core`` that still
take a root and load the mapping themselves reach the loader through it until they take the mapping as a value.
"""
from __future__ import annotations

from ..adapters.model_data import MAPPING_REL, load_mapping, surface_from_buffers, verified_surface
from .geometry.ernie_surface import ErnieMniSurface, ernie_to_mni, mni_to_ernie, project_onto_scalp

__all__ = [
    'ErnieMniSurface', 'load_mapping', 'verified_surface', 'surface_from_buffers',
    'ernie_to_mni', 'mni_to_ernie', 'project_onto_scalp',
]
