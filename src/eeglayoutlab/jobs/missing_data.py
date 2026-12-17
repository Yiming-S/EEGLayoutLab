"""What a request needs that this installation does not have, said with the command that installs or repairs it.

The service, the command line and the Python interface refuse a request before anything is computed when a data
package it needs is missing; this module says which packages and how to install them, in one place, for all three.
It reads files and the package index only, imports neither Pydantic nor the service, and changes no key: what it
says replaces a refusal or a fault the request met anyway.

- **The base model data.** ``base_installed(root)``: the bank's pointer (``data_packages.marker('base')``) is where
  the service reads it (``data_packages.Locations``: under the root, or in the installed package). Without it the
  identity of every search and evaluation fails on that file, a fault (500) rather than a refusal; the service then
  answers ``BASE_MISSING`` (400, which the web app turns into the install command of ``base``) and the command line
  refuses before it computes (``cli.run``).
- **The design heads of a shared layout.** ``installed_heads(root)``: the heads whose scalp-node table pointer
  (``results/v2/heads/<id>/table.json``) is where a worker reads it, in the root or the store, as the data status
  lists them. ``head_shortfall(root, requested)`` compares a shared layout's ``design_head_ids`` with them (and with
  the ready personal heads of a workspace, when the service gives its ``PersonalHeadDirectory``): every requested
  head that is a package must be installed, and at least two design heads must be usable. Its ``message`` (Chinese,
  for the service and the records of the command line) and ``english`` (the Python interface; the same text as the
  catalogs of the web app give, ``cli.english``) name every missing head package and the command that installs
  it: ``eeglayoutlab data install head-<id>``, with ``--from <URL|DIR>`` and a note for a package that is not
  published (no download URL in the package index); with fewer than two usable heads they say how many are installed
  and what to add (the requested heads that are missing and, when those would not make two, the other heads of the
  index that are not installed, the published ones, else all). A requested id that is neither installed nor in the
  index is named as such.
  ``shared_refusal`` replaces the service's two refusals of such a request, ``共用布局至少需要两个不同的设计头模``
  when fewer than two heads are installed, and ``该头模或其头皮节点表尚未预计算`` when a chosen head is not installed;
  any other refusal stays as it is (a head that is installed and cannot be read, a missing native interpreter).
- **Installed and damaged.** ``damaged_packages(root)``: the packages of the store that the root does not hold
  and whose files differ from their manifests in presence, kind or size (``Store.size_problems``; ``eeglayoutlab
  data verify`` compares the SHA-256 too), each with its problems. ``doctor`` and ``/api/data-status`` report them
  with the command that repairs them (``data.cli.repair_command``) instead of "not installed".
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import pathlib
import re
from typing import Any, Callable, Optional, Sequence

from ..data import catalog
from ..data.manifest import PackageError
from . import data_packages, nodepath

__all__ = ['BASE_MISSING', 'BASE_MISSING_ENGLISH', 'HeadShortfall', 'base_installed', 'damaged_packages',
           'head_shortfall', 'installed_heads', 'shared_refusal', 'valid_head_ids']

BASE_MISSING = '尚未安装基础模型数据（数据包 base）；未进行计算'
BASE_MISSING_ENGLISH = 'Base model data (the data package base) is not installed; nothing was computed'
# The messages of ``head_shortfall``, in Chinese and in English (the catalog's entries for the web app and
# ``cli.english``: webapp/lib/i18n/catalog.json).
SHARED_NOT_INSTALLED = ('共用布局所选的头模尚未安装：{0}；未进行计算。{1}',
                        'The heads chosen for the shared layout are not installed: {0}; nothing was computed. {1}')
SHARED_ONE_INSTALLED = ('共用布局至少需要两个已安装的设计头模，目前只安装了 1 个（{0}）；未进行计算。{1}',
                        'A shared layout needs at least two installed design heads, and only one is installed ({0}); '
                        'nothing was computed. {1}')
SHARED_NONE_INSTALLED = ('共用布局至少需要两个已安装的设计头模，目前没有安装任何头模；未进行计算。{0}',
                         'A shared layout needs at least two installed design heads, and none is installed; nothing '
                         'was computed. {0}')
SHARED_UNKNOWN = ('共用布局所选的头模既未安装，也不在本版本的数据包索引中：{0}；未进行计算',
                  "The heads chosen for the shared layout are neither installed nor in this version's package index: "
                  '{0}; nothing was computed')
INSTALL = ('安装命令：{0}', 'Install with: {0}')
INSTALL_UNPUBLISHED = ('安装命令：{0}（{1} 尚未发布，须用 --from 指定数据镜像）',
                       'Install with: {0} ({1} not published yet: name a data mirror with --from)')
MIRROR = '<URL|DIR>'
HEADS = 'results/v2/heads'
# ``jobs.personal_heads.PERSONAL_HEAD_ID``, not imported here: the Python interface does not load the service's
# modules (``tests/test_api.py``).
_PERSONAL = re.compile(r'personal-[0-9a-f]{12}')
# A head's id, as ``forward.head_package.HEAD_ID`` and ``schemas.radius_search.HEAD_ID_PATTERN`` check it (at most 40
# characters); neither is imported here, one loads NumPy and SciPy, the other Pydantic.
_HEAD_ID = re.compile(r'[a-z0-9]+(?:[_-][a-z0-9]+)*')


def valid_head_ids(ids: Any) -> bool:
    """Whether ``ids`` is a list of head ids. Only such a list reaches the shortfall: one with another item (``None``
    among them) keeps its own refusal, that of the id."""
    return isinstance(ids, list) and all(isinstance(head, str) and len(head) <= 40 and _HEAD_ID.fullmatch(head)
                                         for head in ids)


def _locations(root: str, data_dir: Optional[Any]) -> data_packages.Locations:
    return data_packages.locations(root, pathlib.Path(data_dir).expanduser() if data_dir else None)


def base_installed(root: str, data_dir: Optional[Any] = None) -> bool:
    """Whether the bank's pointer, the marker of ``base``, is where the service and its workers read it."""
    where = _locations(root, data_dir)
    return os.path.isfile(where.path(data_packages.marker(data_packages.BASE)))


def damaged_packages(root: str, data_dir: Optional[Any] = None) -> dict[str, list[str]]:
    """``{name: problems}`` of the installed packages the root does not hold whose files are missing, not regular
    files or not of their manifest's size (``Store.size_problems``), by name."""
    where = _locations(root, data_dir)
    try:
        installed = where.store.installed()
    except OSError:
        return {}
    found = {}
    for item in installed:
        name = item.manifest.name
        if where.in_root(name):
            continue
        problems = where.store.size_problems(item)
        if problems:
            found[name] = problems
    return dict(sorted(found.items()))


def _head_id(value: Any) -> bool:
    try:
        return catalog.parse_name(f'head-{value}')[0] == 'head'
    except PackageError:
        return False


def installed_heads(root: str, data_dir: Optional[Any] = None,
                    available: Optional[Callable[[str], bool]] = None) -> list[str]:
    """The ids of the heads whose scalp-node table pointer is where a worker reads it (``available(id)``, else a
    file at ``Locations.path``): the heads of the root and the installed head packages, sorted."""
    where = _locations(root, data_dir)
    candidates = set(where.heads())
    try:
        candidates.update(entry.name for entry in os.scandir(nodepath.join(root, HEADS)) if entry.is_dir())
    except OSError:
        pass
    check = available or (lambda head: os.path.isfile(where.path(f'{HEADS}/{head}/table.json')))

    def present(head: str) -> bool:
        try:
            return _head_id(head) and bool(check(head))
        except Exception:  # noqa: BLE001 - a head that cannot be looked at is not installed
            return False
    return sorted(head for head in candidates if present(head))


def _ready_personal(personal: Any) -> list[str]:
    """The ready personal heads of a workspace's ``PersonalHeadDirectory``, sorted; none without one."""
    if personal is None:
        return []
    from .personal_heads import HEADS as PERSONAL_HEADS

    try:
        names = os.listdir(nodepath.join(personal.workspace, PERSONAL_HEADS))
    except OSError:
        return []
    ready = []
    for name in sorted(names):
        if _PERSONAL.fullmatch(name):
            try:
                personal.directory(name)
            except (ValueError, OSError):
                continue
            ready.append(name)
    return ready


def _index(root: str) -> Optional[Any]:
    from ..adapters import resources
    from ..data.index import load_index

    try:
        return load_index(pathlib.Path(resources.path('data/packages.json', root)))
    except (PackageError, ValueError, OSError):
        return None


@dataclass(frozen=True)
class HeadShortfall:
    """Why a shared layout cannot be searched with the heads installed. ``installed``: the usable design heads (head
    packages and ready personal heads); ``missing``: the requested heads that are not installed; ``packages``: the
    packages to install (``head-<id>``: the requested heads, sorted, then the others of the index that two usable heads
    need; for ``unknown`` heads, the names they would have); ``unknown``: the
    requested heads that are neither installed nor in the package index; ``message`` and ``english``: what to say."""
    installed: tuple[str, ...]
    missing: tuple[str, ...]
    packages: tuple[str, ...]
    unknown: tuple[str, ...]
    message: str
    english: str


def _install_sentence(packages: Sequence[str], index: Any) -> tuple[str, str]:
    """The install commands of ``packages``: the published ones in one command, the others in one with ``--from``
    and a note, in Chinese and in English."""
    def published(name: str) -> bool:
        if index is None:  # an index that cannot be read adds no --from, as ``data.cli`` does
            return True
        try:
            return all(entry.urls for entry in index.resolve([name]))
        except PackageError:
            return False

    ready = [name for name in packages if published(name)]
    later = [name for name in packages if not published(name)]
    commands = [f'eeglayoutlab data install {" ".join(names)}{suffix}'
                for names, suffix in ((ready, ''), (later, f' --from {MIRROR}')) if names]
    command = ' && '.join(commands)
    if not later:
        return INSTALL[0].format(command), INSTALL[1].format(command)
    return (INSTALL_UNPUBLISHED[0].format(command, '、'.join(later)),
            INSTALL_UNPUBLISHED[1].format(command, ', '.join(later)))


def head_shortfall(root: str, requested: Sequence[Any], *, personal: Any = None, data_dir: Optional[Any] = None,
                   available: Optional[Callable[[str], bool]] = None) -> Optional[HeadShortfall]:
    """Why the heads ``requested`` for a shared layout cannot be searched (``HeadShortfall``), or ``None`` when
    every requested head that is a package is installed and at least two design heads are usable. A requested
    personal head is the workspace's to check (``IdentityError(NOT_READY)`` when it is not ready)."""
    chosen = sorted({head for head in requested if isinstance(head, str) and not _PERSONAL.fullmatch(head)})
    heads = installed_heads(root, data_dir, available)
    usable = tuple(sorted({*heads, *_ready_personal(personal)}))
    missing = tuple(head for head in chosen if head not in heads)
    if not missing and len(usable) >= 2:
        return None
    index = _index(root)
    known = index.by_name if index is not None else None
    unknown = tuple(head for head in missing if known is not None and f'head-{head}' not in known)
    if unknown:
        listed = [f'head-{head}' for head in unknown]
        return HeadShortfall(usable, missing, tuple(listed), unknown, SHARED_UNKNOWN[0].format('、'.join(unknown)),
                             SHARED_UNKNOWN[1].format(', '.join(unknown)))
    add = list(missing)
    if len(usable) + len(add) < 2 and known is not None:
        # Installing the requested heads would still leave fewer than two: name the other heads of the index that are
        # not installed too, the published ones (or, when none is, all of them).
        others = sorted(name[len('head-'):] for name in known if name.startswith('head-')
                        and name[len('head-'):] not in usable and name[len('head-'):] not in add)
        downloadable = [head for head in others if all(entry.urls for entry in index.resolve([f'head-{head}']))]
        add += downloadable or others
    packages = tuple(f'head-{head}' for head in add)
    sentence = _install_sentence(packages, index) if packages else ('', '')
    if len(usable) >= 2:
        template = SHARED_NOT_INSTALLED
        chinese = template[0].format('、'.join(packages), sentence[0])
        english = template[1].format(', '.join(packages), sentence[1])
    elif usable:
        chinese = SHARED_ONE_INSTALLED[0].format(usable[0], sentence[0])
        english = SHARED_ONE_INSTALLED[1].format(usable[0], sentence[1])
    else:
        chinese = SHARED_NONE_INSTALLED[0].format(sentence[0])
        english = SHARED_NONE_INSTALLED[1].format(sentence[1])
    return HeadShortfall(usable, missing, packages, (), chinese, english.rstrip())


def shared_refusal(root: str, raw: Any, error: BaseException, *, personal: Any = None,
                   data_dir: Optional[Any] = None) -> Optional[ValueError]:
    """The refusal that says which heads to install, in place of ``error``, for the submission ``raw`` of a shared
    layout (its ``design_head_ids`` a list): the schema's ``DESIGN_HEAD_IDS_VALUE`` when fewer than two heads are
    installed, the identity's ``NOT_PRECOMPUTED`` when a chosen head is not installed. ``None`` for any other error,
    any other request (``design_head_ids`` with an item that is no head id among them) and a root without ``base``
    (its own refusal comes first)."""
    from ..schemas.radius_search import DESIGN_HEAD_IDS_VALUE
    from .head_search import NOT_PRECOMPUTED

    ids = raw.get('design_head_ids') if isinstance(raw, dict) else None
    if not valid_head_ids(ids) or not isinstance(error, ValueError):
        return None
    text = str(error)
    if text not in (DESIGN_HEAD_IDS_VALUE, NOT_PRECOMPUTED) or not base_installed(root, data_dir):
        return None
    shortfall = head_shortfall(root, ids, personal=personal, data_dir=data_dir)
    if shortfall is None:
        return None
    if text == DESIGN_HEAD_IDS_VALUE and len(shortfall.installed) >= 2:
        return None  # enough heads are installed: the person chooses two of them
    if text == NOT_PRECOMPUTED and not shortfall.missing:
        return None  # every chosen head is installed: the identity's own reason stands
    return ValueError(shortfall.message)
