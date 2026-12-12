"""A value that passes between a use case and the core has one meaning (phase 4 plan, slice 8).

``eeglayoutlab.core.types`` holds the classes. A use case puts one together or receives one; the kernels keep
taking arrays. This file holds what each class checks, that the functions which return one do, and the rules that
keep a use case from going back to positions and dictionary keys: no use case unpacks or indexes such a return,
and the ``search_stop`` of a result has one writer.
"""
from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import numpy as np
import pytest

from eeglayoutlab.core.evaluation import lmmse
from eeglayoutlab.core.search import local_radius
from eeglayoutlab.core.search.local_radius import bounded_radius_search
from eeglayoutlab.core.types import (BankLayout, ElectrodeFields, FieldRetention, ForwardInput, SearchOutcome, SearchStop,
                                     SourceSet)

from test_local_radius_compute import _chain_domain, _grid_patch_fixture, _no_bounded_construction, chain
from eeglayoutlab.core.geometry.radius_domain import RadiusDomain

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'src/eeglayoutlab'
TYPES = PACKAGE / 'core/types.py'
# The functions that return one of the classes, by the name a caller writes.
TYPED = {'bounded_radius_search': SearchOutcome, 'mismatch_field_retention': FieldRetention}


def _rows(values):
    return np.asarray(values, dtype=np.int64)


def test_the_module_of_the_types_imports_numpy_and_nothing_of_the_project():
    tree = ast.parse(TYPES.read_text(encoding='utf-8'))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {'.' * node.level + (node.module or '') for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {'__future__', 'dataclasses', 'typing', 'numpy'}
    # Each class is defined here and nowhere else in the package.
    names = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
    assert names == {'BankLayout', 'ElectrodeFields', 'FieldRetention', 'ForwardInput', 'SearchOutcome', 'SearchStop',
                     'SourceSet'}
    elsewhere = [f'{path.relative_to(ROOT)}: {node.name}' for path in sorted(PACKAGE.rglob('*.py')) if path != TYPES
                 for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))) if isinstance(node, ast.ClassDef)
                 and node.name in names]
    assert elsewhere == []


def test_a_layout_is_distinct_rows_of_one_bank_with_a_region_each():
    layout = BankLayout(_rows([7, 3, 9]), _rows([0, 1, 0]), (40, 41))
    assert layout.rows.tolist() == [7, 3, 9] and layout.centers == (40, 41)
    rows = _rows([7, 3, 9])
    assert BankLayout(rows, _rows([0, 0, 0]), (5,)).rows is rows  # held as given: no copy
    with pytest.raises(dataclasses.FrozenInstanceError):
        layout.rows = rows
    for bad, error in (
            ((np.asarray([7, 3, 9], dtype=np.int32), _rows([0, 1, 0]), (40, 41)), TypeError),   # another integer
            (([7, 3, 9], _rows([0, 1, 0]), (40, 41)), TypeError),                               # a list
            ((_rows([[7, 3, 9]]), _rows([[0, 1, 0]]), (40, 41)), TypeError),                    # not a vector
            ((_rows([7, 3, 9]), np.asarray([0., 1., 0.]), (40, 41)), TypeError),                # regions as floats
            ((_rows([7, 3, 9]), _rows([0, 1]), (40, 41)), ValueError),                          # a row without a region
            ((_rows([7, 3, 7]), _rows([0, 1, 0]), (40, 41)), ValueError),                       # a row twice
            ((_rows([7, -3, 9]), _rows([0, 1, 0]), (40, 41)), ValueError),                      # no row of a bank
            ((_rows([7, 3, 9]), _rows([0, 2, 0]), (40, 41)), ValueError),                       # a region without a centre
            ((_rows([7, 3, 9]), _rows([0, -1, 0]), (40, 41)), ValueError),
            ((_rows([7, 3, 9]), _rows([0, 1, 0]), [40, 41]), TypeError),                        # centres as a list
            ((_rows([7, 3, 9]), _rows([0, 1, 0]), (np.int64(40), 41)), TypeError),              # a numpy integer
    ):
        with pytest.raises(error):
            BankLayout(*bad)


def test_the_stop_of_a_search_is_written_in_one_form():
    stop = SearchStop(5, 12_000_000, False, True)
    assert list(stop.json().items()) == [('work_units', 5), ('work_budget_units', 12_000_000),
                                         ('budget_reached', False), ('deadline_reached', True)]
    # The limit of the run is a member of the run: the use case adds it, last.
    assert list(stop.json(time_limit_seconds=135).items())[-1] == ('time_limit_seconds', 135)
    assert list(stop.json(time_limit_seconds=135))[:4] == list(stop.json())
    assert SearchStop(0, None, False, False).json() == {'work_units': 0, 'work_budget_units': None,
                                                        'budget_reached': False, 'deadline_reached': False}
    for flags in ((1, False), (False, 0), (None, False), (np.bool_(True), False)):
        with pytest.raises(TypeError):
            SearchStop(5, None, *flags)


def test_an_outcome_agrees_with_its_diagnostics():
    stop = SearchStop(5, None, False, False)
    layout = BankLayout(_rows([1, 2]), _rows([0, 0]), (9,))
    winner = {'candidate_bank_indices': [1, 2], 'region_indices': [0, 0], 'centers': [9], 'sensitivity_tail': .5}
    found = SearchOutcome(layout, winner, .5, stop, False, {'search_stop': stop.json(), 'infeasibility_certified': False})
    assert found.winner is winner and found.stop is stop
    none = SearchOutcome(None, None, None, stop, True, {'search_stop': stop.json(), 'infeasibility_certified': True})
    assert none.layout is None and none.infeasibility_certified is True
    for members in (
            (layout, None, .5, stop, False, {'search_stop': stop.json()}),                 # a layout without its snapshot
            (None, winner, .5, stop, False, {'search_stop': stop.json()}),
            (layout, winner, .5, stop, True, {'search_stop': stop.json(), 'infeasibility_certified': True}),
            (layout, winner, .5, stop, False, {}),                                         # diagnostics without the stop
            (layout, winner, .5, stop, False, {'search_stop': {**stop.json(), 'deadline_reached': True}}),
            (None, None, None, stop, True, {'search_stop': stop.json()}),                  # a proof the diagnostics lack
            (None, None, None, stop, False, {'search_stop': stop.json(), 'infeasibility_certified': True}),
            (None, None, None, stop, 1, {'search_stop': stop.json(), 'infeasibility_certified': True}),
    ):
        with pytest.raises(ValueError):
            SearchOutcome(*members)


def test_the_search_returns_its_layout_its_stop_and_its_proof_as_one_value(monkeypatch):
    domain, engine, grid = _grid_patch_fixture()
    start = ((int(grid[3, 4]), int(grid[22, 4])),)
    outcome = bounded_radius_search(domain, engine, start, seed=202611)
    assert type(outcome) is SearchOutcome and type(outcome.layout) is BankLayout and type(outcome.stop) is SearchStop
    winner, diagnostics = outcome.winner, outcome.diagnostics
    assert outcome.layout.rows.dtype == np.int64 and outcome.layout.rows.tolist() == winner['candidate_bank_indices']
    assert outcome.layout.regions.tolist() == winner['region_indices']
    assert list(outcome.layout.centers) == winner['centers'] and len(outcome.layout.centers) == 2
    assert outcome.sensitivity_tail == winner['sensitivity_tail']
    assert outcome.infeasibility_certified is False and diagnostics['infeasibility_certified'] is False
    assert diagnostics['search_stop'] == outcome.stop.json() and list(diagnostics)[-1] == 'search_stop'
    assert outcome.stop.budget_reached is False and outcome.stop.deadline_reached is False
    assert outcome.stop.work_budget_units is None and outcome.stop.work_units > 0
    # Each bound is one flag of the stop.
    cut = bounded_radius_search(domain, engine, start, seed=202611, work_budget=outcome.stop.work_units // 3)
    assert cut.stop.budget_reached is True and cut.stop.deadline_reached is False
    late = bounded_radius_search(domain, engine, start, seed=202611, deadline_monotonic=-1.0)
    assert late.stop.deadline_reached is True and late.stop.budget_reached is False and late.layout is not None
    # Without a start there is no layout, no snapshot and no tail; the stop is still there.
    vertices, graph = chain(8)
    small = RadiusDomain(vertices, graph, np.arange(8), np.ones(8), {'a': np.ones(8, bool)}, {'a': [0]}, ['a'], .02)
    none = bounded_radius_search(small, None, ((0,),), 1, work_budget=5)
    assert (none.layout, none.winner, none.sensitivity_tail) == (None, None, None)
    assert none.stop == SearchStop(0, 5, False, False) and none.infeasibility_certified is False
    # The proof that no layout exists is a member of the outcome, and only of one without a layout.
    _no_bounded_construction(monkeypatch)
    line = _chain_domain(20, {'a': np.ones(20, bool)}, {'a': [0]}, ['a'], .5)
    proved = bounded_radius_search(line, None, ((0,),), 1, total_electrodes=8, spacing_m=.015,
                                   center_tuples_exhaustive=True)
    assert proved.layout is None and proved.infeasibility_certified is True
    assert proved.diagnostics['infeasibility_certified'] is True
    unproved = bounded_radius_search(line, None, ((0,),), 1, total_electrodes=8, spacing_m=.015)
    assert unproved.layout is None and unproved.infeasibility_certified is False


def test_the_mismatch_evaluation_returns_its_three_numbers_by_name():
    rng = np.random.default_rng(8)
    reference, nominal = rng.normal(size=(64, 40)), rng.normal(size=(8, 40))
    weights = rng.uniform(.5, 1.5, 40)
    retention = lmmse.mismatch_field_retention(nominal, nominal, reference, reference, weights)
    assert type(retention) is FieldRetention and FieldRetention._fields == ('relative', 'candidate', 'reference')
    assert retention.relative == retention.candidate / retention.reference
    assert retention == (retention.relative, retention.candidate, retention.reference)  # a tuple, as it was


def test_the_fields_of_a_layout_are_held_as_given_and_split_by_view():
    rng = np.random.default_rng(3)
    h, xyz = rng.normal(size=(8, 50)), rng.normal(size=(8, 3))
    fields = ElectrodeFields(h, xyz, 40)
    assert fields.potentials is h and fields.xyz_mm is xyz
    # The two halves are the views a call site took by slicing: same memory, shape, strides and flags, so a kernel
    # is handed the array it was handed before.
    for got, want in ((fields.dictionary, h[:, :40]), (fields.generation, h[:, 40:])):
        assert np.shares_memory(got, h) and got.shape == want.shape and got.strides == want.strides
        assert got.__array_interface__['data'] == want.__array_interface__['data']
        assert (got.flags.c_contiguous, got.flags.f_contiguous, got.flags.aligned) == (
            want.flags.c_contiguous, want.flags.f_contiguous, want.flags.aligned)
    # A field of the dictionary alone (a displaced layout's rows): the whole of it, contiguous as given.
    alone = np.ascontiguousarray(h[:, :40])
    only = ElectrodeFields(alone, xyz, 40)
    assert only.dictionary.shape == (8, 40) and only.dictionary.flags.c_contiguous and only.generation.shape == (8, 0)
    assert only.dictionary.__array_interface__['data'] == alone.__array_interface__['data']
    for bad, error in (
            ((h.tolist(), xyz, 40), TypeError), ((h[0], xyz, 40), TypeError),
            ((h.astype(int), xyz, 40), TypeError), ((h, xyz[:, :2], 40), TypeError), ((h, xyz.tolist(), 40), TypeError),
            ((h, xyz[:7], 40), ValueError), ((h, xyz, 0), ValueError), ((h, xyz, 51), ValueError),
            ((h, xyz, 40.), ValueError), ((h, xyz, np.int64(40)), ValueError)):
        with pytest.raises(error):
            ElectrodeFields(*bad)
    assert ElectrodeFields(h.astype(np.float32), xyz, 50).generation.shape == (8, 0)  # any floating type, as given


def test_a_forward_input_is_of_one_head_and_one_source_set():
    rng = np.random.default_rng(4)
    h, xyz = rng.normal(size=(8, 50)), rng.normal(size=(8, 3))
    sources = SourceSet(None, np.zeros((40, 3)), np.zeros((10, 3)), np.ones(40), np.ones(10))
    reference = ElectrodeFields(np.zeros((64, 50)), rng.normal(size=(64, 3)), 40)
    forward = ForwardInput(sources, reference, ElectrodeFields(h, xyz, 40))
    assert forward.sources.head_id is None and SourceSet('ixi002', *dataclasses.astuple(sources)[1:]).head_id == 'ixi002'
    # Other rows of the same head: the sources and the reference are the same objects.
    moved = forward.with_electrodes(h[:, :40], xyz + 1)
    assert moved.sources is sources and moved.reference is reference and moved.electrodes.dictionary_count == 40
    assert moved.electrodes.potentials.shape == (8, 40)
    # The engine's noise kernel: the rows' coordinates, the reference's, then the kernel's numbers.
    assert forward.noise_kernel(None) is None
    kernel = forward.noise_kernel((.5, 20.))
    assert kernel[0] is xyz and kernel[1] is reference.xyz_mm and kernel[2:] == (.5, 20.)
    for members in ((sources, reference, ElectrodeFields(h, xyz, 30)),            # another dictionary
                    (sources, reference, ElectrodeFields(h[:, :45], xyz, 40)),    # neither the dictionary nor all sources
                    (sources, ElectrodeFields(np.zeros((64, 41)), reference.xyz_mm, 40), ElectrodeFields(h, xyz, 40))):
        with pytest.raises(ValueError):
            ForwardInput(*members)
    for bad, error in (((3, np.zeros((40, 3)), np.zeros((10, 3)), np.ones(40), np.ones(10)), TypeError),
                       ((None, np.zeros((40, 2)), np.zeros((10, 3)), np.ones(40), np.ones(10)), TypeError),
                       ((None, np.zeros((40, 3)), np.zeros((10, 3)), np.ones((40, 1)), np.ones(10)), TypeError),
                       ((None, np.zeros((40, 3)), np.zeros((10, 3)), np.ones(39), np.ones(10)), ValueError),
                       ((None, np.zeros((40, 3)), np.zeros((10, 3)), np.ones(40), np.ones(11)), ValueError)):
        with pytest.raises(error):
            SourceSet(*bad)


# --- The rules ---------------------------------------------------------------------------------------------------

def _name(call: ast.Call):
    return call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, 'attr', None)


def taken_by_position(text: str, path: str = 'sample.py') -> list[str]:
    """The places where ``text`` takes the return of a typed function apart by position: unpacked into several
    names, indexed, starred or looped over."""
    found = []
    for node in ast.walk(ast.parse(text, path)):
        for child in ast.iter_child_nodes(node):
            if not (isinstance(child, ast.Call) and _name(child) in TYPED):
                continue
            how = None
            if isinstance(node, ast.Assign) and node.value is child \
                    and any(isinstance(target, (ast.Tuple, ast.List)) for target in node.targets):
                how = 'unpacked'
            elif isinstance(node, ast.Subscript) and node.value is child:
                how = 'indexed'
            elif isinstance(node, ast.Starred):
                how = 'starred'
            elif isinstance(node, (ast.For, ast.comprehension)) and node.iter is child:
                how = 'looped over'
            if how:
                found.append((child.lineno, f'{_name(child)} {how}'))
    return [f'{path}:{line}: {what}' for line, what in sorted(found)]


def stops_written(text: str, path: str = 'sample.py') -> list[str]:
    """The places where ``text`` writes a ``search_stop`` otherwise than as ``SearchStop.json()``: a dictionary
    written out with the stop's members, a member set in a stop, or ``search_stop`` given another value. Moving the
    member (``d["search_stop"] = d.pop("search_stop")``) writes nothing."""
    def member(node):
        return isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and node.slice.value == 'search_stop'

    def stop_json(value):
        if isinstance(value, ast.Call) and _name(value) == 'json':
            return True
        return isinstance(value, ast.Call) and _name(value) == 'pop' and value.args \
            and isinstance(value.args[0], ast.Constant) and value.args[0].value == 'search_stop'

    found = []
    for node in ast.walk(ast.parse(text, path)):
        if isinstance(node, ast.Dict):
            keys = [key.value for key in node.keys if isinstance(key, ast.Constant)]
            if 'work_units' in keys:  # the budget's constants have 'work_budget_units'; only a stop has the work done
                found.append((node.lineno, 'a stop written out'))
            found += [(value.lineno, 'search_stop given a value') for key, value in zip(node.keys, node.values)
                      if isinstance(key, ast.Constant) and key.value == 'search_stop' and not stop_json(value)]
        elif isinstance(node, (ast.Assign, ast.AugAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                if isinstance(target, ast.Subscript) and member(target.value):
                    found.append((node.lineno, 'a member set in a stop'))
                elif member(target) and not stop_json(node.value):
                    found.append((node.lineno, 'search_stop given a value'))
        elif isinstance(node, ast.Call) and _name(node) in ('update', 'setdefault') and any(
                keyword.arg == 'search_stop' for keyword in node.keywords):
            found.append((node.lineno, 'search_stop given a value'))
    return [f'{path}:{line}: {what}' for line, what in sorted(found)]


def _science():
    return [path for part in ('core', 'forward', 'adapters', 'workflows', 'workers')
            for path in sorted((PACKAGE / part).rglob('*.py')) if path != TYPES]


def test_no_module_of_the_science_takes_a_typed_return_apart_or_writes_a_stop_itself():
    files = _science()
    assert len(files) > 90
    found = []
    for path in files:
        text = path.read_text(encoding='utf-8')
        relative = str(path.relative_to(ROOT))
        found += taken_by_position(text, relative) + stops_written(text, relative)
    assert found == []
    # The two typed functions are called by the use cases that this rule reads.
    called = {name for path in files for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
              if isinstance(node, ast.Call) and (name := _name(node)) in TYPED}
    assert called == set(TYPED)
    # Each returns its class, and says so.
    assert 'SearchOutcome(' in (PACKAGE / 'core/search/local_radius.py').read_text(encoding='utf-8')
    assert local_radius.SearchOutcome is SearchOutcome and lmmse.FieldRetention is FieldRetention


def kernels_written(text: str, path: str = 'sample.py') -> list[str]:
    """The functions of ``text`` that write a noise kernel out as a tuple where an engine is made
    (``noise_kernel=(xyz, reference_xyz, rho, length)``), by name."""
    found = []
    for function in ast.walk(ast.parse(text, path)):
        if isinstance(function, ast.FunctionDef):
            for node in ast.walk(function):
                if isinstance(node, ast.keyword) and node.arg == 'noise_kernel' and any(
                        isinstance(inner, ast.Tuple) for inner in ast.walk(node.value)):
                    found.append(function.name)
    return sorted(set(found))


def test_the_evaluation_takes_its_forward_input_as_one_value():
    """The coordinate evaluation and its robustness protocol hold the fields of a layout, of the reference and the
    sources as one ``ForwardInput``: ``head_space`` returns one, ``layout_engine`` takes one, and the order of a
    noise kernel's members is written once in each. (The radius computers still hold their fields as members: a
    head search binds them again, tests/test_head_search.py holds that it binds every one.)"""
    evaluation = (PACKAGE / 'workflows/design_evaluation.py').read_text(encoding='utf-8')
    robustness = (PACKAGE / 'workflows/design_robustness.py').read_text(encoding='utf-8')
    # layout_engine stacks the reference under a small layout, so it puts its kernel together itself; nothing else does.
    assert kernels_written(evaluation) == ['layout_engine'] and kernels_written(robustness) == []
    tree = ast.parse(evaluation)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    assert [argument.arg for argument in functions['layout_engine'].args.args] == ['forward', 'kernel']
    returned = [node.value for node in ast.walk(functions['head_space']) if isinstance(node, ast.Return)]
    assert len(returned) == 1 and isinstance(returned[0], ast.Tuple) and len(returned[0].elts) == 2
    assert _name(returned[0].elts[0]) == 'ForwardInput'
    # The context of the robustness protocol names the forward input, not its parts.
    context = next(node for node in ast.walk(functions['evaluate']) if isinstance(node, ast.Dict)
                   and 'reference_engine' in [key.value for key in node.keys if isinstance(key, ast.Constant)])
    assert [key.value for key in context.keys] == ['root', 'data', 'kernel', 'scalp', 'forward', 'engine', 'reference_engine']
    assert kernels_written('def f():\n    return Engine(h, hb, w, noise_kernel=None if k is None else (xyz, ref, *k))\n'
                           'def g():\n    return Engine(h, hb, w, noise_kernel=forward.noise_kernel(k))\n') == ['f']


def test_the_readings_see_each_form():
    apart = (
        'winner, diagnostics = bounded_radius_search(domain, engine, combinations, seed)\n'
        'relative, candidate, reference = lmmse.mismatch_field_retention(a, b, c, d, w)\n'
        'first = bounded_radius_search(domain, engine, combinations, seed)[0]\n'
        'print(*mismatch_field_retention(a, b, c, d, w))\n'
        'for value in mismatch_field_retention(a, b, c, d, w):\n    pass\n'
        'values = [value for value in rs.bounded_radius_search(domain, engine, combinations, seed)]\n'
        'outcome = bounded_radius_search(domain, engine, combinations, seed)\n'
        'retention = mismatch_field_retention(a, b, c, d, w)\n'
        'tail = bounded_radius_search(domain, engine, combinations, seed).sensitivity_tail\n')
    assert [entry.split(': ', 1)[1] for entry in taken_by_position(apart)] == [
        'bounded_radius_search unpacked', 'mismatch_field_retention unpacked', 'bounded_radius_search indexed',
        'mismatch_field_retention starred', 'mismatch_field_retention looped over', 'bounded_radius_search looped over']
    written = (
        'stop = {"work_units": 0, "work_budget_units": budget, "budget_reached": False, "deadline_reached": False}\n'
        'diagnostics["search_stop"]["time_limit_seconds"] = limit\n'
        'diagnostics["search_stop"] = dict(stop)\n'
        'result = {"status": "no_layout", "diagnostics": {"search_stop": stop}}\n'
        'diagnostics.update(search_stop=stop)\n'
        'diagnostics["search_stop"] = outcome.stop.json(time_limit_seconds=limit)\n'
        'diagnostics = {"search_stop": SearchStop(0, budget, False, False).json(time_limit_seconds=limit)}\n'
        'diagnostics = {"search_stop": (ended := search_stop()).json()}\n'
        'diagnostics["search_stop"] = diagnostics.pop("search_stop")\n'
        'flags = {"budget_reached": False, "deadline_reached": False}\n'
        'cut = result["diagnostics"]["search_stop"]["deadline_reached"] is True\n')
    assert [entry.split(': ', 1)[1] for entry in stops_written(written)] == [
        'a stop written out', 'a member set in a stop', 'search_stop given a value', 'search_stop given a value',
        'search_stop given a value']
