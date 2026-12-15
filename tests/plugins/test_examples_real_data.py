"""The example plugins on real data, against their records (plan 0006, slice 12; the data tier, ``data.yml``).

``data.yml`` installs the three examples into the table environment (``scripts/plugin_examples.py install``) and runs
this test with ``EEG_PLUGIN_EXAMPLES_PYTHON`` naming that interpreter, on the root where it composed the data
(``EEG_REPOSITORY_ROOT``, else this checkout). The test enables them in its own data directory and runs the three
groups (``plugin_examples.run``): a 16-electrode design placed at Ernie's cap positions, evaluated with the noise model
and with the metric, written with the format and read back, and the format's own cap read and registered onto Ernie,
each through the command line, the Python interface and the service, which must agree. Then each example's
``tests/expected-real-data.json`` (recorded on macOS arm64): the metric's outputs bit for bit where platform and
numpy are the recorded ones, elsewhere within a relative 1e-12; the host's numbers within 1e-6 everywhere; the design,
files and names exact (``plugin_examples.compare``). A Linux job compares within these unless a Linux record is added (G6).

Without the variable the test is skipped: the general ``data_bundle`` step runs before the examples are installed.
With it, examples that are not installed there, or not as their source in ``examples/plugins``, fail it.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

import plugin_examples

from .probe_support import ROOT

PYTHON = os.environ.get('EEG_PLUGIN_EXAMPLES_PYTHON')

pytestmark = [pytest.mark.data_bundle,
              pytest.mark.skipif(not PYTHON, reason='EEG_PLUGIN_EXAMPLES_PYTHON names the interpreter the data tier '
                                                    'installed the examples into')]


def test_the_examples_give_their_recorded_results_on_real_data(tmp_path):
    root = Path(os.environ.get('EEG_REPOSITORY_ROOT') or ROOT)
    assert (root / 'results/v2/current_multiregion_bank.json').is_file(), f'{root} holds no forward bank'
    python = plugin_examples._interpreter(PYTHON)
    # Installed, and installed from the source of examples/plugins: the version alone would let wheels of an older
    # source through (the review of slice 12, L6). plugin_examples.run checks it too.
    stale = plugin_examples.stale(python)
    assert stale == [], '\n'.join(stale)
    problems = plugin_examples.run(root, python, tmp_path / 'work')
    assert problems == [], '\n'.join(problems)
