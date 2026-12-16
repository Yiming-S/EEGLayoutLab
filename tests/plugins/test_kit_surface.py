"""The conformance kit's own surface (plan 0007, S9 and S5; ``eeglayoutlab.plugins.testing``).

- ``Finding``: what ``audit`` gives, a public value of ``code`` and ``message``, not the resolver's private class.
- ``FINDING_CODES`` and ``CHECKS``: every code an audit can give and every check the kit's answer
  (``eeglayoutlab-plugin-kit/1``) can name, which the lock (``contracts/public-surface.json``) holds. Each is checked
  from the kit's code and from what it gives: an audit and the kit's process, in a scratch environment's interpreter
  (``probe_support.Scratch``), since a hook cannot be removed from this one (``test_audit_hook``).
- ``check_declaration`` takes ``name`` by keyword only, as the other checks of a plugin class do.
- ``python -m eeglayoutlab.plugins.testing`` takes its options only as written, never abbreviated.
"""
from __future__ import annotations

import ast
import dataclasses
import inspect
import json
import os
from pathlib import Path

import pytest

from eeglayoutlab.adapters.extensions import resolver
from eeglayoutlab.plugins import testing

from .probe_support import Scratch, distribution
from .test_kit import KIT, Metric


# --- Finding ---------------------------------------------------------------------------------------------------------

def test_finding_is_a_public_value_of_a_code_and_a_message():
    assert {'Finding', 'FINDING_CODES', 'CHECKS'} <= set(testing.__all__)
    assert testing.Finding.__module__ == 'eeglayoutlab.plugins.testing'
    assert [field.name for field in dataclasses.fields(testing.Finding)] == ['code', 'message']
    assert not issubclass(testing.Finding, resolver.Refusal)
    finding = testing.Finding('environment', "os.putenv b'X' b'1'")
    assert (finding.code, finding.message) == ('environment', "os.putenv b'X' b'1'")
    assert finding == testing.Finding(code='environment', message="os.putenv b'X' b'1'")
    with pytest.raises(dataclasses.FrozenInstanceError):
        finding.code = 'open'  # type: ignore[misc]


def test_the_finding_codes_are_the_codes_an_audit_can_give():
    """The resolver's kinds of what an audit reports, in its order, and what the hook records: each event it watches
    and the modules loaded (``import``)."""
    assert isinstance(testing.FINDING_CODES, tuple) and testing.FINDING_CODES == resolver.AUDIT_KINDS
    assert set(testing._EVENTS.values()) | {'import'} == set(testing.FINDING_CODES)


# --- The checks of the kit's answer ----------------------------------------------------------------------------------

def _written_checks() -> set:
    """Every check name the kit's code writes into its answer: the first argument of each ``_result`` given as text,
    the rules an entry's checks are taken from (``rules``, and what ``findings.add`` records) and the rules
    ``_passing`` says hold."""
    tree = ast.parse(Path(testing.__file__).read_text(encoding='utf-8'))
    found: set = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == '_result':
            first = node.args[0]
            if isinstance(first, ast.Constant):
                found.add(first.value)
            else:  # the rules of ``rules``, below
                assert isinstance(first, ast.Name) and first.id == 'rule', ast.dump(first)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'add' \
                and isinstance(node.func.value, ast.Name) and node.func.value.id == 'findings':
            first = node.args[0]
            if isinstance(first, ast.Constant):
                found.add(first.value)
        elif isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(target, ast.Name) and target.id == 'rules' for target in targets):
                assert isinstance(node.value, ast.List), ast.dump(node.value)
                found.update(item.value for item in node.value.elts)
        elif isinstance(node, ast.FunctionDef) and node.name == '_passing':
            [returned] = [item for item in ast.walk(node) if isinstance(item, ast.Return)]
            assert isinstance(returned.value, ast.Dict)
            found.update(key.value for key in returned.value.keys)
    return found


def test_the_checks_are_every_check_the_kits_code_names():
    assert isinstance(testing.CHECKS, tuple) and len(set(testing.CHECKS)) == len(testing.CHECKS)
    assert _written_checks() == set(testing.CHECKS)


# --- What the kit gives, in a scratch environment --------------------------------------------------------------------

# Run with ``--seconds 30.5``: the kit keeps 30 s for its answer, so no fresh process starts and ``processes`` and
# ``hash_seed`` fail at once, which names them as quickly as a pass would.
ANSWERS = '''
import json, os, subprocess, sys
results = []
for arguments in json.loads(sys.argv[1]):
    read, write = os.pipe()
    done = subprocess.run([sys.executable, '-m', 'eeglayoutlab.plugins.testing', '--answer-fd', str(write),
                           '--seconds', '30.5', *arguments], pass_fds=(write,), capture_output=True, text=True,
                          timeout=600)
    os.close(write)
    with os.fdopen(read, 'rb') as stream:
        results.append([arguments, done.returncode, json.loads(stream.read().decode('utf-8'))])
print(json.dumps(results))
'''
RUNS = [['kit-good', 'noise_models', 'kit.noise'], ['kit-good', 'metrics', 'kit.metric'],
        ['kit-good', 'coordinate_formats', 'kit.table'], ['kit-exec'], ['kit-broken'], ['kit-undeclared']]

# An audit of a block that does one thing of each code: imports a module of no distribution (and so opens its file),
# opens a file, starts a process, makes a socket, loads a native library and changes the environment.
AUDITED = '''
import ctypes, dataclasses, json, os, socket, subprocess, sys, tempfile
from eeglayoutlab.plugins import testing
directory = tempfile.mkdtemp()
with open(os.path.join(directory, 'kit_surface_stray.py'), 'w') as stream:
    stream.write('VALUE = 1\\n')
with open(os.path.join(directory, 'notes.txt'), 'w') as stream:
    stream.write('notes\\n')
sys.path.insert(0, directory)
message = None
try:
    with testing.audit('kit-good', 'metrics', 'kit.metric') as found:
        import kit_surface_stray
        with open(os.path.join(directory, 'notes.txt'), encoding='utf-8') as stream:
            stream.read()
        subprocess.run(['true'], check=True)
        socket.socket().close()
        ctypes.CDLL(None)
        os.environ['KIT_SURFACE'] = '1'
except AssertionError as error:
    message = str(error)
print(json.dumps({'found': [[type(finding).__module__, type(finding).__qualname__,
                             [field.name for field in dataclasses.fields(finding)], finding.code, finding.message]
                            for finding in found], 'message': message}))
'''


@pytest.fixture(scope='module')
def kit_given(tmp_path_factory) -> dict:
    scratch = Scratch(tmp_path_factory.mktemp('kit-surface'))
    env = scratch.environment('env')
    for name in ('kit-good', 'kit-exec', 'kit-broken', 'kit-undeclared'):
        source, points = KIT[name]
        distribution(scratch.site(env), name, '1.0', files={f'{name.replace("-", "_")}.py': source}, points=points)
    answers = json.loads(scratch.run(env, ANSWERS, json.dumps(RUNS)).strip().splitlines()[-1])
    audited = json.loads(scratch.run(env, AUDITED).strip().splitlines()[-1])
    return {'answers': answers, 'audited': audited}


def test_the_kits_answer_names_only_its_checks_and_a_formats_entry_all_of_them(kit_given):
    named: list = []
    for arguments, status, answer in kit_given['answers']:
        assert answer['schema'] == 'eeglayoutlab-plugin-kit/1' and status in (0, 1), (arguments, status, answer)
        [entry] = answer['entries']
        checks = [check['check'] for check in entry['checks']]
        assert set(checks) <= set(testing.CHECKS), (arguments, checks)
        assert checks == [check for check in testing.CHECKS if check in checks], (arguments, checks)  # in order
        named.extend(checks)
    assert set(named) == set(testing.CHECKS)
    formats = [answer for arguments, _, answer in kit_given['answers'] if arguments[1:2] == ['coordinate_formats']]
    assert [check['check'] for check in formats[0]['entries'][0]['checks']] == list(testing.CHECKS)


def test_an_audit_gives_public_findings_of_every_code(kit_given):
    audited = kit_given['audited']
    found = audited['found']
    assert {(module, name) for module, name, *_ in found} == {('eeglayoutlab.plugins.testing', 'Finding')}, found
    assert all(fields == ['code', 'message'] for _, _, fields, _, _ in found), found
    assert sorted({code for *_, code, _ in found}) == sorted(testing.FINDING_CODES), found
    assert any(code == 'import' and message.startswith('kit_surface_stray, a module of no distribution')
               for *_, code, message in found), found
    assert all(f'  {code}: {message}' in audited['message'] for *_, code, message in found), audited['message']


# --- check_declaration's name ----------------------------------------------------------------------------------------

def test_every_check_of_a_plugin_class_takes_name_by_keyword_only():
    for check in (testing.check_declaration, testing.check_noise_model, testing.check_metric, testing.check_format):
        assert inspect.signature(check).parameters['name'].kind is inspect.Parameter.KEYWORD_ONLY, check.__name__
    with pytest.raises(TypeError):
        testing.check_declaration(Metric, 'metrics', 'kit.plugin')  # type: ignore[misc]
    testing.check_declaration(Metric, 'metrics', name='kit.plugin')


# --- check_distribution's selector -----------------------------------------------------------------------------------

@pytest.mark.parametrize('arguments,keywords', [
    (('kit-good', 'metrics'), {}),
    (('kit-good',), {'group': 'metrics'}),
    (('kit-good',), {'name': 'kit.metric'}),
    (('kit-good', None, 'kit.metric'), {}),
])
def test_check_distribution_refuses_half_a_selector_before_anything_runs(arguments, keywords, monkeypatch):
    """A group without a name, or a name without a group, is a ``TypeError``, as the kit's command line refuses half
    of ``GROUP NAME`` (review T10): never a crash in starting the kit's process, nor every entry checked."""
    started: list = []
    monkeypatch.setattr(testing, '_process', lambda *given, **named: started.append(given))
    with pytest.raises(TypeError, match='^give group and name together, or neither$'):
        testing.check_distribution(*arguments, **keywords)
    assert started == []


# --- The kit's command line ------------------------------------------------------------------------------------------

@pytest.mark.parametrize('option', ['--sec', '--second', '--ans', '--answer', '--answer-f'])
def test_the_kits_command_line_refuses_a_prefix_of_an_option(option, capsys):
    """Each prefix, with its value after ``=`` or as the next argument (where ``5`` is then taken as the
    distribution and ``kit-good`` refused as a group): misuse, exit 2."""
    for argv in ([f'{option}=5', 'kit-good'], [option, '5', 'kit-good']):
        with pytest.raises(SystemExit) as stopped:
            testing._parser().parse_args(argv)
        assert stopped.value.code == 2, argv
    assert f'unrecognized arguments: {option}=5' in capsys.readouterr().err


def test_the_kits_command_line_refuses_an_answer_descriptor_that_is_not_open_before_it_runs(monkeypatch, capsys):
    """A negative descriptor, or one not open in the process: misuse, exit 2, before any entry is checked, rather than
    a traceback after the whole run (review T57)."""
    closed = os.open(os.devnull, os.O_WRONLY)
    os.close(closed)
    ran: list = []
    monkeypatch.setattr(testing, '_report', lambda *given, **named: ran.append(given) or [])
    for descriptor in ('-1', str(closed), '99999999999999999999'):
        with pytest.raises(SystemExit) as stopped:
            testing._main(['--answer-fd', descriptor, 'kit-good'])
        assert stopped.value.code == 2, descriptor
        captured = capsys.readouterr()
        assert '--answer-fd is an open file descriptor' in captured.err and captured.out == '', captured
    assert ran == []


def test_the_kits_command_line_takes_its_options_as_written():
    parsed = testing._parser().parse_args(['--seconds', '5', '--answer-fd=7', 'kit-good', 'metrics', 'kit.metric'])
    assert (parsed.seconds, parsed.answer_fd, parsed.distribution, parsed.group, parsed.name) == \
        (5.0, 7, 'kit-good', 'metrics', 'kit.metric')
