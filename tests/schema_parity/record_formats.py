"""Record what the Node host's request normalizers answer (phase 4 plan, slice 1).

    python tests/schema_parity/record_formats.py

runs ``generate.mjs --formats`` and writes its bytes, compressed, to ``formats.json.gz``: for each of the 11 request
formats, every generated variant with the host's outcome (parsed, accepted, the canonical text or the message).
``tests/schema_parity_support.py`` reads the file, so the comparison no longer runs the host. While the host is in
the repository a test generates the corpus again and compares (``test_the_recorded_formats_are_the_hosts``); the
host's normalizers are frozen, so the file changes only when a variant is added to ``formats/*.mjs``.
"""
from __future__ import annotations

import gzip
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RECORDED = HERE / 'formats.json.gz'


def generated() -> bytes:
    """The bytes ``generate.mjs --formats`` writes now."""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'formats.json'
        subprocess.run(['node', str(HERE / 'generate.mjs'), '--formats', str(path)], check=True, cwd=HERE.parents[1])
        return path.read_bytes()


def write(data: bytes, path: Path = RECORDED) -> None:
    """``data`` compressed with no name and no time in the header, so the same bytes give the same file."""
    with path.open('wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0, compresslevel=9) as out:
        out.write(data)


def recorded(path: Path = RECORDED) -> bytes:
    return gzip.decompress(path.read_bytes())


if __name__ == '__main__':
    write(generated())
    print(f'wrote {RECORDED} ({RECORDED.stat().st_size} bytes)', file=sys.stderr)
