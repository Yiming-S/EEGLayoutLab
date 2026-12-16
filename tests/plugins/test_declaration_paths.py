"""No path in a declaration's text (the adversarial round of plan 0006, T7; docs/plugins.md, "Safety": no route,
record or key holds a path; contracts/api-formats.md, ``/api/extensions``: no path in any byte).

- Every free text of a declaration (a label and a description in each language, an option's ``x-label``,
  ``x-description`` and ``x-unit``, a string option's values and their ``x-enum-labels``, an output's label and unit)
  is refused when it could name a file, by the rule of ``describe()`` (``running.path_like``): the declaration is
  refused with the code of that text (``text``, ``unit``, ``enum``) and its place. ``/`` alone and a unit such as
  ``V/(A·m)`` are text.
- The host's own acceptance of a declaration (the probe's answer, a kept answer read again, a selection, the Python
  interface) refuses the home directory of its process as well, as the worker refuses it in ``describe()``.
- A plugin with such a declaration is refused at the probe (``declaration``, with the code and the place) and never
  becomes ready: neither ``GET /api/extensions`` nor the catalog holds its text. An answer kept as ready by a host
  that did not check it is read again, and refused, at the next reading; the view of a finished task finds no kept
  catalog for it.

The plugins are installed in scratch environments only.
"""
from __future__ import annotations

import copy

import pytest

from eeglayoutlab.adapters.extensions import options, running
from eeglayoutlab.adapters.extensions.options import DeclarationError, check_declaration
from eeglayoutlab.jobs import design_result, extensions

from .probe_support import METRIC, ROOT, Scratch, enable_directly, python, simple

CANARY = 'QA_CANARY'


def _metric() -> dict:
    """A metric's declaration document with every kind of free text."""
    return {
        'api': '>=1.0.0,<2.0.0',
        'label': {'en': 'Paths', 'zh-CN': '路径'},
        'description': {'en': 'A metric with every kind of text.', 'zh-CN': '每种文本。'},
        'option_schema': {'type': 'object', 'additionalProperties': False, 'properties': {
            'rate': {'type': 'number', 'minimum': 0, 'maximum': 10, 'default': 1, 'x-unit': 'V/(A·m)',
                     'x-label': {'en': 'Rate', 'zh-CN': '速率'}, 'x-description': {'en': 'How fast -d / L decays.'}},
            'mode': {'type': 'string', 'enum': ['near', 'far'], 'default': 'near', 'x-label': {'en': 'Mode'},
                     'x-enum-labels': {'near': {'en': 'Near'}, 'far': {'en': 'Far', 'zh-CN': '远'}}}}},
        'capabilities': {},
        'outputs': {'value': {'label': {'en': 'Value'}, 'unit': 'mm/s', 'direction': 'max'}},
    }


def _with(document: dict, path: tuple, value) -> dict:
    changed = copy.deepcopy(document)
    held = changed
    for part in path[:-1]:
        held = held[part]
    held[path[-1]] = value
    return changed


PROPERTIES = ('option_schema', 'properties')
PATHS = [
    (('label', 'en'), f'QA plugin ~/{CANARY}_LABEL/x', 'text'),
    (('label', 'zh-CN'), f'测试 /{CANARY}/x', 'text'),
    (('description', 'en'), f'Fixture directory: /{CANARY}/example', 'text'),
    (('description', 'zh-CN'), f'数据\n./{CANARY}', 'text'),
    ((*PROPERTIES, 'rate', 'x-label', 'en'), f'C:\\{CANARY}', 'text'),
    ((*PROPERTIES, 'rate', 'x-description', 'en'), f'Read file:///{CANARY}', 'text'),
    ((*PROPERTIES, 'rate', 'x-unit'), f'mm/{CANARY}/s', 'unit'),
    ((*PROPERTIES, 'mode', 'x-enum-labels', 'far', 'zh-CN'), f'../{CANARY}', 'text'),
    (('outputs', 'value', 'label', 'en'), f'D:/{CANARY}', 'text'),
    (('outputs', 'value', 'unit'), f'a/{CANARY}/b', 'unit'),
]


@pytest.mark.parametrize('path, text, code', PATHS)
def test_a_path_in_any_text_of_a_declaration_is_refused_with_its_place(path, text, code):
    assert running.path_like(text)
    with pytest.raises(DeclarationError) as refused:
        check_declaration('metrics', 'qa.paths', _with(_metric(), path, text))
    assert (refused.value.code, refused.value.at) == (code, '.'.join(path))
    assert CANARY not in str(refused.value)


def test_a_path_among_a_string_options_values_is_refused():
    document = _with(_metric(), (*PROPERTIES, 'mode', 'enum'), ['near', f'~/{CANARY}'])
    document = _with(document, (*PROPERTIES, 'mode', 'x-enum-labels'), {'near': {'en': 'Near'},
                                                                        f'~/{CANARY}': {'en': 'Far'}})
    with pytest.raises(DeclarationError) as refused:
        check_declaration('metrics', 'qa.paths', document)
    assert (refused.value.code, refused.value.at) == ('enum', 'option_schema.properties.mode.enum.1')


def test_text_that_names_no_file_is_kept():
    """``/`` alone, a unit with one ``/``, a slash between words: text, as in ``describe()``."""
    document = _with(_metric(), ('label', 'en'), 'n / a, and/or')
    declaration = check_declaration('metrics', 'qa.paths', document)
    assert declaration.document['label']['en'] == 'n / a, and/or'
    assert declaration.document['option_schema']['properties']['rate']['x-unit'] == 'V/(A·m)'
    assert declaration.document['outputs']['value']['unit'] == 'mm/s'


@pytest.mark.parametrize('text', ['Adds ~1 µV of white noise per electrode.',
                                  'After Smith et al., https://doi.org/10.1088/1741-2552/ab1234.',
                                  'See HTTP://example.org/a/b for the method.'])
def test_scientific_wording_is_not_a_path(text):
    """A web address and ``~`` before a digit (an approximate value) are text (review of the fix round: such
    descriptions were refused); a path beside them is still one."""
    assert not running.path_like(text)
    declaration = check_declaration('metrics', 'qa.paths', _with(_metric(), ('description', 'en'), text))
    assert declaration.document['description']['en'] == text
    assert running.path_like(f'{text} ~/x') and running.path_like(f'{text} ~x') and running.path_like(f'{text} ~')


def test_the_rule_is_describes():
    """One rule for a declaration's text, ``describe()`` in the worker and a stored record's ``describe``."""
    texts = ['/', '-d / L', 'V/(A*m)', 'mm/s', 'a/b/c', '/x', '~', '~x', './a', '../a', 'file:x', 'FILE:x', 'C:/x',
             'c:\\x', 'a\\b', 'x C:/', 'see /etc', '1:/2', 'é:/x', 'line\n/abs', 'tab\t~/x', '//', 'a//', 'http://x', 'https://a/b/c', 'HTTPS://x', 'http:/x', 'httpx://a/b', '~1', '~1/a/b', '~٣', '~-1', 'x https:\\a']
    for text in texts:
        assert options._path_like(text) is running.path_like(text) is design_result.describe_path_like(text), text


def test_the_home_directory_is_refused_where_the_host_accepts_a_declaration(monkeypatch):
    """``home``: a text holding it is refused (``text``), as the worker refuses it in ``describe()``; the check of
    the declaration alone (the corpus, a stored record's reader) does not read the home directory."""
    document = _with(_metric(), ('label', 'en'), 'Data in a/qahome')  # one '/': no path by the rule alone
    check_declaration('metrics', 'qa.paths', document)
    with pytest.raises(DeclarationError) as refused:
        check_declaration('metrics', 'qa.paths', document, home='/qahome')
    assert (refused.value.code, refused.value.at) == ('text', 'label.en')
    check_declaration('metrics', 'qa.paths', document, home='/')  # a home of one character is no text's
    # The host's acceptance reads its own home directory: the probe's answer, a kept answer, a selection.
    monkeypatch.setenv('HOME', '/qahome')
    item = {'group': 'metrics', 'name': 'qa.paths'}
    answered = extensions._answered(item, {'status': 'ready', 'declaration': document})
    assert (answered['status'], answered['reason'], answered['detail'], answered['at']) == (
        'refused', 'declaration', 'text', 'label.en')
    with pytest.raises(extensions.SelectionError) as selected:
        extensions.checked_selection('metrics', 'qa.paths', document, {}, action='evaluate', head_id=None,
                                     electrodes=16, role='api')
    assert (selected.value.reason, selected.value.detail) == ('refused', 'declaration')
    monkeypatch.setenv('HOME', '/elsewhere')
    declaration, canonical = extensions.checked_selection('metrics', 'qa.paths', document, {}, action='evaluate',
                                                          head_id=None, electrodes=16, role='api')
    assert declaration.document['label']['en'] == 'Data in a/qahome' and canonical.text == '{"mode":"near","rate":1}'


# --- At the probe ---------------------------------------------------------------------------------------------------

LABELLED = METRIC.replace("label = {{'en': 'Scratch metric'}}", f"label = {{{{'en': 'QA plugin ~/{CANARY}_LABEL/x'}}}}") \
    .replace("description = {{'en': 'A scratch metric.'}}", f"description = {{{{'en': 'Directory: /{CANARY}/example'}}}}")


@pytest.fixture
def labelled(tmp_path) -> str:
    """An environment with ``qa-paths`` (``qa.paths``, whose label and description name paths) installed and
    enabled, and ``qa-plain`` (``qa.plain``, a plain metric) beside it; its interpreter."""
    assert CANARY in LABELLED
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    simple(scratch.site(env), 'qa-paths', 'metrics', 'qa.paths', body=LABELLED)
    simple(scratch.site(env), 'qa-plain', 'metrics', 'qa.plain')
    interpreter = python(env)
    enable_directly(interpreter, ['qa-paths', 'qa-plain'])
    return interpreter


def _entry(catalog: dict, name: str) -> dict:
    [item] = [item for item in catalog['entries'] if item['name'] == name]
    return item


def test_a_plugin_whose_declaration_names_a_path_is_refused_at_the_probe(labelled):
    catalog = extensions.environment_catalog(str(ROOT), labelled)
    item = _entry(catalog, 'qa.paths')
    assert (item['status'], item['reason'], item['detail'], item['at']) == ('refused', 'declaration', 'text',
                                                                            'label.en')
    assert 'declaration' not in item and _entry(catalog, 'qa.plain')['status'] == 'ready'
    # Neither the route nor the catalog file holds its text.
    listed = extensions.public([catalog])
    assert CANARY not in str(listed)
    [plugin] = [plugin for plugin in listed[0]['plugins'] if plugin['name'] == 'qa.paths']
    assert (plugin['status'], plugin['reason'], plugin['detail'], plugin['at']) == ('refused', 'declaration', 'text',
                                                                                    'label.en')
    with open(extensions.catalog_path(), encoding='utf-8') as stream:
        assert CANARY not in stream.read()
    # A selection refuses it as discovery did.
    with pytest.raises(extensions.SelectionError) as refused:
        extensions.select(str(ROOT), labelled, [('metrics', 'qa.paths', {})], action='evaluate', head_id=None,
                          electrodes=16)
    assert (refused.value.reason, refused.value.detail) == ('refused', 'declaration')


def test_an_answer_kept_as_ready_by_a_host_that_did_not_check_it_is_read_again(labelled, monkeypatch):
    """A catalog kept by a host without the rule (its ``options`` module the same file, so that its probe's code is
    the same): the kept answer's declaration is checked again when it is read, so the entry is loaded again and
    refused; the view of a finished task (no probe) finds no kept catalog it can use."""
    with monkeypatch.context() as patched:
        patched.setattr(options, '_path_like', lambda text: False)
        first = extensions.environment_catalog(str(ROOT), labelled)
    assert _entry(first, 'qa.paths')['status'] == 'ready'
    with open(extensions.catalog_path(), encoding='utf-8') as stream:
        assert CANARY in stream.read()  # the old host's catalog
    assert extensions.kept_catalog(str(ROOT), labelled) is None
    loads = []
    run = extensions._run
    monkeypatch.setattr(extensions, '_run', lambda root, executable, arguments, seconds: (
        loads.append(arguments[:4]), run(root, executable, arguments, seconds))[1])
    again = extensions.environment_catalog(str(ROOT), labelled)
    item = _entry(again, 'qa.paths')
    assert (item['status'], item['reason'], item['detail'], item['at']) == ('refused', 'declaration', 'text',
                                                                            'label.en')
    assert ['load', 'qa-paths', 'metrics', 'qa.paths'] in loads
    assert ['load', 'qa-plain', 'metrics', 'qa.plain'] not in loads  # its kept answer holds
    with open(extensions.catalog_path(), encoding='utf-8') as stream:
        assert CANARY not in stream.read()
