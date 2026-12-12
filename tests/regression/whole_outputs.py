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
"""
from __future__ import annotations

import hashlib
import json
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


def masked(name: str, path: str, item=None, keys: frozenset = frozenset()) -> bool:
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


def main(argv: list[str]) -> int:
    if len(argv) == 5 and argv[0] == 'capture' and argv[1] == '--root' and argv[3] == '--work':
        return capture(Path(argv[2]), Path(argv[4]))
    if len(argv) == 3 and argv[0] == 'text':
        print(write_text(Path(argv[1]), Path(argv[2])))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
