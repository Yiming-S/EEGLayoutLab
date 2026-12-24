"""What the requirement rows of a personal head build say about a missing SimNIBS runtime, by the form of the
installation (``jobs.personal_heads.Requirements``; the other rows are in ``test_personal_heads.py``)."""
from __future__ import annotations

import re
import sys
import time

from eeglayoutlab.cli import english
from eeglayoutlab.jobs import personal_heads as ph
from eeglayoutlab.jobs import runtime


def probes(**replace):
    values = {'platform': lambda: 'darwin', 'machine': lambda: 'arm64', 'rosetta': lambda: True,
              'memory': lambda: 64 * ph.GIB, 'disk_free': lambda path: 100 * ph.GIB,
              'runtime': lambda root, python: False, 'clock': time.monotonic}
    return ph.Probes(**{**values, **replace})


def runtime_row(tmp_path, **replace) -> dict:
    requirements = ph.Requirements(str(tmp_path / 'root'), sys.executable, str(tmp_path / 'workspace'),
                                   probes(**replace))
    return next(row for row in requirements.rows() if row['id'] == 'runtime')


def test_a_missing_runtime_names_the_setup_script_in_a_checkout_and_the_source_installation_when_installed(tmp_path):
    assert runtime_row(tmp_path, installed=lambda root: False) == {'id': 'runtime', 'ok': False, 'message': ph.R3}
    assert runtime_row(tmp_path, installed=lambda root: True) == {'id': 'runtime', 'ok': False, 'message': ph.R3B}
    # The installed application has no scripts/ to run: it is told which installation builds a head.
    assert 'scripts/setup_local.py' in ph.R3 and 'scripts/' not in ph.R3B and '源码安装' in ph.R3B

    def unasked(root: str) -> bool:
        raise AssertionError('the form matters only when the runtime is missing')

    assert runtime_row(tmp_path, runtime=lambda root, python: True, installed=unasked) == {'id': 'runtime', 'ok': True}


def test_the_form_is_the_one_doctor_and_the_data_status_report(tmp_path, monkeypatch):
    # These tests run from a checkout, where no root is the root of the installed form.
    assert runtime_row(tmp_path)['message'] == ph.R3
    asked = []
    monkeypatch.setattr(runtime, 'installed_form', lambda root: asked.append(root) or True)
    assert runtime_row(tmp_path)['message'] == ph.R3B and asked == [str(tmp_path / 'root')]


def test_both_messages_read_in_english_in_the_app_and_on_the_command_line():
    for text in (ph.R3, ph.R3B):
        translated = english.english(text)
        assert translated != text and not re.search('[\u3400-\u9fff]', translated), text
    assert 'needs the source installation' in english.english(ph.R3B)
