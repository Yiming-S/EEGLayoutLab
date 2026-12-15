"""The coordinate-format worker (plan 0006, slice 10; design 0006, sections 2, 7 and 8): one reader's ``read(files)``
or one writer's ``write(design)`` of a coordinate-format plugin, in the interpreter that computes evaluations. The
service, the command line and the routes start it through ``jobs.launch`` (``jobs.formats``), with a time limit, one
process a conversion.

``--request FILE`` is the conversion, a JSON object written by the host (``eeglayoutlab-format-request/1``):
``half`` (``read`` or ``write``), ``id`` and ``options`` (canonical) of the plugin, and ``files`` (``[{name, text}]``,
the input's text as the host decoded it) for a reader or ``design`` (a checked ``eeg-electrode-design/1``) for a
writer. The plugin is the one the host selected, named in ``EEGLAYOUTLAB_EXTENSIONS`` and run with the checks of an
evaluation's plugins (``adapters.extensions.formats``, on ``running``): enablement and environment again, its identity
before the load and after its call, its declaration, the origins of the modules it imports. Without that variable it
loads nothing and refuses.

It answers with one JSON object and one newline on the descriptor ``--answer-fd`` names (``eeglayoutlab-format-
answer/1``): ``points`` (a reader's, as plain values) or ``files`` (a writer's ``[{name, text}]``), or ``error``
(``reason``, ``key``, ``message``: the host's public words, no text of the plugin's). Standard output (the descriptor
and ``sys.stdout``) is standard error's from before the plugin is imported, so nothing a plugin writes is an answer;
what it writes is local diagnostics. It then ends at once (``os._exit``), so no thread, exit handler or process of a
plugin holds it.
"""
import os
import sys

for _name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[_name] = '1'
sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
from typing import NoReturn, Optional, Sequence  # noqa: E402

import eeglayoutlab.plugins  # noqa: E402,F401 - the interface of plugins is code of this worker
from eeglayoutlab.adapters.extensions import formats, running  # noqa: E402

REQUEST_SCHEMA = 'eeglayoutlab-format-request/1'
ANSWER_SCHEMA = 'eeglayoutlab-format-answer/1'
HALVES = ('read', 'write')
_CHANNEL: Optional[int] = None


def _send(value: dict) -> None:
    """One line of JSON on the answer's descriptor."""
    data = (json.dumps({'schema': ANSWER_SCHEMA, **value}, allow_nan=False, ensure_ascii=False) + '\n').encode('utf-8')
    while data:
        data = data[os.write(_CHANNEL, data):]


def _request(path: str) -> dict:
    with open(path, encoding='utf-8') as stream:
        request = json.load(stream)
    if (not isinstance(request, dict) or request.get('schema') != REQUEST_SCHEMA or request.get('half') not in HALVES
            or not isinstance(request.get('id'), str) or not isinstance(request.get('options'), dict)):
        raise ValueError('not a conversion request')
    if request['half'] == 'read':
        files = request.get('files')
        if not isinstance(files, list) or not all(
                isinstance(item, dict) and isinstance(item.get('name'), str) and isinstance(item.get('text'), str)
                for item in files):
            raise ValueError('a reader needs files')
    elif not isinstance(request.get('design'), dict):
        raise ValueError('a writer needs a design')
    return request


def convert(request: dict, plugins: formats.Formats) -> dict:
    """The answer's members for ``request``, run by ``plugins`` (the format the host selected)."""
    item = {'id': request['id'], 'options': request['options']}
    if request['half'] == 'read':
        value = {'points': plugins.read(item, request['files'])}
    else:
        value = {'files': plugins.write(item, request['design'])}
    plugins.done()
    return value


def main(argv: Optional[Sequence[str]] = None) -> NoReturn:
    parser = argparse.ArgumentParser(prog='python -m eeglayoutlab.workers.coordinate_format',
                                     description="One conversion by a coordinate-format plugin.")
    parser.add_argument('--answer-fd', type=int, help='the descriptor to answer on (default: standard output)')
    parser.add_argument('--request', required=True)
    args = parser.parse_args(argv)
    global _CHANNEL
    channel = _CHANNEL = os.dup(1) if args.answer_fd is None else args.answer_fd
    os.set_inheritable(channel, False)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    status = 0
    try:
        text = os.environ.pop(running.ENVIRONMENT, None)
        if text is None:
            raise ValueError(f'{running.ENVIRONMENT} names no plugin')
        plugins = formats.Formats.from_payload(json.loads(text))
        _send(convert(_request(args.request), plugins))
    except running.PluginRunError as error:
        _send({'error': {'reason': error.reason, 'key': error.key, 'message': str(error)}})
    except (ValueError, OSError) as error:
        sys.stderr.write(f'coordinate_format: {type(error).__name__}: {error}\n')
        status = 1
    os.close(channel)
    try:
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    os._exit(status)  # no thread, exit handler or process of a plugin holds the process


if __name__ == '__main__':
    main()
