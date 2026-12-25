"""Where the header of a metadata file ends (``adapters.extensions.installed._header`` and ``_head``): at its first
empty line and at no line of white space, which continues a folded field, as ``email`` and ``importlib.metadata`` read
it. Distributions built with meson-python (matplotlib, pandas, scipy) fold their whole licence into ``License`` with
such lines, before ``Requires-Dist``.
"""
from __future__ import annotations

import importlib.metadata
from pathlib import Path

import pytest

from eeglayoutlab.adapters.extensions import installed

from .test_resolver import _distribution
from .test_resolver_changes import PLUGIN, _plugin, _resolve, _write

FOLDED = ('Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\nLicense: Copyright (c) the authors\n'
          '         \n         Permission is hereby granted.\n\t\n         No warranty.\n \n'
          'Requires-Dist: dep-child-fold\nRequires-Dist: dep-other-fold>=2; python_version >= "3"\n'
          'Description-Content-Type: text/markdown\n')
REQUIRES = ['dep-child-fold', 'dep-other-fold>=2; python_version >= "3"']


def _metadata(site: Path, name: str, data: bytes) -> installed.Installed:
    info = _distribution(site, name)
    (info / 'METADATA').write_bytes(data)
    return installed.Environment([str(site)]).first[name]


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_a_line_of_white_space_continues_a_folded_field(tmp_path, newline):
    """The requirements written after a licence with lines of spaces or of a tab are read, the licence is one value,
    and what follows the first empty line is no field."""
    text = FOLDED.format(name='dep-fold') + '\nRequires-Dist: dep-of-the-description\n'
    one = _metadata(tmp_path, 'dep-fold', text.replace('\n', newline).encode())
    theirs = importlib.metadata.Distribution.at(one.metadata)
    assert one.requires() == REQUIRES == theirs.requires
    fields = installed._header(str(Path(one.metadata) / 'METADATA'))
    assert set(fields) == {key.lower() for key in theirs.metadata.keys()} - {'description'}  # theirs: the body
    assert fields['license'] == ['Copyright (c) the authors\n\nPermission is hereby granted.\n\nNo warranty.']
    assert fields['description-content-type'] == ['text/markdown']


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_the_header_of_a_large_file_ends_at_its_first_empty_line(tmp_path, newline):
    """A file over ``HEADER_LIMIT``: the same header, with its description after it; a header with no empty line
    within the limit is refused as before."""
    text = FOLDED.format(name='dep-large') + '\nRequires-Dist: dep-of-the-description\n'
    data = text.replace('\n', newline).encode() + b'x' * installed.HEADER_LIMIT
    one = _metadata(tmp_path / 'site', 'dep-large', data)
    assert one.requires() == REQUIRES == importlib.metadata.Distribution.at(one.metadata).requires
    long = _metadata(tmp_path / 'long', 'dep-long', b'Name: dep-long\nVersion: 1.0\nLicense: x\n'
                     + b' \n' * installed.HEADER_LIMIT)
    assert long.broken and 'is longer than' in long.broken


def test_a_header_without_such_lines_is_read_as_before(tmp_path):
    """What must stay: an empty line ends the header (``\\n\\n`` and ``\\r\\n\\r\\n``), a field folded onto lines of
    text is one value, and a file with no empty line is all header."""
    plain = b'Metadata-Version: 2.1\nName: dep-plain\nVersion: 1.0\nSummary: one\n  two\nRequires-Dist: a\n'
    for number, (data, requires) in enumerate([
            (plain, ['a']), (plain + b'\nRequires-Dist: b\n', ['a']),
            (plain.replace(b'\n', b'\r\n') + b'\r\nRequires-Dist: b\r\n', ['a']),
            (b'Name: dep-plain\nVersion: 1.0\n\nRequires-Dist: a\n', [])]):
        one = _metadata(tmp_path / str(number), 'dep-plain', data)
        assert (one.name, one.version, one.requires()) == ('dep-plain', '1.0', requires)
        assert requires == (importlib.metadata.Distribution.at(one.metadata).requires or [])
    assert installed._header(str(Path(one.metadata) / 'METADATA')) == {'name': ['dep-plain'], 'version': ['1.0']}
    summary = installed._header(str(tmp_path / '0' / 'dep_plain-1.0.dist-info' / 'METADATA'))['summary']
    assert summary == ['one\ntwo']


def test_what_a_dependency_with_a_folded_licence_requires_enters_the_entry(tmp_path):
    """The resolver follows such a dependency: a requirement of it that is not installed is refused, and installed it
    is in the entry's distributions, where its version is the entry's."""
    site = tmp_path / 'site'
    _plugin(site, 'p-fold', {'p_fold/__init__.py': 'import dep_fold\n' + PLUGIN}, requires=('dep-fold',))
    _write(site, {'dep_fold.py': 'import dep_child_fold\n', 'dep_child_fold.py': ''})
    info = _distribution(site, 'dep-fold', files=('dep_fold.py',))
    (info / 'METADATA').write_text(FOLDED.format(name='dep-fold'), encoding='utf-8')
    _distribution(site, 'dep-other-fold', '2.0')
    refused = _resolve([site], 'p-fold')
    assert [(found['code'], found['message'].split(',')[0]) for found in refused['refusals']] == [
        ('requirement', 'dep-fold requires dep-child-fold')]
    _distribution(site, 'dep-child-fold', files=('dep_child_fold.py',))
    formed = _resolve([site], 'p-fold')
    assert formed['refusals'] == []
    assert {'dep-fold', 'dep-child-fold', 'dep-other-fold'} <= set(formed['distributions'])


def test_a_line_of_white_space_after_a_one_line_field_leaves_its_value_alone(tmp_path):
    info = _distribution(tmp_path, 'dep-plain')
    (info / 'METADATA').write_bytes(b'Metadata-Version: 2.1\nName: dep-plain\n \nVersion: 1.0\n\t\nRequires-Dist: dep-x\n  \n')
    fields = installed._header(str(info / 'METADATA'))
    assert (fields['name'], fields['version'], fields['requires-dist']) == (['dep-plain'], ['1.0'], ['dep-x'])
