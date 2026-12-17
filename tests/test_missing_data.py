"""``jobs.missing_data``: what a request needs that the installation does not have, said with the command that
installs it (fixes A and F of the 1.0.0 review of a clean installation).

The roots here plant their own package index (``src/eeglayoutlab/resources/data/packages.json``: a root that holds
code reads its resources there), so the messages do not depend on which packages the release publishes. The data
directory is each test's own (``tests/conftest.py``), so no package is installed but the heads a root holds.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from eeglayoutlab.cli.english import english
from eeglayoutlab.data.index import DataIndex, IndexEntry
from eeglayoutlab.jobs import missing_data
from eeglayoutlab.jobs.head_search import NOT_PRECOMPUTED
from eeglayoutlab.jobs.identity import IdentityError
from eeglayoutlab.schemas.radius_search import DESIGN_HEAD_IDS_VALUE

PERSONAL = 'personal-0123456789ab'


def _root(directory: Path, heads: tuple[str, ...] = (), base: bool = True) -> str:
    """A root with the heads ``heads`` (their scalp-node table pointers), the bank's pointer when ``base``, and an
    index of four heads: ``ernie_hd`` and ``ernie_xh`` published, ``ixi002`` and ``ixi013`` not."""
    (directory / 'src/eeglayoutlab/resources/data').mkdir(parents=True)
    (directory / 'src/eeglayoutlab/__init__.py').write_text('', encoding='utf-8')
    entry = IndexEntry('base', '1.0.0', 'base', '>=0.3.0', (), 0, 0, 'a' * 64, 'b' * 64,
                       ('https://example.test/b.json',))
    entries = [entry] + [replace(entry, name=f'head-{head}', kind='head', requires=('base',),
                                 urls=(f'https://example.test/{head}.json',) if head.startswith('ernie') else ())
                         for head in ('ernie_hd', 'ernie_xh', 'ixi002', 'ixi013')]
    (directory / 'src/eeglayoutlab/resources/data/packages.json').write_text(
        DataIndex('1.0.0', tuple(entries)).dumps(), encoding='utf-8')
    for head in heads:
        (directory / f'results/v2/heads/{head}').mkdir(parents=True)
        (directory / f'results/v2/heads/{head}/table.json').write_text('{}', encoding='utf-8')
    if base:
        (directory / 'results/v2').mkdir(parents=True, exist_ok=True)
        (directory / 'results/v2/current_multiregion_bank.json').write_text('{}', encoding='utf-8')
    return str(directory)


def _said(root: str, requested: list, **options) -> tuple[tuple[str, ...], str, str]:
    shortfall = missing_data.head_shortfall(root, requested, **options)
    assert shortfall is not None
    # The English is the catalog's translation of the Chinese, as the web app and the command line give it.
    assert english(shortfall.message) == shortfall.english
    return shortfall.packages, shortfall.message, shortfall.english


def test_every_missing_head_package_is_named_with_the_command_that_installs_it(tmp_path: Path) -> None:
    root = _root(tmp_path / 'two', ('ernie_hd', 'ernie_xh'))
    assert missing_data.installed_heads(root) == ['ernie_hd', 'ernie_xh']
    assert missing_data.head_shortfall(root, ['ernie_xh', 'ernie_hd']) is None
    assert _said(root, ['ixi013', 'ixi002', 'ernie_xh']) == (
        ('head-ixi002', 'head-ixi013'),
        '共用布局所选的头模尚未安装：head-ixi002、head-ixi013；未进行计算。安装命令：eeglayoutlab data install head-ixi002 '
        'head-ixi013 --from <URL|DIR>（head-ixi002、head-ixi013 尚未发布，须用 --from 指定数据镜像）',
        'The heads chosen for the shared layout are not installed: head-ixi002, head-ixi013; nothing was computed. '
        'Install with: eeglayoutlab data install head-ixi002 head-ixi013 --from <URL|DIR> (head-ixi002, head-ixi013 '
        'not published yet: name a data mirror with --from)')
    assert _said(root, ['nosuch', 'ernie_xh'])[2] == (
        "The heads chosen for the shared layout are neither installed nor in this version's package index: nosuch; "
        'nothing was computed')


def test_fewer_than_two_installed_heads_say_how_many_and_what_to_add(tmp_path: Path) -> None:
    one = _root(tmp_path / 'one', ('ernie_xh',))
    assert _said(one, ['ernie_xh', 'ixi002']) == (
        ('head-ixi002',),
        '共用布局至少需要两个已安装的设计头模，目前只安装了 1 个（ernie_xh）；未进行计算。安装命令：eeglayoutlab data install '
        'head-ixi002 --from <URL|DIR>（head-ixi002 尚未发布，须用 --from 指定数据镜像）',
        'A shared layout needs at least two installed design heads, and only one is installed (ernie_xh); nothing was '
        'computed. Install with: eeglayoutlab data install head-ixi002 --from <URL|DIR> (head-ixi002 not published '
        'yet: name a data mirror with --from)')
    # Nothing requested beyond the installed head: the published heads of the index that are not installed.
    assert _said(one, ['ernie_xh'])[2] == (
        'A shared layout needs at least two installed design heads, and only one is installed (ernie_xh); nothing was '
        'computed. Install with: eeglayoutlab data install head-ernie_hd')
    none = _root(tmp_path / 'none')
    assert _said(none, []) == (
        ('head-ernie_hd', 'head-ernie_xh'),
        '共用布局至少需要两个已安装的设计头模，目前没有安装任何头模；未进行计算。安装命令：eeglayoutlab data install head-ernie_hd '
        'head-ernie_xh',
        'A shared layout needs at least two installed design heads, and none is installed; nothing was computed. '
        'Install with: eeglayoutlab data install head-ernie_hd head-ernie_xh')
    # One requested head would not make two: the published ones are named too, each command with what it needs.
    assert _said(none, ['ixi002']) == (
        ('head-ixi002', 'head-ernie_hd', 'head-ernie_xh'),
        '共用布局至少需要两个已安装的设计头模，目前没有安装任何头模；未进行计算。安装命令：eeglayoutlab data install head-ernie_hd '
        'head-ernie_xh && eeglayoutlab data install head-ixi002 --from <URL|DIR>（head-ixi002 尚未发布，须用 --from '
        '指定数据镜像）',
        'A shared layout needs at least two installed design heads, and none is installed; nothing was computed. '
        'Install with: eeglayoutlab data install head-ernie_hd head-ernie_xh && eeglayoutlab data install head-ixi002 '
        '--from <URL|DIR> (head-ixi002 not published yet: name a data mirror with --from)')


def test_a_ready_personal_head_counts_as_a_design_head(tmp_path: Path) -> None:
    root = _root(tmp_path / 'root', ('ernie_xh',))
    workspace = tmp_path / 'workspace'
    (workspace / 'heads' / PERSONAL).mkdir(parents=True)
    (workspace / 'heads' / 'personal-ffffffffffff').mkdir()  # not ready: its directory is refused
    (workspace / 'heads' / 'notes').mkdir()

    def directory(name: str) -> str:
        if name != PERSONAL:
            raise ValueError('not ready')
        return str(workspace / 'heads' / name)

    personal = SimpleNamespace(workspace=str(workspace), directory=directory)
    assert missing_data.head_shortfall(root, ['ernie_xh', PERSONAL], personal=personal) is None
    assert missing_data.head_shortfall(root, ['ernie_xh', PERSONAL]).installed == ('ernie_xh',)


def test_only_the_refusals_about_heads_are_replaced(tmp_path: Path) -> None:
    one = _root(tmp_path / 'one', ('ernie_xh',))
    raw = {'design_head_ids': ['ernie_xh']}
    refusal = missing_data.shared_refusal(one, raw, ValueError(DESIGN_HEAD_IDS_VALUE))
    assert isinstance(refusal, ValueError) and str(refusal).startswith('共用布局至少需要两个已安装的设计头模，目前只安装了 1 个')
    refusal = missing_data.shared_refusal(one, {'design_head_ids': ['ernie_xh', 'ixi002']},
                                          IdentityError(NOT_PRECOMPUTED))
    assert 'head-ixi002' in str(refusal)
    # Two installed heads: choosing two is the person's; an installed head the identity refuses keeps its reason.
    two = _root(tmp_path / 'two', ('ernie_hd', 'ernie_xh'))
    assert missing_data.shared_refusal(two, raw, ValueError(DESIGN_HEAD_IDS_VALUE)) is None
    assert missing_data.shared_refusal(two, {'design_head_ids': ['ernie_xh', 'ernie_hd']},
                                       IdentityError(NOT_PRECOMPUTED)) is None
    # Another refusal, another request, and a root without base (its own refusal comes first) stay as they are.
    assert missing_data.shared_refusal(one, raw, ValueError('another reason')) is None
    assert missing_data.shared_refusal(one, {'head_id': 'ernie_xh'}, ValueError(DESIGN_HEAD_IDS_VALUE)) is None
    assert missing_data.shared_refusal(one, raw, OSError(DESIGN_HEAD_IDS_VALUE)) is None
    no_base = _root(tmp_path / 'no-base', ('ernie_xh',), base=False)
    assert not missing_data.base_installed(no_base) and missing_data.base_installed(one)
    assert missing_data.shared_refusal(no_base, raw, ValueError(DESIGN_HEAD_IDS_VALUE)) is None


def test_only_a_list_of_head_ids_reaches_the_shortfall(tmp_path: Path) -> None:
    """Finding 10 of the review of fix F: an item that is no head id keeps the refusal of its id, in the service as in
    the Python interface; the pattern is the one the head package and the request schema check."""
    from eeglayoutlab.forward.head_package import HEAD_ID
    from eeglayoutlab.schemas.radius_search import HEAD_ID_PATTERN

    assert f'^{missing_data._HEAD_ID.pattern}$' == HEAD_ID.pattern == HEAD_ID_PATTERN
    assert missing_data.valid_head_ids(['ixi002', 'ernie_xh', 'a-b', 'x' * 40])
    for ids in ([None], ['ixi002', None], [{}], ['IXI002'], ['x' * 41], ['a__b'], 'ixi002', None, ('ixi002',)):
        assert not missing_data.valid_head_ids(ids), ids
    one = _root(tmp_path / 'one', ('ernie_xh',))
    for ids in ([None], ['ernie_xh', None]):
        assert missing_data.shared_refusal(one, {'design_head_ids': ids}, ValueError(DESIGN_HEAD_IDS_VALUE)) is None


def test_the_base_refusal_reads_as_its_english(tmp_path: Path) -> None:
    assert english(missing_data.BASE_MISSING) == missing_data.BASE_MISSING_ENGLISH
    assert missing_data.damaged_packages(_root(tmp_path / 'root')) == {}
