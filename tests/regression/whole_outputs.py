"""Every whole result of the request suite, as one text that two trees of code can be compared by.

``phase4_baseline.py`` compares a chosen part of each result with the recorded numbers: the scores, the geometry,
the bank rows, the regions and the seed, as dictionaries without their order. A change that only moves code must
also leave the rest as it was: the diagnostics of a search, the provenance, the order of the members. This tool
runs the suite unchanged (so its own comparison is made too), keeps every result file, and writes one text of
them: each leaf on a line under its path, in the file's own order of members, numbers exactly.

    python tests/regression/whole_outputs.py capture --root SCRATCH --work BEFORE
    python tests/regression/whole_outputs.py text BEFORE before.txt
    (change the code, synchronize SCRATCH, capture into AFTER, write after.txt)
    cmp before.txt after.txt

What must differ between two trees of code is masked (the member and its place stay, its value becomes
``<masked>``): the times; the digests of the code; and what is derived from them, which are the keys, the record
identifiers, the digests of records and results, and the paths that a key names. A member named ``id`` is masked
only when its value is one of those keys: the identifier of a layout or of a prior is the science's and is
compared. A path under the work directory is written as ``<WORK>``. A file that is not JSON (an exported montage,
a figure) is one line with its size and digest. Used first in phase 4, slice 8 (docs/design/0001-phase-4-plan.md).

Identities (slice 9). A slice that changes how an identity names its data changes every identity and no result, so
the two are compared apart:

    python tests/regression/whole_outputs.py text BEFORE before.txt --without-identities
    python tests/regression/whole_outputs.py identities SCRATCH before-identities.json
    (change the code; the same two commands give the texts and identities after)
    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH
    python tests/regression/whole_outputs.py compare-identities before-identities.json after-identities.json --root SCRATCH

``--without-identities`` writes every member named ``identity`` as one masked line. ``identities`` writes the
identities the service forms on a root for a fixed list of requests, by its own functions and without a worker: the
coordinate evaluation's (plain, each conductivity scenario, two heads, a data prior, a robustness protocol), the
editor's, signal simulation's of both versions and the radius searches' (plain, a data prior, a head, a joint
search); the suite's result files hold the identities of what it ran, which are the evaluation's and the searches'.
``compare-identities`` pairs the identities of two captures or two such files by their place and checks the rule
of the slice (``compare_identity``): the one after has ``data``, the packages by name with the content digests the
root's index publishes; every row that left a member of rows is a file of one of those packages, with the digest
the file has; the rows that stay have their values and their order, and no row is new; every other member is equal.
``--ignore-code`` leaves the member ``code`` out, for two captures made on trees whose code differs elsewhere.

Without a root (phase 4, slice 13, step 4): with ``EEG_REGRESSION_PACKAGE=DIR``, ``DIR`` a directory outside every
checkout that holds a copy of the package (``rsync -a --delete --exclude __pycache__ src/eeglayoutlab DIR/``), the
suite imports and starts that copy, which is the installed form, and ``--root`` (of ``capture`` and ``identities``)
is ``DIR/eeglayoutlab/resources``; the data come from the store ``EEGLAYOUTLAB_DATA_DIR`` names.

``--rule resources`` checks the rule of slice 13, step 3 instead (``compare_resources``): every row of ``digests``,
``inputs`` or ``region_files`` that is a resource of the package left; each, but the search configuration that
nothing reads, is in the ``code`` beside it as ``eeglayoutlab/resources/<name>`` with the same digest; ``code`` names
the same modules, each with the digest of its file under the root's ``src``, and then the resources, each with the
digest of its file there; ``inputs`` and ``region_files`` that the move left empty are left out; every other member
is equal, at any depth.

``--rule slice14`` checks the rule of phase 4, slice 14, step 1 (``compare_slice14``), on two captures or two files
of ``identities`` made before and after the step:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule slice14

The identities of 1.0: the first member, the version (``schema`` or ``version``), is now ``schema`` with the
version of 1.0 for its kind (``SLICE14``; a native forward field's key keeps its ``provider_version``, at
``reception-exact-forward/3``); the
members that left were empty (``digests``, ``inputs``, ``region_files``) or may have held anything (signal simulation
version 2's ``numerical_runtime_sha256``, the forward field key's ``python``, ``numpy`` and ``scipy``); ``head`` and
``shared_heads`` lost their empty ``digests`` and nothing else; the ``code`` (a forward field key's ``code_sha256``)
names the same modules and resources but, in version 2, those of the runtime inspector's closure that its worker's
does not hold, each with the digest of its file in the code tree of the root (``adapters.resources.code_tree``); the
``forward`` of version 2 follows the rule as an identity of its own; every other member is equal, at any depth. It
prints how many identities followed the rule, and which did not and why.

``--rule dispatch`` checks the rule of plan 0006, slice 4 (``compare_dispatch``), which edits
``workflows/design_evaluation.py`` alone and imports nothing new:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule dispatch

The members of every identity keep their names, order and values, at any depth, but for one entry of a ``code``
(version 2's ``forward.code``, a native forward field key's ``code_sha256``):
``eeglayoutlab.workflows.design_evaluation``, which moved to the digest of its file in the code tree of the root, in
every identity that holds it. A ``code`` names the same modules and resources as before, which are the recorded
closures of the workers it names (``workers/closures.json``), and it holds that entry exactly when one of those
closures does. It prints the workers whose closure holds the module and the measured set: the identities whose entry
moved and those equal throughout, by kind (design, personal, editor, head, joint, v2 by its ``forward``, native;
radius and v1 hold no such entry).

``--rule probe`` checks the rule of plan 0006, slice 5 (``compare_probe``), built as ``--rule dispatch`` is:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule probe

Slice 5 adds a worker, the probe of plugins, whose closure is its own, and edits one file that a closure holds:
``adapters/extensions/__init__.py`` (``PROBE_MODULES``), which only the probe's closure holds, and no identity names
the probe's code (no calculation runs it). A ``code`` may move only the entry of a module of ``PROBE_MODULES``, to the
digest of its file in the code tree of the root, and only in an identity whose workers' recorded closures hold it:
none, so every identity is equal throughout, at any depth, and a ``code`` names the same modules and resources as
before, the recorded closures of the workers it names. It prints the workers whose closure holds each module of
``PROBE_MODULES`` and the measured set, by kind, as ``--rule dispatch`` does.

``--rule readers`` checks the rule of plan 0006, slice 6 (``compare_readers``), built as ``--rule probe`` is:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule readers

Slice 6 reads ``design-evaluation/3`` records and computes nothing new. It edits one file that a closure holds,
``forward/reception_forward_provider.py`` (``READERS_MODULES``: signal simulation reads ``/3``, G9), and imports
nothing new into any closure. A ``code`` may move only that module's entry, and must: to the digest of its file in
the code tree of the root, in exactly the identities whose workers' recorded closures hold it (nine workers:
``build_scalp_node_table``, ``design_evaluation``, ``electrode_editor``, ``inspect_reception_runtime``,
``inspect_reception_runtime_snapshot``, ``personal_head_evaluation``, ``run_head_radius_compute``,
``run_shared_radius_compute``, ``run_source_reception_v2``); every other member is equal, at any depth. Expected:
design, personal, editor, head, joint, v2 (by its ``forward``) and native move; radius and v1 are equal throughout.
It prints the workers whose closure holds the module and the measured set, by kind.

``--rule noise`` checks the rule of plan 0006, slice 7 (``compare_noise``), built as ``--rule readers`` is:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule noise

Slice 7 computes noise-model plugins in the evaluation's worker. It edits three files that closures hold
(``NOISE_MODULES``): ``workers/design_evaluation.py`` (the ``design_evaluation`` worker's alone),
``workflows/design_evaluation.py`` (``design_evaluation``, ``electrode_editor``, ``personal_head_evaluation``,
``run_head_radius_compute``, ``run_shared_radius_compute``) and ``workflows/local_radius_compute.py``
(``run_head_radius_compute``, ``run_local_radius_compute``, ``run_shared_radius_compute``); each entry moves, and must,
to the digest of its file in the code tree of the root, in exactly the identities whose workers' recorded closures
hold it. It adds eight modules to the ``design_evaluation`` worker's closure alone (``NOISE_ADDED``: the plugins'
interface ``eeglayoutlab.plugins``, ``adapters.extensions`` with its ``identity``, ``installed``, ``loader``,
``resolver`` and the new ``running``, and ``adapters.import_reading``), each added with the digest of its file now to
exactly the identities whose closures hold it, in the ``code``'s order; nothing else is added and nothing leaves, and
every other member is equal, at any depth. Expected: design, v2 (by its ``forward``) and native, whose code is the
evaluation worker's closure, move and gain the eight; personal, editor, head, joint and radius move; v1 is equal
throughout. The review of slice 7 also edits ``adapters.extensions`` (its docstring), ``identity``, ``loader`` and
``resolver`` (the declaration's digest, the verifying loader) and ``workers/extension_probe.py``: before slice 7 only
the probe's closure held them, which no calculation's identity names, so they are among the eight added, with the
digest of their files now, and the probe's worker is no calculation's. Its second round edits the worker and the
workflow again (the worker's private event stream), ``running``, ``loader`` and ``identity``, and its third
``running`` and ``loader`` again: all of them already among ``NOISE_MODULES`` and ``NOISE_ADDED``, so the rule stays
as it is.

``--rule metrics`` checks the rule of plan 0006, slice 8 (``compare_metrics``), built as ``--rule noise`` is:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule metrics

Slice 8 computes metric plugins in the evaluation's worker. It edits two files that closures hold
(``METRICS_MODULES``): ``workflows/design_evaluation.py`` (``design_evaluation``, ``electrode_editor``,
``personal_head_evaluation``, ``run_head_radius_compute``, ``run_shared_radius_compute``) and
``adapters/extensions/running.py`` (the ``design_evaluation`` worker's alone); each entry moves, and must, to the
digest of its file in the code tree of the root, in exactly the identities whose workers' recorded closures hold it.
It adds no module to any closure (the runner already imported ``eeglayoutlab.plugins``, whose file it leaves as it
is), and every other member is equal, at any depth. Expected: design, v2 (by its ``forward``) and native, whose code
is the evaluation worker's closure, move; personal, editor, head and joint move (the workflow); radius and v1 are
equal throughout.

``--rule formats`` checks the rule of plan 0006, slice 10 (``compare_formats``), built as ``--rule metrics`` is:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule formats

Slice 10 reads and writes coordinate files with format plugins in a new worker, ``coordinate_format``, whose closure
holds the new ``adapters.extensions.formats`` and modules the evaluation's closure already held; it edits no file that
another worker's closure holds (``FORMATS_MODULES`` is empty), and the new worker is no calculation's. The design's
source metadata it records (``electrode-coordinate-source/4``) stays outside every key. So no kind changes: every
identity is equal throughout, at any depth, and a ``code`` names the same modules and resources as before, the recorded
closures of the workers it names. Expected: every kind equal throughout, none moved.

``--rule transition`` checks the rule of plan 0006, slice 13 (``compare_transition``): the whole transition of
0.5.0, the union of the rules of slices 4 to 12, between a capture of slice 0 (the code of 0.4.0) and one of the
final tree:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule transition

The modules whose files the slices edit and that closures held before (``TRANSITION_MODULES``): the evaluation's
workflow (slices 4, 7 and 8, ``--rule dispatch``, ``noise`` and ``metrics``), its worker (slice 7), the radius
request rules ``workflows/local_radius_compute.py`` (slice 7) and the provider of signal simulation's exact
forward fields (slice 6, ``--rule readers``); each entry moves, and must, to the digest of its file in the code
tree of the root, in exactly the identities whose workers' recorded closures hold it. The modules the slices add
to a closure (``TRANSITION_ADDED``, slice 7's eight, ``NOISE_ADDED``, among them ``adapters.extensions``, which
slice 5 edits while only the probe's closure holds it, and ``running``, which slice 8 edits) are added with the
digest of their files now, to exactly the identities whose closures hold them; nothing else moves, is added or
leaves, and every other member is equal, at any depth. Slices 5 (``--rule probe``), 9, 10 (``--rule formats``),
11 and 12 edit no other module of a calculation's closure. Expected against slice 0: design, v2 (by its
``forward``) and native move and gain the eight; personal, editor, head, joint and radius move; v1 is equal
throughout. A capture made on slice 4's base (``f4d6af0``) stands for slice 0's: its closures, and the files they
hold, are slice 0's. Between two later slices the rule does not apply, since a module need not have moved; ``--rule
formats`` then checks that nothing did after slice 10.

``--rule round`` checks the rule of plan 0006's adversarial round on 0.5.0 (``compare_round``), against a capture of
slice 13:

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule round

The round's fixes edit two files that closures hold (``ROUND_MODULES``): the runner of plugins,
``adapters/extensions/running.py``, and the plugins' interface, ``plugins/__init__.py``; each entry moves, and must,
to the digest of its file in the code tree of the root, in exactly the identities whose workers' recorded closures
hold it. It adds no module to any closure, and every other member is equal, at any depth. Expected: design, v2 (by
its ``forward``) and native, whose code is the evaluation worker's closure, move; personal, editor, head, joint,
radius and v1 are equal throughout. The transition from slice 0 (``--rule transition``) still holds: both modules
are among ``TRANSITION_ADDED``.

``--rule one-zero`` checks the rule of plan 0007, slice 5 (``compare_one_zero``), the whole key change from 0.5.0 to
1.0.0 (Q4), against a capture of 0.5.0 (``s14``):

    python tests/regression/whole_outputs.py compare-identities BEFORE AFTER --root SCRATCH --rule one-zero

Plugin API 1.0.0 edits one file that closures hold (``ONE_ZERO_MODULES``): the plugins' interface,
``plugins/__init__.py``; its entry moves, and must, to the digest of its file in the code tree of the root, in exactly
the identities whose workers' recorded closures hold it. It adds no module to any closure, and every other member is
equal, at any depth. Expected: design, v2 (by its ``forward``) and native move; personal, editor, head, joint, radius
and v1 are equal throughout.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
KEEP_SECONDS = {'time_limit_seconds', 'duration_seconds', 'window_seconds', 'epoch_seconds'}
TIMES = re.compile(r'(_seconds|_ms|_at)$')
CODE = {'code_sha256', 'provider_code_sha256', 'key', 'parent_digest', 'record_sha256', 'resolved_record_sha256',
        'result_sha256', 'identity_sha256'}
KEYS = {'key', 'record_id', 'parent_id', 'job_id', 'result_id', 'request_id'}  # always a key or made from one


class Pairs(list):
    """The members of a JSON object, in the file's order."""


def keys_of(value, found: set) -> None:
    """Every value of a member that is always a key, anywhere in a document."""
    if isinstance(value, Pairs):
        for name, item in value:
            if name in KEYS and isinstance(item, str):
                found.add(item)
            keys_of(item, found)
    elif isinstance(value, list):
        for item in value:
            keys_of(item, found)


WITHOUT_IDENTITIES = False  # ``text --without-identities``: an identity is one masked line
ROWS = ('digests', 'inputs')  # the members of an identity that hold rows of files, at any depth
IGNORE_CODE = False  # ``compare-identities --ignore-code``: the captures are of two trees of code
RULE = 'data'  # ``compare-identities --rule resources``: slice 13, step 3's; ``--rule slice14``: slice 14, step 1's;
# ``--rule dispatch``: plan 0006, slice 4's; ``--rule probe``: plan 0006, slice 5's; ``--rule readers``: slice 6's;
# ``--rule noise``: slice 7's; ``--rule metrics``: slice 8's; ``--rule formats``: slice 10's; ``--rule transition``:
# slice 13's, the union of the slices' rules; ``--rule round``: the adversarial round's on 0.5.0; ``--rule one-zero``:
# plan 0007, slice 5's, from 0.5.0 to 1.0.0
UNREAD = 'configs/single_head_optimization.json'  # a resource that left the radius keys and entered no code
REPO = HERE.parents[1]
# This checkout's ``src``, or the copy of the package ``EEG_REGRESSION_PACKAGE`` names (``k64_baseline.PACKAGE_TREE``).
PACKAGE_TREE = (Path(os.environ['EEG_REGRESSION_PACKAGE']).resolve() if os.environ.get('EEG_REGRESSION_PACKAGE')
                else REPO / 'src')


def masked(name: str, path: str, item=None, keys: frozenset = frozenset()) -> bool:
    if WITHOUT_IDENTITIES and name == 'identity':
        return True
    if name in CODE or name in KEYS or (TIMES.search(name) and name not in KEEP_SECONDS):
        return True
    if name == 'id':
        return isinstance(item, str) and item in keys
    if name in ('sha256', 'path') and path.endswith('.design_result'):
        return True
    if name == 'file' and path.endswith('.provenance'):
        return True
    return name == 'code' and '.identity' in path


def lines_of(value, path: str, work: Path, out: list[str], counts: dict[str, int], keys: frozenset = frozenset()) -> None:
    def text(item) -> str:
        return json.dumps(item.replace(str(work), '<WORK>'), ensure_ascii=False) if isinstance(item, str) else repr(item)

    if isinstance(value, Pairs):
        if not value:
            out.append(f'{path} = {{}}')
        for name, item in value:
            if masked(name, path, item, keys):
                counts[name] = counts.get(name, 0) + 1
                out.append(f'{path}.{name} = <masked>')
            else:
                lines_of(item, f'{path}.{name}', work, out, counts, keys)
    elif isinstance(value, list):
        if not value:
            out.append(f'{path} = []')
        elif len(value) > 8 and all(isinstance(item, (int, float, str, bool)) or item is None for item in value):
            out.append(f'{path} = [{len(value)}] ' + ' '.join(text(item) for item in value))  # a long row on one line
        else:
            for index, item in enumerate(value):
                lines_of(item, f'{path}[{index}]', work, out, counts, keys)
    else:
        out.append(f'{path} = {text(value)}')


def write_text(work: Path, target: Path) -> str:
    """Writes the text of every file under ``work`` to ``target``; returns a line that says what was read."""
    work = work.resolve()
    out: list[str] = []
    counts: dict[str, int] = {}
    files = sorted(path for path in work.rglob('*') if path.is_file())
    documents = [path for path in files if path.suffix == '.json']
    found: set = set()
    for path in documents:  # first every key of the tree, so that an identifier that is one is known wherever it is
        keys_of(json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=Pairs), found)
    keys = frozenset(found)
    for path in files:
        out.append(f'=== {path.relative_to(work).as_posix()}')
        if path.suffix == '.json':
            lines_of(json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=Pairs), '', work, out, counts, keys)
        else:
            data = path.read_bytes()
            out.append(f'{len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()}')
    target.write_text('\n'.join(out) + '\n', encoding='utf-8')
    return (f'{len(documents)} JSON files and {len(files) - len(documents)} others, {len(out)} lines, '
            f'masked {dict(sorted(counts.items()))}')


def capture(root: Path, work: Path) -> int:
    """Runs the suite of ``phase4_baseline.py`` on ``root`` into ``work``. Every result but the electrode editor's is
    a file there already; the editor's, which the suite keeps in memory, are written under ``work/_editor``."""
    sys.path.insert(0, str(HERE))
    import k64_baseline as kb
    import phase4_baseline as pb
    calls = {'count': 0}
    run_editor = kb.run_editor

    def kept(root_, raw, parent):
        result = run_editor(root_, raw, parent)
        calls['count'] += 1
        (work / '_editor').mkdir(parents=True, exist_ok=True)
        (work / '_editor' / f'{calls["count"]:03d}.result.json').write_text(
            json.dumps({'action': raw.get('action'), 'result': result}), encoding='utf-8')
        return result

    kb.run_editor = kept
    return pb.main(['--root', str(root), '--work', str(work)])


def identities(root: Path) -> dict:
    """``{name: {'identity': ...}}``: the identities the service forms on ``root`` for a fixed list of requests (the
    module's text). An identity reads of a request only whether it has a scenario, a head, a prior or a protocol, so
    the requests are those members alone; the editor's parent and signal simulation's record are made here with what
    their checks read, and the runtime digest of version 2, which a subprocess gives, is left out."""
    import asyncio

    sys.path.insert(0, str(PACKAGE_TREE))
    from eeglayoutlab.jobs.editor import EditorJobs
    from eeglayoutlab.jobs.identity import design_context
    from eeglayoutlab.jobs.integrity import InputIntegrity
    from eeglayoutlab.jobs.radius import RadiusCache
    from eeglayoutlab.jobs.reception import ReceptionJobs
    from eeglayoutlab.jobs.runtime import installed_environment, runtime_config

    config = runtime_config(str(root))
    real = config.repository_root
    inputs = InputIntegrity(real, installed_environment(real))

    def names(directory: str, pointer: str) -> list[str]:
        base = root / directory
        return sorted(item.name for item in base.iterdir() if (item / pointer).is_file()) if base.is_dir() else []

    # The scenarios and heads of the root, and those installed in the store that the root does not hold.
    from eeglayoutlab.jobs import data_packages
    installed = data_packages.locations(real).worker_packages()
    scenarios = sorted({*names('results/v2/scalp_node_table_scenarios', 'current.json'),
                        *(name[len('scalp-node-table-'):] for name in installed if name.startswith('scalp-node-table-'))})
    heads = sorted({*names('results/v2/heads', 'table.json'),
                    *(name[len('head-'):] for name in installed if name.startswith('head-'))})
    prior, protocol = {'data_prior': {'rho': 0.2}}, {'robustness': {'protocol': 'standard/1'}}
    requests = {'design/empty': {}, 'design/prior': prior, 'design/robustness': protocol,
                **{f'design/scenario/{name}': {'conductivity_scenario': name} for name in scenarios},
                **{f'design/head/{name}': {'head_id': name} for name in heads[:2]}}
    if scenarios and heads:
        requests['design/all'] = {'conductivity_scenario': scenarios[0], 'head_id': heads[0], **prior, **protocol}
    out: dict = {}
    for name, request in requests.items():
        out[name] = design_context(real, config.native_python, inputs, request).identity
    # The editor's: the design identity of its request with its own schema, code and parent.
    base = design_context(real, config.native_python, inputs, {})
    parent = {'dataset_id': 'cache', 'provenance': {'geometry_sha256': base.admission['geometry_sha256'],
                                                    'surface_admissibility_sha256': base.admission['sha256']}}
    editor = EditorJobs(real, config.native_python, None, inputs=inputs)
    out['editor'] = editor._editor_context({'action': 'prepare'}, base._asdict(), parent, 'p' * 64)['identity']
    # Signal simulation's, of a layout that is here only what the checks read.
    record = {'id': 'r' * 64, 'status': 'completed', 'dataset_id': 'cache', 'compatible': True, 'request': {},
              'layout': {'xyzMm': [[float(index), 0.0, 0.0] for index in range(64)]}, 'provenance': {}}

    class Records:
        def get(self, id):
            return record

    async def no_runtime(python: str, repository_root: str) -> dict:
        return {'sha256': None}

    reception = ReceptionJobs(real, config.native_python, Records(), compute_python=config.python, inputs=inputs,
                              runtime=no_runtime)
    out['reception/v1'] = reception._v1_identity({'record_id': record['id']}, record)['identity']
    for name, request in (('reception/v2', {'mode': 'single_source', 'record_id': record['id']}),
                          ('reception/v2/regions', {'mode': 'single_source', 'record_id': record['id'],
                                                    'region_definition': {'schema': 'x'}})):
        out[name] = asyncio.run(reception._v2_context(request))['identity']
    radius = RadiusCache(real, config.python, native_python=config.native_python)
    searches = {'radius/plain': {}, 'radius/prior': prior,
                **{f'radius/head/{name}': {'head_id': name} for name in heads[:2]}}
    if len(heads) > 1:
        searches['radius/joint'] = {'design_head_ids': heads[:2]}
    for name, request in searches.items():
        out[name] = radius.identity_for(request)[0]
    return {name: {'identity': identity} for name, identity in out.items()}


def identities_in(source: Path) -> dict[str, Pairs]:
    """Every member named ``identity`` that is an object, in the JSON file ``source`` or in every JSON file under
    the directory ``source``, by its place: the file and the path of the member."""
    found: dict[str, Pairs] = {}

    def walk(value, place: str) -> None:
        if isinstance(value, Pairs):
            for name, item in value:
                if name == 'identity' and isinstance(item, Pairs):
                    found[f'{place}.identity'] = item
                walk(item, f'{place}.{name}')
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f'{place}[{index}]')

    files = [source] if source.is_file() else sorted(path for path in source.rglob('*.json'))
    for path in files:
        walk(json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=Pairs),
             '' if source.is_file() else path.relative_to(source).as_posix())
    return found


class Root:
    """What the comparison reads of the root: the published content digest of each package (``data/packages.json``),
    the files of a package by the catalog's rule, and the digest a file has, read once."""

    def __init__(self, root: Path):
        sys.path.insert(0, str(PACKAGE_TREE))
        from eeglayoutlab.data import catalog

        self.root, self.catalog = root, catalog
        index = json.loads((root / 'data/packages.json').read_text(encoding='utf-8'))
        self.published = {item['name']: item['content_sha256'] for item in index['packages']}
        self._files: dict[str, frozenset] = {}
        self._digests: dict[str, str] = {}

    def files(self, package: str) -> frozenset:
        if package not in self._files:
            self._files[package] = frozenset(self.catalog.package_files(self.root, package))
        return self._files[package]

    def digest(self, path: str) -> str:
        if path not in self._digests:
            sha = hashlib.sha256()
            with open(self.root / path, 'rb') as stream:
                for chunk in iter(lambda: stream.read(1 << 22), b''):
                    sha.update(chunk)
            self._digests[path] = sha.hexdigest()
        return self._digests[path]


def compare_identity(before: Pairs, after: Pairs, root: Root, counts: dict[str, int]) -> list[str]:
    """What breaks the rule of the slice between an identity before and the same identity after (the module's
    text); empty when nothing does."""
    problems: list[str] = []
    data: dict[str, str] = {}

    def named(value, place: str) -> None:
        # Every ``data`` member of the identity after: its own, or that of the identity it holds (signal
        # simulation's version 2 names its data through the evaluation's identity, its ``forward``).
        if isinstance(value, Pairs):
            for name, item in value:
                if name == 'data' and isinstance(item, Pairs):
                    if [key for key, _ in item] != sorted(key for key, _ in item):
                        problems.append(f'{place}.data is not sorted by name')
                    for package, digest in item:
                        if root.published.get(package) != digest:
                            problems.append(f'{place}.data.{package} is {digest}, the index publishes '
                                            f'{root.published.get(package)}')
                    data.update(item)
                    counts['packages'] = counts.get('packages', 0) + len(item)
                else:
                    named(item, f'{place}.{name}')

    named(after, '')
    if not data:
        return ['no data member']

    def rows(then: Pairs, now, place: str) -> None:
        if not isinstance(now, Pairs):
            problems.append(f'{place} is no longer an object')
            return
        then_rows, now_rows = dict(then), dict(now)
        for path in now_rows:
            if path not in then_rows:
                problems.append(f'{place}: a new row {path}')
        stay = [path for path in then_rows if path in now_rows]
        if [path for path in now_rows if path in then_rows] != stay:
            problems.append(f'{place}: the rows that stay are in another order')
        for path in stay:
            if then_rows[path] != now_rows[path]:
                problems.append(f'{place}: {path} has another digest')
        counts['stayed'] = counts.get('stayed', 0) + len(stay)
        for path in then_rows:
            if path in now_rows:
                continue
            counts['left'] = counts.get('left', 0) + 1
            owners = [name for name in data if path in root.files(name)]
            if not owners:
                problems.append(f'{place}: {path} left and is a file of no package of data ({list(data)})')
            elif root.digest(path) != then_rows[path]:
                problems.append(f'{place}: {path} left with a digest that is not its file\'s')

    def walk(then, now, place: str) -> None:
        if isinstance(then, Pairs) and isinstance(now, Pairs):
            before_names = [name for name, _ in then]
            now_names = [name for name, _ in now if name != 'data' or 'data' in before_names]
            if before_names != now_names:
                problems.append(f'{place}: members {[name for name, _ in then]} became {now_names}')
                return
            later = dict(now)
            for name, item in then:
                if IGNORE_CODE and name == 'code':
                    continue
                if name in ROWS and isinstance(item, Pairs) and all(isinstance(value, str) for _, value in item):
                    rows(item, later[name], f'{place}.{name}')
                else:
                    walk(item, later[name], f'{place}.{name}')
        elif isinstance(then, list) and isinstance(now, list) and len(then) == len(now):
            for index, (a, b) in enumerate(zip(then, now)):
                walk(a, b, f'{place}[{index}]')
        elif then != now or type(then) is not type(now):
            problems.append(f'{place}: {then!r} became {now!r}')

    walk(before, after, '')
    return problems


def compare_resources(before: Pairs, after: Pairs, root: Path, counts: dict[str, int]) -> list[str]:
    """What breaks the rule of slice 13, step 3 between an identity before and the same identity after (the
    module's text); empty when nothing does."""
    sys.path.insert(0, str(PACKAGE_TREE))
    from eeglayoutlab.adapters import resources

    problems: list[str] = []
    source = root / 'src'

    def file_digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def module_file(module: str) -> Path:
        base = source / module.replace('.', '/')
        return base / '__init__.py' if (base / '__init__.py').is_file() else base.with_suffix('.py')

    def walk(then, now, place: str) -> None:
        if isinstance(then, Pairs) and isinstance(now, Pairs):
            before_members, after_members = dict(then), dict(now)
            moved: dict[str, str] = {}
            kept: dict[str, list] = {}
            for name in ('digests', 'inputs', 'region_files'):
                rows = before_members.get(name)
                if isinstance(rows, Pairs) and all(isinstance(value, str) for _, value in rows):
                    kept[name] = [(path, digest) for path, digest in rows if path not in resources.NAMES]
                    moved.update((path, digest) for path, digest in rows if path in resources.NAMES)
            expected = [name for name, _ in then
                        if not (name in ('inputs', 'region_files') and name in kept and not kept[name])]
            if [name for name, _ in now] != expected:
                problems.append(f'{place}: members {[name for name, _ in then]} became {[name for name, _ in now]}')
                return
            for name, rows in kept.items():
                if name in after_members and [tuple(pair) for pair in after_members[name]] != rows:
                    problems.append(f'{place}.{name}: the rows that stay are not those that are no resource')
                counts['left'] = counts.get('left', 0) + len(dict(then)[name]) - len(rows)
            code = after_members.get('code')
            if moved and not isinstance(code, Pairs):
                problems.append(f'{place}: rows left and there is no code beside them')
            for path, digest in moved.items():
                if path == UNREAD:
                    if isinstance(code, Pairs) and any(name.endswith(path) for name, _ in code):
                        problems.append(f'{place}: {path} entered the code')
                    continue
                if dict(code or []).get(f'{resources.DIRECTORY}/{path}') != digest:
                    problems.append(f'{place}: {path} left the rows and is not in the code with its digest')
            for name, item in then:
                if name not in after_members:
                    continue
                if name == 'code' and isinstance(item, Pairs):
                    before_modules = [module for module, _ in item]
                    now_code = list(after_members[name])
                    modules = [module for module, _ in now_code if '/' not in module]
                    named = [module for module, _ in now_code if '/' in module]
                    if modules != before_modules or [module for module, _ in now_code] != [*modules, *named]:
                        problems.append(f'{place}.code: other modules, or the resources not after them')
                    for module, digest in now_code:
                        if '/' in module:
                            relative = module[len(resources.DIRECTORY) + 1:]
                            if not module.startswith(f'{resources.DIRECTORY}/') or relative not in resources.NAMES:
                                problems.append(f'{place}.code: {module} is no resource')
                            elif file_digest(source / module) != digest:
                                problems.append(f'{place}.code: {module} is not the digest of its file')
                            counts['resources'] = counts.get('resources', 0) + 1
                        elif file_digest(module_file(module)) != digest:
                            problems.append(f'{place}.code: {module} is not the digest of its file')
                    if named != sorted(named):
                        problems.append(f'{place}.code: the resources are not sorted')
                elif name not in kept:
                    walk(item, after_members[name], f'{place}.{name}')
        elif isinstance(then, list) and isinstance(now, list) and len(then) == len(now):
            for index, (a, b) in enumerate(zip(then, now)):
                walk(a, b, f'{place}[{index}]')
        elif then != now or type(then) is not type(now):
            problems.append(f'{place}: {then!r} became {now!r}')

    walk(before, after, '')
    return problems


# ``--rule slice14``: the version of each kind before, and its version of 1.0.
SLICE14 = {'design-evaluation-cache/1': 'design-evaluation-cache/2',
           'electrode-editor-cache/1': 'electrode-editor-cache/2',
           'local-radius-queue/1': 'local-radius-queue/2',
           'source-reception-cache/1': 'source-reception-v1-cache/2',
           'source-reception-cache/2': 'source-reception-v2-cache/2',
           'reception-exact-forward/2': 'reception-exact-forward/3'}
FORWARD_KEY = 'provider_version'  # the first member of a native forward field's key, which keeps its name
LEFT_EMPTY = ('digests', 'inputs', 'region_files')  # members that left, each empty before
LEFT_ANY = {'source-reception-cache/2': ('numerical_runtime_sha256',),  # members that left whatever they held
            'reception-exact-forward/2': ('python', 'numpy', 'scipy')}


def _same_json(a, b) -> bool:
    """Equal as JSON texts: members in the same order, numbers of the same type and value."""
    return json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)


def compare_slice14(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of slice 14, step 1 between an identity before and the same identity after (the
    module's text); empty when nothing does. ``counts['edited']`` collects the modules whose digest moved, each
    checked to be the digest of its file now."""
    sys.path.insert(0, str(PACKAGE_TREE))
    from eeglayoutlab.adapters import resources
    from eeglayoutlab.workers import closure

    source = Path(resources.code_tree(str(root)))
    problems: list[str] = []

    def named(worker: str) -> set:
        return {*closure.modules(worker, source),
                *(f'{closure.RESOURCES_DIRECTORY}/{name}' for name in closure.resources(worker, source))}

    # What version 2's code held of the runtime inspector's closure alone.
    inspector = named('inspect_reception_runtime_snapshot') - named('run_source_reception_v2')

    def file_digest(name: str) -> str | None:
        if '/' in name:
            path = source / name
        else:
            package, plain = closure.module_path(name)
            path = source / package if (source / package).is_file() else source / plain
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None

    def code(then, now, place: str, without: set) -> None:
        if not isinstance(then, Pairs) or not isinstance(now, Pairs):
            problems.append(f'{place} is not an object before and after')
            return
        left = [name for name, _ in then if name in without]
        if set(left) != without:
            problems.append(f'{place}: the inspector\'s {sorted(without - set(left))} were not there before')
        expected = [name for name, _ in then if name not in without]
        names = [name for name, _ in now]
        if names != expected:
            problems.append(f'{place}: other names or another order; missing {sorted(set(expected) - set(names))}, '
                            f'added {sorted(set(names) - set(expected))}')
            return
        counts['left modules'] = counts.get('left modules', 0) + len(left)
        earlier = dict(then)
        for name, digest in now:
            if digest == earlier[name]:
                continue
            if file_digest(name) != digest:
                problems.append(f'{place}: {name} has another digest, and not that of its file in {source}')
            else:
                counts.setdefault('edited', set()).add(name)

    def identity(then, now, place: str) -> None:
        if not isinstance(then, Pairs) or not isinstance(now, Pairs) or not then:
            problems.append(f'{place} is not an identity before and after')
            return
        member, version = then[0]
        forward_key = member == FORWARD_KEY
        if member not in ('schema', 'version', FORWARD_KEY) or version not in SLICE14:
            problems.append(f'{place}: {member} {version!r} is no version of before slice 14')
            return
        first = (FORWARD_KEY if forward_key else 'schema', SLICE14[version])
        if not now or tuple(now[0]) != first:
            problems.append(f'{place}: {member} {version!r} became {tuple(now[0]) if now else None}, not {first}')
        anything = LEFT_ANY.get(version, ())
        leaving = []
        for name, item in then[1:]:
            if name in LEFT_EMPTY:
                if not (isinstance(item, Pairs) and not item):
                    problems.append(f'{place}.{name} left and was not empty')
                leaving.append(name)
            elif name in anything:
                leaving.append(name)
        expected = [first[0], *(name for name, _ in then[1:] if name not in leaving)]
        if [name for name, _ in now] != expected:
            problems.append(f'{place}: members {[name for name, _ in then]} became {[name for name, _ in now]}, '
                            f'not {expected}')
            return
        for name in leaving:
            counts[name] = counts.get(name, 0) + 1
        later = dict(now)
        for name, item in then[1:]:
            if name in leaving:
                continue
            if name in ('code', 'code_sha256'):
                code(item, later[name], f'{place}.{name}',
                     inspector if version == 'source-reception-cache/2' else set())
            elif name == 'forward' and version == 'source-reception-cache/2':
                identity(item, later[name], f'{place}.forward')
            elif name in ('head', 'shared_heads'):
                kept = [(key, value) for key, value in item if key != 'digests'] if isinstance(item, Pairs) else item
                if (not isinstance(item, Pairs) or [key for key, _ in item] != ['schema', 'digests']
                        or dict(item)['digests'] != Pairs()):
                    problems.append(f'{place}.{name} was not {{schema, digests: {{}}}}')
                elif not _same_json(kept, later[name]):
                    problems.append(f'{place}.{name}: {kept!r} became {later[name]!r}')
                else:
                    counts['digests'] = counts.get('digests', 0) + 1
            elif not _same_json(item, later[name]):
                problems.append(f'{place}.{name} is not equal')

    identity(before, after, '')
    return problems


# ``--rule dispatch``: the module whose file plan 0006, slice 4 edits, and what each identity is, by the workers whose
# closures its ``code`` names (the first that it names, in this order).
DISPATCH_MODULE = 'eeglayoutlab.workflows.design_evaluation'
DISPATCH_KINDS = (('run_shared_radius_compute', 'joint'), ('run_head_radius_compute', 'head'),
                  ('personal_head_evaluation', 'personal'), ('electrode_editor', 'editor'),
                  ('run_source_reception_v2', 'v2'), ('run_source_reception', 'v1'),
                  ('run_local_radius_compute', 'radius'), ('design_evaluation', 'design'))


def compare_dispatch(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0006, slice 4 between an identity before and the same identity after (the
    module's text); empty when nothing does. ``counts['moved']`` and ``counts['equal']`` count the identities by
    kind, ``counts['holders']`` holds the workers whose recorded closure holds ``DISPATCH_MODULE``."""
    sys.path.insert(0, str(PACKAGE_TREE))
    from eeglayoutlab.adapters import resources
    from eeglayoutlab.workers import closure

    source = Path(resources.code_tree(str(root)))
    if 'workers' not in counts:
        counts['workers'] = {name: frozenset(closure.files(name, source)) for name in closure.workers(source)}
        counts['holders'] = {name for name in counts['workers'] if DISPATCH_MODULE in closure.modules(name, source)}
        package, plain = closure.module_path(DISPATCH_MODULE)
        path = source / package if (source / package).is_file() else source / plain
        counts['digest'] = hashlib.sha256(path.read_bytes()).hexdigest()
    workers, holders, digest = counts['workers'], counts['holders'], counts['digest']
    problems: list[str] = []
    moved: list[str] = []

    def code(then, now, place: str) -> str | None:
        """Checks a ``code`` (a native key's ``code_sha256``); the kind of the identity whose code it is."""
        if not isinstance(then, Pairs) or not isinstance(now, Pairs):
            problems.append(f'{place} is not an object before and after')
            return None
        names = [name for name, _ in then]
        if [name for name, _ in now] != names:
            problems.append(f'{place}: other names or another order')
            return None
        # The workers it is the code of: those it names, whose recorded closures together are its names.
        named = [name for name in workers if f'{closure.WORKERS}.{name}' in names]
        if not named or frozenset().union(*(workers[name] for name in named)) != frozenset(names):
            problems.append(f'{place} is not the recorded closures of the workers it names, {named}')
        holds, earlier = DISPATCH_MODULE in names, dict(then)
        if named and holds != any(name in holders for name in named):
            problems.append(f'{place}: holds {DISPATCH_MODULE} {holds}, the closures of {named} '
                            f'{not holds} (closures.json)')
        for name, value in now:
            if name != DISPATCH_MODULE:
                if value != earlier[name]:
                    problems.append(f'{place}: {name} moved; only {DISPATCH_MODULE} may')
            elif value != digest:
                problems.append(f'{place}: {name} is not the digest of its file in {source}'
                                + (' (it kept the one it had)' if value == earlier[name] else ''))
            elif earlier[name] == digest:
                problems.append(f'{place}: {name} had the digest of its file now before: the file did not change')
            else:
                moved.append(place)
        return next((kind for name, kind in DISPATCH_KINDS if name in named), None)

    def identity(then, now, place: str) -> str | None:
        if not isinstance(then, Pairs) or not isinstance(now, Pairs) or not then:
            problems.append(f'{place} is not an identity before and after')
            return None
        if [name for name, _ in now] != [name for name, _ in then] or tuple(now[0]) != tuple(then[0]):
            problems.append(f'{place}: members {[name for name, _ in then]} {then[0][1]!r} became '
                            f'{[name for name, _ in now]} {now[0][1]!r}')
            return None
        native, kind, later = then[0][0] == FORWARD_KEY, None, dict(now)
        for name, item in then[1:]:
            if name == ('code_sha256' if native else 'code'):
                found = code(item, later[name], f'{place}.{name}')
                kind = 'native' if native else found
            elif name == 'forward' and isinstance(item, Pairs) and item and item[0][0] == 'schema':
                identity(item, later[name], f'{place}.forward')
            elif not _same_json(item, later[name]):
                problems.append(f'{place}.{name} is not equal')
        return kind

    kind = identity(before, after, '') or 'unknown'
    if not problems:
        tally = counts.setdefault('moved' if moved else 'equal', {})
        tally[kind] = tally.get(kind, 0) + 1
    return problems


# ``--rule probe``: the modules held by a closure whose files plan 0006, slice 5 edits (the workers whose closures hold
# them are read from closures.json: the probe's alone).
PROBE_MODULES = ('eeglayoutlab.adapters.extensions',)
# ``--rule readers``: the modules held by a closure whose files plan 0006, slice 6 edits: the provider of signal
# simulation's exact forward fields, which reads ``design-evaluation/3`` (G9). The workers whose closures hold it are
# read from closures.json.
READERS_MODULES = ('eeglayoutlab.forward.reception_forward_provider',)
# ``--rule noise``: the modules held by a closure whose files plan 0006, slice 7 edits (the evaluation's workflow and
# worker, and the search's request rules, which refuse a noise plugin by name), and those it adds to a closure (the
# worker of the evaluation imports the plugins' interface and the runner of plugins, with what they import). The
# workers whose closures hold them are read from closures.json.
NOISE_MODULES = ('eeglayoutlab.workers.design_evaluation', 'eeglayoutlab.workflows.design_evaluation',
                 'eeglayoutlab.workflows.local_radius_compute')
NOISE_ADDED = ('eeglayoutlab.adapters.extensions', 'eeglayoutlab.adapters.extensions.identity',
               'eeglayoutlab.adapters.extensions.installed', 'eeglayoutlab.adapters.extensions.loader',
               'eeglayoutlab.adapters.extensions.resolver', 'eeglayoutlab.adapters.extensions.running',
               'eeglayoutlab.adapters.import_reading', 'eeglayoutlab.plugins')
# ``--rule metrics``: the modules held by a closure whose files plan 0006, slice 8 edits (the evaluation's workflow,
# which computes the metrics, and the runner of plugins, which constructs and calls them); it adds none. The workers
# whose closures hold them are read from closures.json.
METRICS_MODULES = ('eeglayoutlab.workflows.design_evaluation', 'eeglayoutlab.adapters.extensions.running')
# ``--rule formats``: the modules held by an existing worker's closure whose files plan 0006, slice 10 edits: none (its
# new modules enter only the new ``coordinate_format`` worker's closure, which no identity names).
FORMATS_MODULES: tuple = ()
# ``--rule round``: the modules held by a closure whose files the adversarial round on 0.5.0 edits (the runner of
# plugins and the plugins' interface); it adds none.
ROUND_MODULES = ('eeglayoutlab.adapters.extensions.running', 'eeglayoutlab.plugins')
# ``--rule transition``: the union of the rules of plan 0006, slices 4 to 12 (slice 13): the modules held by a
# closure before the plan whose files the slices edit, and the modules they add to a closure.
TRANSITION_MODULES = (*READERS_MODULES, *NOISE_MODULES)
TRANSITION_ADDED = NOISE_ADDED
# ``--rule one-zero``: the modules held by a closure whose files plan 0007, slice 5 edits (the plugins' interface, whose
# version becomes 1.0.0); it adds none (plan 0007, Q4).
ONE_ZERO_MODULES = ('eeglayoutlab.plugins',)


def compare_probe(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0006, slice 5 between an identity before and the same identity after (the
    module's text); empty when nothing does. ``counts['moved']`` and ``counts['equal']`` count the identities by
    kind, ``counts['holders']`` maps each module of ``PROBE_MODULES`` to the workers whose recorded closure holds
    it."""
    return compare_held(before, after, root, counts, PROBE_MODULES, must_move=False)


def compare_readers(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0006, slice 6 between an identity before and the same identity after (the
    module's text); empty when nothing does: ``compare_held`` with ``READERS_MODULES``, each of which moved, to the
    digest of its file now, in every identity that holds it."""
    return compare_held(before, after, root, counts, READERS_MODULES, must_move=True)


def compare_noise(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0006, slice 7 between an identity before and the same identity after (the
    module's text); empty when nothing does: ``compare_held`` with ``NOISE_MODULES``, each of which moved, to the
    digest of its file now, in every identity that holds it, and ``NOISE_ADDED``, each of which is added, with the
    digest of its file now, to exactly the identities whose workers' recorded closures hold it."""
    return compare_held(before, after, root, counts, NOISE_MODULES, must_move=True, added=NOISE_ADDED)


def compare_metrics(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0006, slice 8 between an identity before and the same identity after (the
    module's text); empty when nothing does: ``compare_held`` with ``METRICS_MODULES``, each of which moved, to the
    digest of its file now, in every identity that holds it; nothing is added."""
    return compare_held(before, after, root, counts, METRICS_MODULES, must_move=True)


def compare_formats(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0006, slice 10 between an identity before and the same identity after (the
    module's text); empty when nothing does: ``compare_held`` with ``FORMATS_MODULES`` (none), so every member is
    equal, at any depth, and each ``code`` is the recorded closures of the workers it names."""
    return compare_held(before, after, root, counts, FORMATS_MODULES, must_move=False)


def compare_round(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0006's adversarial round on 0.5.0 between an identity before and the same identity
    after (the module's text); empty when nothing does: ``compare_held`` with ``ROUND_MODULES``, each of which moved,
    to the digest of its file now, in every identity that holds it; nothing is added."""
    return compare_held(before, after, root, counts, ROUND_MODULES, must_move=True)


def compare_transition(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0006, slice 13 between an identity before the plan (or one of its slices) and
    the same identity after (the module's text); empty when nothing does: ``compare_held`` with
    ``TRANSITION_MODULES``, each of which moved, to the digest of its file now, in every identity that holds it, and
    ``TRANSITION_ADDED``, each of which is added, with the digest of its file now, to exactly the identities whose
    workers' recorded closures hold it."""
    return compare_held(before, after, root, counts, TRANSITION_MODULES, must_move=True, added=TRANSITION_ADDED)


def compare_one_zero(before: Pairs, after: Pairs, root: Path, counts: dict) -> list[str]:
    """What breaks the rule of plan 0007, slice 5 between an identity of 0.5.0 and the same identity of 1.0.0 (the
    module's text); empty when nothing does: ``compare_held`` with ``ONE_ZERO_MODULES``, each of which moved, to the
    digest of its file now, in every identity that holds it; nothing is added."""
    return compare_held(before, after, root, counts, ONE_ZERO_MODULES, must_move=True)


def compare_held(before: Pairs, after: Pairs, root: Path, counts: dict, modules: tuple,
                 must_move: bool, added: tuple = ()) -> list[str]:
    """What breaks a rule of edited modules held by closures between an identity before and after: a ``code`` (a
    native key's ``code_sha256``) names the recorded closures of the workers it names, holds a module of ``modules``
    exactly when one of those closures does, and may move only such a module's entry, to the digest of its file in
    the code tree of the root (``must_move``: it moved there, its file having changed); every other member is equal,
    at any depth. A module of ``added`` was in no ``code`` before and is in a ``code`` after exactly when one of the
    closures of its workers holds it, with the digest of its file now; nothing else is added and nothing leaves.
    ``counts['moved']`` and ``counts['equal']`` count the identities by kind, ``counts['holders']`` maps each module
    to the workers whose recorded closure holds it."""
    sys.path.insert(0, str(PACKAGE_TREE))
    from eeglayoutlab.adapters import resources
    from eeglayoutlab.workers import closure

    source = Path(resources.code_tree(str(root)))
    if 'workers' not in counts:
        counts['workers'] = {name: frozenset(closure.files(name, source)) for name in closure.workers(source)}
        counts['holders'] = {module: {name for name in counts['workers'] if module in closure.modules(name, source)}
                             for module in (*modules, *added)}
        counts['digests'] = {}
        for module in (*modules, *added):
            package, plain = closure.module_path(module)
            path = source / package if (source / package).is_file() else source / plain
            counts['digests'][module] = hashlib.sha256(path.read_bytes()).hexdigest()
    workers, holders, digests = counts['workers'], counts['holders'], counts['digests']
    problems: list[str] = []
    moved: list[str] = []

    def code(then, now, place: str) -> str | None:
        """Checks a ``code`` (a native key's ``code_sha256``); the kind of the identity whose code it is."""
        if not isinstance(then, Pairs) or not isinstance(now, Pairs):
            problems.append(f'{place} is not an object before and after')
            return None
        names = [name for name, _ in now]
        earlier = dict(then)
        if [name for name in names if name in earlier or name not in added] != [name for name, _ in then]:
            problems.append(f'{place}: other names or another order')
            return None
        named = [name for name in workers if f'{closure.WORKERS}.{name}' in names]
        if not named or frozenset().union(*(workers[name] for name in named)) != frozenset(names):
            problems.append(f'{place} is not the recorded closures of the workers it names, {named}')
        for module in (*modules, *added):
            holds = module in names
            if named and holds != any(name in holders[module] for name in named):
                problems.append(f'{place}: holds {module} {holds}, the closures of {named} {not holds} '
                                '(closures.json)')
        for name, value in now:
            if name in added and name not in earlier:
                if value != digests[name]:
                    problems.append(f'{place}: {name} was added without the digest of its file in {source}')
                else:
                    moved.append(place)
            elif name in added:
                problems.append(f'{place}: {name} was there before; it is added by this slice')
            elif name not in modules:
                if value != earlier[name]:
                    problems.append(f'{place}: {name} moved; only {", ".join(modules)} may')
            elif value != digests[name]:
                problems.append(f'{place}: {name} is not the digest of its file in {source}'
                                + (' (it kept the one it had)' if value == earlier[name] else ''))
            elif earlier[name] != digests[name]:
                moved.append(place)
            elif must_move:
                problems.append(f'{place}: {name} had the digest of its file now before: the file did not change')
        return next((kind for name, kind in DISPATCH_KINDS if name in named), None)

    def identity(then, now, place: str) -> str | None:
        if not isinstance(then, Pairs) or not isinstance(now, Pairs) or not then:
            problems.append(f'{place} is not an identity before and after')
            return None
        if [name for name, _ in now] != [name for name, _ in then] or tuple(now[0]) != tuple(then[0]):
            problems.append(f'{place}: members {[name for name, _ in then]} {then[0][1]!r} became '
                            f'{[name for name, _ in now]} {now[0][1]!r}')
            return None
        native, kind, later = then[0][0] == FORWARD_KEY, None, dict(now)
        for name, item in then[1:]:
            if name == ('code_sha256' if native else 'code'):
                found = code(item, later[name], f'{place}.{name}')
                kind = 'native' if native else found
            elif name == 'forward' and isinstance(item, Pairs) and item and item[0][0] == 'schema':
                identity(item, later[name], f'{place}.forward')
            elif not _same_json(item, later[name]):
                problems.append(f'{place}.{name} is not equal')
        return kind

    kind = identity(before, after, '') or 'unknown'
    if not problems:
        tally = counts.setdefault('moved' if moved else 'equal', {})
        tally[kind] = tally.get(kind, 0) + 1
    return problems


def compare_identities(before: Path, after: Path, root: Path) -> int:
    then, now = identities_in(before), identities_in(after)
    reader = None if RULE in ('slice14', 'dispatch', 'probe', 'readers', 'noise', 'metrics', 'formats',
                              'transition', 'round', 'one-zero') else Root(root)
    counts, failed, followed = {}, 0, 0
    for place in sorted(set(then) | set(now)):
        if place not in then or place not in now:
            print(f'{place}: only {"before" if place in then else "after"}')
            failed += 1
            continue
        problems = (compare_resources(then[place], now[place], root, counts) if RULE == 'resources'
                    else compare_slice14(then[place], now[place], root, counts) if RULE == 'slice14'
                    else compare_dispatch(then[place], now[place], root, counts) if RULE == 'dispatch'
                    else compare_probe(then[place], now[place], root, counts) if RULE == 'probe'
                    else compare_readers(then[place], now[place], root, counts) if RULE == 'readers'
                    else compare_noise(then[place], now[place], root, counts) if RULE == 'noise'
                    else compare_metrics(then[place], now[place], root, counts) if RULE == 'metrics'
                    else compare_formats(then[place], now[place], root, counts) if RULE == 'formats'
                    else compare_transition(then[place], now[place], root, counts) if RULE == 'transition'
                    else compare_round(then[place], now[place], root, counts) if RULE == 'round'
                    else compare_one_zero(then[place], now[place], root, counts) if RULE == 'one-zero'
                    else compare_identity(then[place], now[place], reader, counts))
        if problems:
            failed += 1
            print(f'{place}:')
            for problem in problems[:12]:
                print(f'  {problem}')
        else:
            followed += 1
    if RULE == 'resources':
        print(f'{len(then)} identities before, {len(now)} after, {failed} that break the rule; over all of them '
              f'{counts.get("left", 0)} rows left, {counts.get("resources", 0)} resources named in code')
    elif RULE == 'slice14':
        left = ', '.join(f'{name} {counts[name]}' for name in (*LEFT_EMPTY, 'numerical_runtime_sha256', 'python',
                                                              'numpy', 'scipy', 'left modules') if counts.get(name))
        print(f'{len(then)} identities before, {len(now)} after: {followed} followed the rule of slice 14, {failed} '
              f'did not (listed above); what left over all of them: {left or "nothing"}')
        print(f'modules whose digest moved, each to that of its file now: {sorted(counts.get("edited", ())) or "none"}')
    elif RULE == 'dispatch':
        def tally(name: str) -> str:
            return ', '.join(f'{kind} {count}' for kind, count in sorted(counts.get(name, {}).items())) or 'none'
        print(f'{len(then)} identities before, {len(now)} after: {followed} followed the rule of plan 0006, slice 4, '
              f'{failed} did not (listed above)')
        print(f'workers whose closure holds {DISPATCH_MODULE} (closures.json): '
              f'{sorted(counts.get("holders", ())) or "none"}')
        print(f'measured, {DISPATCH_MODULE} moved to the digest of its file now: {tally("moved")}; '
              f'equal throughout: {tally("equal")}')
    elif RULE in ('probe', 'readers', 'noise', 'metrics', 'formats', 'transition', 'round', 'one-zero'):
        def tally(name: str) -> str:
            return ', '.join(f'{kind} {count}' for kind, count in sorted(counts.get(name, {}).items())) or 'none'
        slice_, modules = {'probe': ('slice 5', PROBE_MODULES), 'readers': ('slice 6', READERS_MODULES),
                           'noise': ('slice 7', NOISE_MODULES + NOISE_ADDED),
                           'metrics': ('slice 8', METRICS_MODULES), 'formats': ('slice 10', FORMATS_MODULES),
                           'transition': ('slices 4 to 13', TRANSITION_MODULES + TRANSITION_ADDED),
                           'round': ('the adversarial round on 0.5.0', ROUND_MODULES),
                           'one-zero': ('plan 0007, slice 5 (0.5.0 to 1.0.0)', ONE_ZERO_MODULES)}[RULE]
        plan = '' if RULE == 'one-zero' else 'plan 0006, '
        print(f'{len(then)} identities before, {len(now)} after: {followed} followed the rule of {plan}'
              f'{slice_}, {failed} did not (listed above)')
        for module, holding in sorted(counts.get('holders', {}).items()):
            print(f'workers whose closure holds {module} (closures.json): {sorted(holding) or "none"}')
        print(f'measured, a module of {", ".join(modules) or "none"} moved to (or was added with) the digest of its '
              f'file now: {tally("moved")}; equal throughout: {tally("equal")}')
    else:
        print(f'{len(then)} identities before, {len(now)} after, {failed} that break the rule; over all of them '
              f'{counts.get("left", 0)} rows left, {counts.get("stayed", 0)} stayed, {counts.get("packages", 0)} '
              f'packages named')
    return 1 if failed or not then else 0


def main(argv: list[str]) -> int:
    global WITHOUT_IDENTITIES
    if len(argv) == 5 and argv[0] == 'capture' and argv[1] == '--root' and argv[3] == '--work':
        return capture(Path(argv[2]), Path(argv[4]))
    if len(argv) in (3, 4) and argv[0] == 'text' and argv[3:] in ([], ['--without-identities']):
        WITHOUT_IDENTITIES = len(argv) == 4
        print(write_text(Path(argv[1]), Path(argv[2])))
        return 0
    if len(argv) == 3 and argv[0] == 'identities':
        found = identities(Path(argv[1]).resolve())
        Path(argv[2]).write_text(json.dumps(found, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        print(f'{len(found)} identities: {" ".join(found)}')
        return 0
    if len(argv) in (5, 6, 7) and argv[0] == 'compare-identities' and argv[3] == '--root' and argv[5:] in (
            [], ['--ignore-code'], ['--rule', 'resources'], ['--rule', 'slice14'], ['--rule', 'dispatch'],
            ['--rule', 'probe'], ['--rule', 'readers'], ['--rule', 'noise'], ['--rule', 'metrics'],
            ['--rule', 'formats'], ['--rule', 'transition'], ['--rule', 'round'], ['--rule', 'one-zero']):
        global IGNORE_CODE, RULE
        IGNORE_CODE = argv[5:] == ['--ignore-code']
        RULE = argv[6] if argv[5:6] == ['--rule'] else 'data'
        return compare_identities(Path(argv[1]), Path(argv[2]), Path(argv[4]).resolve())
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
