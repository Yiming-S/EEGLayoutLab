"""The model data the web app also serves: where it is, how it is read and that it is what the mapping says.

The Ernie-MNI mapping (``data/ernie-mni-mapping.json``), the two scalp buffers it names and checks by digest, and
the cortical ROI atlas (``models/ernie/source-roi.json``) are files of ``webapp/public`` whose copies are resources of
the package (phase 4, slice 13, ``adapters.resources``). ``public_dir`` finds that directory among the resources of
a root's code tree (the root's ``src`` when it holds the package, else this package's): no root is needed, and a
root that is given must exist (``jobs.runtime.repository_root``, with Node's path rules), so a mistyped one is
named, not passed over. The
science core takes what is read here as parsed values (``core.geometry.ernie_surface``,
``core.models.cortical_prior``).

Each file is parsed once per path and kept: the callers compare and keep the returned objects.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional

from ..core.geometry.ernie_surface import ErnieMniSurface, unpack_surface
from ..jobs import nodepath
from ..jobs.runtime import repository_root
from ..schemas import jsjson
from . import resources

__all__ = ['public_dir', 'load_mapping', 'mapping_of', 'load_roi_atlas', 'surface_from_buffers', 'verified_surface']

MAPPING_REL = 'webapp/public/data/ernie-mni-mapping.json'
_MAPPING_MEMO: dict[str, dict[str, Any]] = {}
_ATLAS_MEMO: dict[str, dict[str, Any]] = {}


def _root(root: Optional[str]) -> Optional[str]:
    """``root`` normalized, when it is given and exists (``ValueError`` otherwise); ``None`` for ``None`` or ``''``."""
    return repository_root(nodepath.resolve(root)) if root else None


def public_dir(root: Optional[str] = None) -> str:
    """``webapp/public`` among the resources for the root ``root`` (``resources.base``; this package's for ``None``
    or ``''``)."""
    return nodepath.join(resources.base(_root(root)), 'webapp/public')


def load_mapping(root: Optional[str] = None) -> dict[str, Any]:
    """Loads and caches the resource ``webapp/public/data/ernie-mni-mapping.json``."""
    path = resources.path(MAPPING_REL, _root(root))
    cached = _MAPPING_MEMO.get(path)
    if cached is not None:
        return cached
    data = jsjson.parse(Path(path).read_text(encoding='utf-8'))
    _MAPPING_MEMO[path] = data
    return data


class _MappingOfRoot(Mapping[str, Any]):
    """The Ernie-MNI mapping of a root, read (``load_mapping``) when it is first used."""

    __slots__ = ('_root', '_read')

    def __init__(self, root: Optional[str]) -> None:
        self._root = root
        self._read: Optional[dict[str, Any]] = None

    def _mapping(self) -> dict[str, Any]:
        if self._read is None:
            self._read = load_mapping(self._root)
        return self._read

    def __getitem__(self, key: str) -> Any:
        return self._mapping()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._mapping())

    def __len__(self) -> int:
        return len(self._mapping())


def mapping_of(root: Optional[str] = None) -> Mapping[str, Any]:
    """The Ernie-MNI mapping of ``root`` as a mapping that is read when it is first used. A function that is given
    it checks what else it was given first and meets a root that is not there only when it needs the mapping, in
    the order it did when it loaded the mapping itself; a path that needs no mapping reads no file."""
    return _MappingOfRoot(root)


def load_roi_atlas(root: Optional[str] = None) -> dict[str, Any]:
    """Loads and caches the resource ``webapp/public/models/ernie/source-roi.json``."""
    path = resources.path('webapp/public/models/ernie/source-roi.json', _root(root))
    cached = _ATLAS_MEMO.get(path)
    if cached is not None:
        return cached
    data = jsjson.parse(Path(path).read_text(encoding='utf-8'))
    _ATLAS_MEMO[path] = data
    return data


def surface_from_buffers(scalp: bytes, mni_buffer: bytes, mapping: Optional[dict[str, Any]] = None) -> ErnieMniSurface:
    """``surfaceFromBuffers``: the surface of the two buffers by ``mapping``, for ``None`` that of the root in force."""
    if mapping is None:
        mapping = load_mapping()
    return unpack_surface(scalp, mni_buffer, mapping)


def verified_surface(
    scalp: Optional[bytes] = None,
    mni_buffer: Optional[bytes] = None,
    *,
    root: Optional[str] = None,
) -> ErnieMniSurface:
    """``verifiedSurface``: checks SHA-256 of both binary buffers against ``ernie-mni-mapping.json``."""
    mapping = load_mapping(root)
    if scalp is None or mni_buffer is None:
        pub = public_dir(root)
        scalp_file = str(mapping['scalp_buffer']['file']).lstrip('/')
        mni_file = str(mapping['mni_buffer']['file']).lstrip('/')
        try:
            if scalp is None:
                scalp = Path(nodepath.join(pub, scalp_file)).read_bytes()
            if mni_buffer is None:
                mni_buffer = Path(nodepath.join(pub, mni_file)).read_bytes()
        except OSError as error:
            raise ValueError('无法读取Ernie–MNI映射数据。') from error
    scalp_hash = hashlib.sha256(scalp).hexdigest()
    mni_hash = hashlib.sha256(mni_buffer).hexdigest()
    if scalp_hash != mapping['scalp_buffer']['sha256'] or mni_hash != mapping['mni_buffer']['sha256']:
        raise ValueError('Ernie–MNI映射数据校验失败。')
    return surface_from_buffers(scalp, mni_buffer, mapping)
