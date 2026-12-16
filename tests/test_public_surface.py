"""The public surface (plan 0007, slice 1; decisions Q1 to Q6).

``contracts/public-surface.json`` and the formats tables of ``docs/stability.md`` and ``docs/stability.zh-CN.md`` must
equal what the code gives (``scripts/public_surface.py --check``). A failure here means the public surface changed:
if the change is meant, write the file again (``scripts/public_surface.py --write``) in the same commit as the code,
and record the change in ``CHANGELOG.md`` (plan 0007, rule 4).

Each command's exit codes are in the file too (``EXIT_CODES`` of the script), and no table of the command line holds
them, so this module runs each (command, code) here, in this process, or names the test that does (``EXIT_CASES``).
"""
from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
from typing import Union

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location('public_surface_under_test', ROOT / 'scripts' / 'public_surface.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SURFACE = _script()


def _check() -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        status = SURFACE.main(['--check'])
    return status, err.getvalue()


def test_the_lock_file_and_the_formats_tables_are_what_the_code_gives():
    status, err = _check()
    assert status == 0, err


def _renamed_keyword(monkeypatch):
    from eeglayoutlab import api

    def evaluate_design(design=None, *, xyz=None):  # ``xyz_mm`` renamed, the rest dropped
        return None
    monkeypatch.setattr(api, 'evaluate_design', evaluate_design)


def _added_option(monkeypatch):
    from eeglayoutlab.cli import science
    monkeypatch.setitem(science._ALLOWED_OPTIONS, 'design', science._ALLOWED_OPTIONS['design'] | {'colour'})


def _changed_exit_code(monkeypatch):
    monkeypatch.setitem(SURFACE.EXIT_CODES, 'pareto', {**SURFACE.EXIT_CODES['pareto'], '3': 'a new outcome'})


def _dropped_reason_code(monkeypatch):
    from eeglayoutlab.jobs import extensions
    monkeypatch.setattr(extensions, 'SELECTION_REASONS', extensions.SELECTION_REASONS[:-1])


def _narrower_declaration(monkeypatch):
    import types

    from eeglayoutlab.adapters.extensions import options
    monkeypatch.setattr(options, 'MEMBERS', types.MappingProxyType(
        {**options.MEMBERS, 'noise_models': options.MEMBERS['noise_models'][:-1]}))


def _failure_moved_to_2(monkeypatch):
    from eeglayoutlab.cli import plugins
    monkeypatch.setattr(plugins, '_FAILURES', plugins._FAILURES[:-1])


def _changed_class_constant(monkeypatch):
    from eeglayoutlab import plugins
    monkeypatch.setattr(plugins.HeadPoints, 'UNITS', ('mm', 'm'))


def _dropped_refusal_attribute(monkeypatch):
    monkeypatch.setitem(SURFACE.REFUSAL_ATTRIBUTES, 'PluginRunError', ('reason', 'key'))


def _dropped_kit_check(monkeypatch):
    from eeglayoutlab.plugins import testing
    monkeypatch.setattr(testing, 'CHECKS', testing.CHECKS[:-1])


def _new_format_version(monkeypatch):
    texts = list(SURFACE._source_texts())
    monkeypatch.setattr(SURFACE, '_source_texts', lambda: [*texts, "SCHEMA = 'eeg-data-prior/2'\n"])


@pytest.mark.parametrize('mutation', [_renamed_keyword, _added_option, _changed_exit_code, _dropped_reason_code,
                                      _narrower_declaration, _failure_moved_to_2, _changed_class_constant,
                                      _dropped_refusal_attribute, _dropped_kit_check, _new_format_version])
def test_a_change_of_the_surface_fails_the_check(monkeypatch, mutation):
    mutation(monkeypatch)
    status, err = _check()
    assert status == 1
    assert 'public_surface: the public surface changed: contracts/public-surface.json' in err
    assert 'plan 0007, rule 4' in err


def test_an_order_or_a_name_that_is_only_help_is_no_change(monkeypatch):
    """Objects are compared with sorted keys (options, ``__all__``), and arguments by position, not by their help name
    (review of slice 1)."""
    from eeglayoutlab.cli import main as cli

    built = cli._parser

    def renamed():
        parser = built()
        for action in parser._actions:
            for child in getattr(action, 'choices', None) or {}:
                for inner in action.choices[child]._actions:
                    if not inner.option_strings and isinstance(inner.metavar, str):
                        inner.metavar = inner.metavar.lower()
        return parser
    monkeypatch.setattr(cli, '_parser', renamed)
    from eeglayoutlab import api
    monkeypatch.setattr(api, '__all__', list(reversed(api.__all__)))
    status, err = _check()
    assert status == 0, err


def test_every_reason_the_plugins_command_says_is_listed():
    """The ``reason`` of every refusal of ``eeglayoutlab plugins``, in ``cli.plugins.REASONS`` (review of slice 1)."""
    import re

    from eeglayoutlab.cli import plugins
    from eeglayoutlab.jobs import extensions

    said = set(re.findall(r"ExtensionsError\('([a-z_]+)'", (ROOT / 'src/eeglayoutlab/jobs/extensions.py').read_text(
        encoding='utf-8')))
    said |= set(re.findall(r"_fail\('([a-z_]+)'", (ROOT / 'src/eeglayoutlab/cli/plugins.py').read_text(
        encoding='utf-8')))
    assert said and said <= set(plugins.REASONS), said - set(plugins.REASONS)
    assert set(extensions.ENVIRONMENT_ERRORS) <= set(plugins._FAILURES) <= set(plugins.REASONS)


def test_the_lock_leaves_out_annotations_and_what_python_adds_to_every_class():
    text = SURFACE.LOCK.read_text(encoding='utf-8')
    for name in ('__static_attributes__', '__firstlineno__', '__annotations__', '__dict__', '__weakref__'):
        assert name not in text
    assert 'Optional[' not in text and 'ArrayLike' not in text


def test_every_refusal_class_of_the_api_is_locked_by_the_attributes_it_has():
    """The refusal classes of ``eeglayoutlab.api`` (plan 0007, S3) are locked by hand, by the attributes a caller
    reads: the table names every exception class of ``__all__``, and an instance of each has every attribute named."""
    import eeglayoutlab.api as api

    classes = {name for name in api.__all__
               if isinstance(getattr(api, name), type) and issubclass(getattr(api, name), BaseException)}
    assert classes == set(SURFACE.REFUSAL_ATTRIBUTES)
    instances = {
        'MissingDataPackage': api.MissingDataPackage('base', 'm'), 'NeedsFEM': api.NeedsFEM('scalp-node-table', 'm'),
        'PluginSelectionError': api.PluginSelectionError('disabled', 'metrics:a.b', 'api'),
        'PluginRunError': api.PluginRunError('plugin_failed', 'metrics:a.b'),
        'FormatPluginError': api.FormatPluginError('not_a_reader', 'coordinate_formats:a.b'),
        'FormatRunError': api.FormatRunError('plugin_failed', 'coordinate_formats:a.b'),
        'MappedLayoutRefusal': api.MappedLayoutRefusal('m', 'head', __import__('numpy').zeros((1, 3))),
        'HeadSearchRefusal': api.HeadSearchRefusal({'code': 'x'}),
        'CapacityRefusal': api.CapacityRefusal('total_capacity', 'm'),
    }
    for name, attributes in SURFACE.REFUSAL_ATTRIBUTES.items():
        assert all(hasattr(instances[name], attribute) for attribute in attributes), name
    # __version__, outside __all__, is locked by hand as a string.
    assert isinstance(api.__version__, str) and SURFACE.HAND['eeglayoutlab.api']['__version__']['type'] == 'str'
    assert 'object' not in str(SURFACE.surface()['python']['eeglayoutlab.api']['CapacityRefusal'])


def test_every_public_environment_variable_and_format_is_named_in_the_source():
    texts = '\n'.join(SURFACE._source_texts())
    for name, _english, _chinese in SURFACE.ENVIRONMENT:
        assert f"'{name}'" in texts or f'"{name}"' in texts, name
    lock = SURFACE.surface()
    assert set(lock['formats']) == {family for _en, _zh, families in SURFACE.FORMATS for family in families}
    assert set(lock['format_values']) == {family for family, *_ in SURFACE.FORMAT_VALUES}


def test_a_format_value_is_locked_apart_from_the_schemas():
    """``extension/1`` names no ``schema``: it is the ``format`` of an ``electrode-coordinate-source/4``, the source of
    a design a reader plugin read (the 1.0 whole-surface test, T60). The lock and both formats tables say so."""
    from eeglayoutlab.core.coordinate_source import EXTENSION_FORMAT

    found = SURFACE.surface()
    assert 'extension' not in found['formats']
    assert found['format_values'] == {'extension': {'member': 'format', 'of': 'electrode-coordinate-source/4',
                                                    'versions': [EXTENSION_FORMAT]}}
    assert 'electrode-coordinate-source/4' in found['formats']['electrode-coordinate-source']
    for page in SURFACE.PAGES:
        [row] = [line for line in SURFACE.page_text(page, found['formats'], found['format_values']).splitlines()
                 if f'`{EXTENSION_FORMAT}`' in line]
        assert '`format`' in row and '`schema`' in row and '`electrode-coordinate-source/4`' in row, row


# --- Formats kept from earlier versions -------------------------------------------------------------------------------

HISTORY = ROOT / 'contracts/fixtures/history'


def test_the_data_index_of_1_0_is_read_by_data_install(tmp_path, capsys):
    """``eeglayoutlab-data-index/1`` as the 1.0.0 tree holds it before its packages are published
    (``data/packages.json``, with no URLs and the version that built it), given to ``data install --index``: its packages are found and their requirements resolved, in order; the mirror, empty, has no manifest to install
    (exit 1, once the work began). A package that is not in it is refused before anything begins (exit 2).

    The other inputs of the lock that no test read before are outputs only: ``eeg-personalized-montage/1`` and
    ``eeg-hardware-sizing-reference/1`` are written by the web app and their Python twins, and read by nothing."""
    from eeglayoutlab.data import cli as data_cli

    index, mirror = HISTORY / 'eeglayoutlab-data-index-1.json', tmp_path / 'mirror'
    mirror.mkdir()
    assert json.loads(index.read_text(encoding='utf-8'))['schema'] == 'eeglayoutlab-data-index/1'
    common = ['--index', str(index), '--from', str(mirror), '--any-code-version']
    data = ['data', '--data-dir', str(tmp_path / 'data')]
    capsys.readouterr()
    assert data_cli.main([*data, 'install', 'scalp-node-table-skull_x2', *common]) == 1
    out, err = capsys.readouterr()
    assert out.startswith('Packages (3): base-1.0.0, scalp-node-table-1.0.0, scalp-node-table-skull_x2-1.0.0 ('), out
    assert 'base-1.0.0.json' in err and 'package index' not in err, err
    assert data_cli.main([*data, 'install', 'no-such-package', *common]) == 2
    assert 'unknown data package: no-such-package' in capsys.readouterr().err


# --- Exit codes --------------------------------------------------------------------------------------------------------

Case = Union[str, list, tuple]
_DESIGN = 'tests/cli/test_design_export.py::'
_EVALUATE = 'tests/cli/test_evaluate_search_study.py::'
_PLUGINS = 'tests/cli/test_plugins_command.py::'
_DATA = 'tests/test_data_packages.py::'
_QUICK = 'tests/cli/test_quickstart_and_setup.py::'
_WORKSPACE = 'tests/service/test_workspace.py::'
_LEGACY = 'tests/service/test_legacy_import.py::'
_CHANNELS = 'tests/cli/test_pareto_eeg_channels.py::'


def _node_queue(tmp: Path) -> None:
    """An empty queue directory of the Node host: nothing to import, nothing refused."""
    (tmp / 'q').mkdir()
    (tmp / 'q' / 'queue.json').write_text('{"version": 1, "sequence": 0, "maintenance": false, "tasks": []}',
                                          encoding='utf-8')


def _no_summary(tmp: Path) -> None:
    """A JSON file that is no covariance summary: ``prior`` refuses it before the fit."""
    (tmp / 'bad.json').write_text('{}', encoding='utf-8')


def _unreadable_store(tmp: Path) -> None:
    (tmp / 'd' / 'packages').mkdir(parents=True)
    (tmp / 'd' / 'packages').chmod(0)


def _enabled_where_nothing_runs(tmp: Path) -> None:
    """``x`` enabled for an interpreter that does not exist: disabling it is done, and the listing after it cannot
    probe that interpreter."""
    from eeglayoutlab.jobs import extensions

    executable = extensions.executable_path(str(tmp / 'none' / 'bin' / 'python'))
    path = Path(extensions.enabled_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'schema': extensions.ENABLED_SCHEMA, 'environments': [
        {'prefix': str(tmp / 'none'), 'executable': executable,
         'distributions': {'x': {'version': '1.0', 'location': str(tmp / 'none'), 'source': None}}}]}),
        encoding='utf-8')


# Each command's exit codes (``EXIT_CODES`` of the script): a test that asserts it, by its node id, or an ``argv`` of
# ``eeglayoutlab`` (of the kit for ``KIT``) run here, with what to prepare first. ``{tmp}`` is the test's directory.
EXIT_CASES: dict[str, dict[str, Case]] = {
    'version': {'0': ['--version'], '2': ['--version', 'x']},
    'help': {'0': ['help'], '2': ['help', 'evaluate']},
    'serve': {'0': _WORKSPACE + 'test_a_second_serve_opens_or_prints_the_running_instance',
              '1': _WORKSPACE + 'test_serve_refuses_a_runtime_file_that_stays_open',
              '2': ['serve', '{tmp}', '--port', '70000']},
    'workspace import-legacy': {
        '0': (_node_queue, ['workspace', 'import-legacy', '{tmp}/w', '--queue-directory', '{tmp}/q']),
        '1': _LEGACY + 'test_a_record_the_node_host_changes_after_an_import_is_refused_by_the_next_run',
        '2': _LEGACY + 'test_the_command_needs_a_workspace_without_a_terminal'},
    'quickstart': {'0': _QUICK + 'test_quickstart_installs_composes_and_reuses_store_across_environments',
                   '1': ['quickstart', '{tmp}/w', '--root', '{tmp}', '--data-dir', '{tmp}/d', '--from', '{tmp}',
                         '--no-browser'],
                   '2': ['quickstart', '--root', '{tmp}/missing', '--no-browser']},
    'doctor': {'0': _QUICK + 'test_doctor_workspace_and_storage_readonly_inspection_redacts_token',
               '1': _QUICK + 'test_install_hints_require_a_mirror_for_unpublished_dependencies',
               '2': ['doctor', '--root', '{tmp}/missing', '--json']},
    'data list': {'0': ['data', 'list'], '1': (_unreadable_store, ['data', '--data-dir', '{tmp}/d', 'list']),
                  '2': ['data', 'list', '--all']},
    'data verify': {'0': _DATA + 'test_install_verify_and_remove', '1': ['data', 'verify', 'base'],
                    '2': ['data', 'verify', '--all']},
    'data install': {'0': _DATA + 'test_install_by_name_resolves_dependencies_verifies_index_and_base_and_supports_'
                               'legacy_form',
                     '1': _DATA + 'test_install_by_name_resolves_dependencies_verifies_index_and_base_and_supports_'
                               'legacy_form',
                     '2': ['data', 'install', 'base', '{tmp}/x.json']},
    'data compose': {'0': _DATA + 'test_compose_links_installed_files_into_a_root',
                     '1': _DATA + 'test_compose_writes_nothing_while_a_path_conflicts',
                     '2': ['data', 'compose', '--root', '{tmp}/missing']},
    'data remove': {'0': _DATA + 'test_compose_links_installed_files_into_a_root',
                    '1': _DATA + 'test_remove_and_install_cleanup_handle_unreadable_subdirs_and_refuse_symlinks',
                    '2': ['data', 'remove', 'nothing']},
    'plugins': {'0': _PLUGINS + 'test_the_command_lists_enables_checks_and_disables',
                '1': _PLUGINS + 'test_an_environment_that_cannot_be_probed_exits_1',
                '2': ['plugins', '--root', '{tmp}/missing']},
    'plugins enable': {'0': _PLUGINS + 'test_the_command_lists_enables_checks_and_disables',
                       '1': _PLUGINS + 'test_a_data_directory_that_cannot_be_written_is_a_named_error',
                       '2': _PLUGINS + 'test_what_cannot_be_done_exits_2_with_its_reason'},
    'plugins disable': {'0': _PLUGINS + 'test_the_command_lists_enables_checks_and_disables',
                        '1': (_enabled_where_nothing_runs,
                              ['plugins', 'disable', 'x', '--python', '{tmp}/none/bin/python']),
                        '2': ['plugins', 'disable', 'x', '--python', '{tmp}/none/bin/python']},
    'plugins check': {'0': _PLUGINS + 'test_the_command_lists_enables_checks_and_disables',
                      '1': 'tests/plugins/test_kit.py::test_plugins_check_reports_the_kits_verdict_or_why_it_gave_none',
                      '2': _PLUGINS + 'test_a_group_that_is_none_is_a_usage_error'},
    SURFACE.KIT: {'0': 'tests/plugins/test_kit.py::test_the_kit_runs_as_a_module_and_answers_on_its_descriptor',
                  '1': 'tests/plugins/test_kit.py::test_the_kit_runs_as_a_module_and_answers_on_its_descriptor',
                  '2': ['--seconds', '0', 'x']},
    'examples run': {'0': 'tests/cli/test_examples.py::test_examples_run_matches_expected_handles_skip_missing_heads_'
                          'drift_and_update',
                     '1': 'tests/cli/test_examples.py::test_examples_run_matches_expected_handles_skip_missing_heads_'
                          'drift_and_update',
                     '2': ['examples', 'run', '--root', '{tmp}/missing']},
    'design': {'0': _DESIGN + 'test_design_builds_a_k_point_design_from_a_k_point_search_run_and_exports_it',
               '1': 'tests/cli/test_coordinate_plugins.py::test_a_reader_that_fails_once_it_runs_exits_1',
               '2': ['design', '{tmp}/a.tsv']},
    'export': {'0': _DESIGN + 'test_export_supports_sparse_and_adaptive_search_runs_across_all_formats',
               '1': 'tests/cli/test_coordinate_plugins.py::test_export_refuses_names_apfs_holds_as_one_file',
               '2': ['export', '{tmp}/a.json', '--out-dir', '{tmp}/o']},
    'evaluate': {'0': _EVALUATE + 'test_evaluate_scores_a_k_point_design_and_refuses_what_needs_64_points',
                 '1': _EVALUATE + 'test_evaluate_scores_a_k_point_design_and_refuses_what_needs_64_points',
                 '2': ['evaluate', '--out-dir', '{tmp}/o']},
    'search': {'0': 'tests/cli/test_search_time_limit.py::test_a_cut_search_is_written_with_a_warning_and_exit_'
                    'status_0',
               '1': _EVALUATE + 'test_a_search_names_its_code_by_module_under_the_services_own_rules',
               '2': ['search', '--out-dir', '{tmp}/o']},
    'eeg-summary': {'0': _CHANNELS + 'test_eeg_summary_and_prior_commands_match_node_on_fake_worker_and_real_edf',
                    '1': _CHANNELS + 'test_eeg_summary_and_prior_commands_match_node_on_fake_worker_and_real_edf',
                    '2': ['eeg-summary', '{tmp}/a.edf']},
    'study': {'0': _EVALUATE + 'test_study_runs_a_k_point_design_in_every_protocol',
              '1': _EVALUATE + 'test_study_byte_parity_across_noise_seeds_displacements_heads_and_partial_failure',
              '2': ['study', '{tmp}/a.json', '{tmp}/b.json', '--out-dir', '{tmp}/o']},
    'prior': {'0': _CHANNELS + 'test_eeg_summary_and_prior_commands_match_node_on_fake_worker_and_real_edf',
              '1': 'tests/cli/test_exit_rule.py::test_a_prior_whose_fit_fails_or_cannot_be_written_exits_1',
              '2': (_no_summary, ['prior', '{tmp}/bad.json', '--out', '{tmp}/p.json'])},
    'channels': {'0': _CHANNELS + 'test_the_channels_command_writes_the_report_from_summary_files_and_directories',
                 '1': 'tests/cli/test_exit_rule.py::test_what_was_computed_and_cannot_be_written_exits_1[channels]',
                 '2': ['channels', '{tmp}/a.json']},
    'pareto': {'0': _CHANNELS + 'test_the_pareto_command_ranks_the_electrode_count_and_merges_seed_runs',
               '1': 'tests/cli/test_exit_rule.py::test_what_was_computed_and_cannot_be_written_exits_1[pareto]',
               '2': ['pareto', '{tmp}/a.json']},
}


def test_every_command_that_runs_has_its_exit_codes():
    commands = SURFACE.surface()['command_line']['commands']
    runs = {name for name, command in commands.items() if command.get('subcommand') != 'required'}
    assert runs | {'version', SURFACE.KIT} == set(SURFACE.EXIT_CODES)


def test_every_exit_code_has_a_case():
    assert {command: set(codes) for command, codes in SURFACE.EXIT_CODES.items()} == \
        {command: set(codes) for command, codes in EXIT_CASES.items()}


def _defined_tests(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.ClassDef):
            names.update(f'{node.name}::{item.name}' for item in node.body
                         if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)))
    return names


def test_every_named_test_exists():
    for command, codes in EXIT_CASES.items():
        for code, case in codes.items():
            if isinstance(case, str):
                path, _, name = case.partition('::')
                assert (ROOT / path).is_file(), (command, code, case)
                assert name.split('[')[0] in _defined_tests(ROOT / path), (command, code, case)


_RUN = [(command, code, case) for command, codes in EXIT_CASES.items() for code, case in codes.items()
        if not isinstance(case, str)]


@pytest.mark.parametrize('command, code, case', _RUN, ids=[f'{command} {code}' for command, code, _case in _RUN])
def test_the_command_exits_with_its_code(tmp_path, monkeypatch, capsys, command, code, case):
    from eeglayoutlab.cli import main as cli
    from eeglayoutlab.plugins import testing as kit

    if code == '1' and command == 'data list' and os.geteuid() == 0:
        pytest.skip('root reads a directory whatever its mode')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr('sys.stdin', io.StringIO(''))  # no terminal: nothing is asked
    monkeypatch.setattr(cli, '_open_browser', lambda *args, **kwargs: pytest.fail('a browser was opened'))
    prepare, argv = (case[0], case[1]) if isinstance(case, tuple) else (None, case)
    if prepare is not None:
        prepare(tmp_path)
    run = kit._main if command == SURFACE.KIT else cli.main
    try:
        status = run([part.format(tmp=tmp_path) for part in argv])
    except SystemExit as stop:
        status = stop.code
    finally:
        for path in (tmp_path, *tmp_path.rglob('*')):
            if path.is_dir() and not path.is_symlink():
                path.chmod(0o700)
    assert status == int(code), capsys.readouterr()
