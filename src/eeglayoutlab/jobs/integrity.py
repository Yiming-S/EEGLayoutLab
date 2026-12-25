"""File digests for scientific identities and their checks: Node's ``InputIntegrity``
(``webapp/server/local-input-integrity.mjs``), extended in the installed form with a second base for ``environment:``
rows (design 0002, phase 3 slice 3), for personal heads (plan 0005 slice 14) a third for ``workspace:`` rows, and a
fourth for ``code:`` rows, the files of the code tree (phase 4, slice 13).

Under the service's own rules it hashes the code an identity names (``identity.code_digests``) and the files a check
compares (a radius result's forward inputs, an editor parent's report). The rows of files that the Node host's
identities held, the ``environment:`` and ``workspace:`` rows among them, are hashed under its rules alone
(``tests/service/key_parity_support.frozen_node_rules``): the service's identities hold no rows, and their
``digests`` left in phase 4, slice 14."""
from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Iterable, Optional

from ..schemas import jsjson
from . import nodefs, nodepath
from . import identity as identity_rules
from .identity import UNDEFINED, IdentityError, JSTypeError, _js_string, _member, _path, _same, js_truthy

__all__ = ['InputIntegrity', 'BANK_POINTER', 'ADMISSION_POINTER', 'ENVIRONMENT_PREFIX', 'WORKSPACE_PREFIX',
           'MASK_CHECKED_VERSIONS']

BANK_POINTER = 'results/v2/current_multiregion_bank.json'
ADMISSION_POINTER = 'results/v2/current_surface_admissibility.json'
ENVIRONMENT_PREFIX = 'environment:'
# A file of the code tree C when C is not the root's ``src`` (phase 4, slice 13): resolved in C, kept inside it.
CODE_PREFIX = 'code:'
WORKSPACE_PREFIX = 'workspace:'
_SHA256 = re.compile('[a-f0-9]{64}')
# Radius versions whose results the input check also checks the surface mask of, besides every ``strict-radius-local/3``
# result (Node's check): the search versions since the work budget, this tree's among them. Their keys hold
# the admission pointer's bytes, not the mask's, so a mask rewritten in place behind an unchanged pointer is caught only
# here. Python only: the frozen Node host keeps its ``strict-radius-local/3`` rule.
MASK_CHECKED_VERSIONS = ('strict-radius-local/8-work-budget', 'strict-radius-local/9-exact-construction-fallback',
                         'strict-radius-local/10-final-deadline-check', 'strict-radius-local/11-field-objective',
                         'strict-radius-local/12-shared-spacing', 'strict-radius-local/13-own-stage-merit')


def _stamp(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class InputIntegrity:
    """SHA-256 of files inside the checkout (and, in the installed form, ``environment:`` rows inside the conda
    prefix P), read stably and memoized by real path and stat stamp.

    Node resolves the root and the inputs with different functions (``nodefs``): the root with
    ``fs.realpathSync`` (link targets lexically, its spelling kept) and each input with ``fs.promises.realpath``
    (``realpath(3)``: physically, and on macOS in the on-disk letter case and Unicode normalization). An input
    is digested only when that real path starts with ``root + '/'``, so on macOS a root spelled in another case
    or normalization than on disk refuses every input, and a link whose target spells the root differently is
    still inside it.

    When ``environment`` is given (the real path of P in the installed form, U17), only rows prefixed with
    ``environment:`` resolve against ``environment``, and their real path must start with ``environment + '/'``;
    without ``environment`` any ``environment:`` row is refused with ``输入文件超出本项目``, and non-prefixed rows
    never resolve against ``environment``. A missing file raises ``FileNotFoundError``, as Node rejects with
    ``ENOENT``; every system error carries Node's syscall and path (``nodefs.system_error``), so its message is
    Node's. The memo never enters a key.

    When ``workspace`` is given (the workspace W of the service, plan 0005 slice 14), rows prefixed with
    ``workspace:`` resolve against the real path of W (``realpath(3)``, taken at the first such row, since the
    service builds this object before the queue creates W) and must stay inside it, as ``environment:`` rows stay
    inside P: a personal head's package and table live in ``W/heads/<id>/`` and enter its identity as
    ``workspace:heads/<id>/...``. Without ``workspace`` such a row is refused with ``输入文件超出本项目``, and
    non-prefixed rows never resolve against W.
    """

    def __init__(self, root: str, environment: Optional[str] = None, workspace: Optional[str] = None):
        self.root = nodefs.realpath_sync(nodepath.resolve(root))
        self.environment = (nodefs.realpath_sync(nodepath.resolve(environment))
                            if environment is not None else None)
        self._workspace = nodepath.resolve(workspace) if workspace is not None else None
        self._workspace_real: Optional[str] = None
        self._code: Optional[str] = None
        self._memo: dict[str, tuple[tuple[int, int, int, int, int], str]] = {}

    @property
    def code(self) -> str:
        """The real path of the code tree C of the root (``adapters.resources.code_tree``)."""
        if self._code is None:
            from ..adapters import resources

            self._code = nodefs.realpath_sync(resources.code_tree(self.root))
        return self._code

    @property
    def workspace(self) -> Optional[str]:
        """The real path of W, or ``None`` without a workspace; raises Node's system error while W is missing."""
        if self._workspace is None:
            return None
        if self._workspace_real is None:
            self._workspace_real = nodefs.realpath(self._workspace)
        return self._workspace_real

    def _resolve_entry(self, path: Any) -> tuple[Optional[str], Any, str]:
        """``(base, sub, resolved)``: ``base`` is ``'environment'``, ``'workspace'`` or ``None`` for the root."""
        if isinstance(path, str) and path.startswith(ENVIRONMENT_PREFIX):
            sub = path[len(ENVIRONMENT_PREFIX):]
            base = self.environment if self.environment is not None else self.root
            return 'environment', sub, nodepath.resolve(base, sub)
        if isinstance(path, str) and path.startswith(CODE_PREFIX):
            sub = path[len(CODE_PREFIX):]
            return 'code', sub, nodepath.resolve(self.code, sub)
        if isinstance(path, str) and path.startswith(WORKSPACE_PREFIX):
            sub = path[len(WORKSPACE_PREFIX):]
            base = self.workspace if self.workspace is not None else self.root
            return 'workspace', sub, nodepath.resolve(base, sub)
        # A file of a data package the root does not hold is in the package's installed directory (slice 9).
        return None, path, nodepath.resolve(self._base(path), path)

    def _base(self, path: Any) -> str:
        """The directory a row without a prefix is resolved against and must stay inside: the root, or the
        installed directory of the data package the path is a file of (``data_packages.Locations.base_of``)."""
        from . import data_packages  # here: data_packages imports this module

        return data_packages.locations(self.root).base_of(path)

    def _real_entry(self, kind: Optional[str], sub: Any, resolved: str) -> str:
        if kind is not None:
            base = {'environment': self.environment, 'workspace': self.workspace, 'code': self.code}[kind]
            if base is None or not sub or nodepath.is_absolute(sub):
                raise IdentityError('输入文件超出本项目')
            path = nodefs.realpath(resolved)
            if not path.startswith(base + '/'):
                raise IdentityError('输入文件超出本项目')
            return path
        path = nodefs.realpath(resolved)
        if not path.startswith(self._base(sub) + '/'):
            raise IdentityError('输入文件超出本项目')
        return path

    def _known(self, path: str, stamp: tuple[int, int, int, int, int]):
        """The memoized digest when the file still has the stamp it was hashed with."""
        known = self._memo.get(path)
        return known[1] if known is not None and known[0] == stamp else None

    def _read(self, path: str, stamp: tuple[int, int, int, int, int]) -> str:
        """``createReadStream(path)`` read to the end, then the stamp again: a directory fails here (``EISDIR``)."""
        sha = hashlib.sha256()
        for chunk in nodefs.read_stream(path):
            sha.update(chunk)
        if _stamp(nodefs.stat(path)) != stamp:
            raise IdentityError('输入文件正在变化')
        digest = sha.hexdigest()
        self._memo[path] = (stamp, digest)
        return digest

    def digest(self, relative_path: str) -> str:
        """``await inputs.digest(relativePath)``."""
        return self.digest_all([relative_path])[relative_path]

    def digest_all(self, files: Iterable[Any]) -> dict[str, str]:
        """``Object.fromEntries(await Promise.all(files.map(async (p) => [p, await inputs.digest(p)])))``.

        A repeated path keeps its first position. Node starts every digest at once, so the error ``Promise.all``
        reports is the first to settle, not the first in the list. Errors thrown before any I/O settle first,
        in microtask order: a path that is not a string (``path.resolve``'s ``ERR_INVALID_ARG_TYPE``) before a
        path with a NUL byte (``realpath``'s argument check, one ``await`` deeper). Each digest then waits for
        ``realpath``, ``stat``, the stream's ``open`` and its reads in turn. With one thread-pool worker libuv runs
        the queued requests strictly in order, so the inputs move through these stages together, in list order:
        every real path (``ENOENT``, ``ELOOP``, outside the project) is resolved before any input is opened
        (``EACCES``; a directory opens), and every input is opened before any is read (``EISDIR``). This method
        reproduces that order.
        """
        files = list(files)
        entries = [self._resolve_entry(path) for path in files]
        for _, _, resolved in entries:
            nodefs.check_path(resolved)
        real = [self._real_entry(kind, sub, resolved) for kind, sub, resolved in entries]
        stamps = [_stamp(nodefs.stat(path)) for path in real]
        known = [self._known(path, stamp) for path, stamp in zip(real, stamps)]
        for path, digest in zip(real, known):
            if digest is None:
                nodefs.open_check(path)
        digests: dict[str, str] = {}
        for path, real_path, stamp, digest in zip(files, real, stamps, known):
            digests[path] = digest if digest is not None else self._read(real_path, stamp)
        return digests

    def _read_json(self, relative_path: str) -> Any:
        """``JSON.parse(await readFile(join(this.root, relativePath), 'utf8'))``: no containment, links followed."""
        return jsjson.parse(nodefs.decode(nodefs.read_file(nodepath.join(self._base(relative_path), relative_path))))

    def verify(self, provenance: Any) -> None:
        """``await inputs.verify(provenance)`` (local-input-integrity.mjs:20-35): a radius result's forward inputs
        (the bank pointer, bank, candidates, report and, for ``strict-radius-local/3`` results and the versions in
        ``MASK_CHECKED_VERSIONS``, the surface mask the admission pointer names) still have the digests the result
        recorded. Raises ``IdentityError`` with Node's message; the checks and digests run one after another in Node's
        order, so the first failure is Node's. Since phase 4, slice 9 the digests are those of the base package's
        files (``identity.DATA_RULES.file_digest``), which the key of a search names; a recorded path that is no
        file of the package fails the check, and a package that cannot be identified is refused as such."""
        rules = identity_rules.DATA_RULES  # read now: the comparisons with the Node host replace it
        pointer = self._read_json(BANK_POINTER)
        if (not js_truthy(provenance)
                or not _same(_member(provenance, 'bank_path'), _member(pointer, 'path'))
                or not _same(_member(provenance, 'geometry_path'), _member(pointer, 'candidates'))
                or not _same(_member(provenance, 'bank_sha256'), _member(pointer, 'sha256'))):
            raise IdentityError('缓存前向模型身份不一致')
        entries = [
            (BANK_POINTER, _member(provenance, 'pointer_sha256')),
            (_member(pointer, 'path'), _member(provenance, 'bank_sha256')),
            (_member(pointer, 'candidates'), _member(provenance, 'geometry_sha256')),
            (_member(pointer, 'report'), _member(provenance, 'bank_report_sha256')),
        ]
        version = _member(provenance, 'algorithm_version')
        if version is not None and version is not UNDEFINED and not isinstance(version, str):
            raise JSTypeError('provenance.algorithm_version?.startsWith is not a function')
        if isinstance(version, str) and (version.startswith('strict-radius-local/3')
                                         or version in MASK_CHECKED_VERSIONS):
            admission = self._read_json(ADMISSION_POINTER)
            if (not _same(_member(admission, 'path'), _member(provenance, 'surface_admissibility_path'))
                    or not _same(_member(admission, 'sha256'), _member(provenance, 'surface_admissibility_sha256'))
                    or not _same(_member(admission, 'schema_version'),
                                 _member(provenance, 'surface_admissibility_version'))):
                raise IdentityError('外部表面筛选版本已改变，请重新计算')
            entries.append((_member(admission, 'path'), _member(admission, 'sha256')))
        for path, expected in entries:
            # RegExp.prototype.test converts its argument to a string; the comparison with the digest is strict.
            if not _SHA256.fullmatch(_js_string(expected)) or not _same(rules.file_digest(self, _path(path)), expected):
                raise IdentityError('本地前向数据发生变化，不能使用旧缓存；请核对模型文件')
