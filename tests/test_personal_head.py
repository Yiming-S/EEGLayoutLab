"""The personal-head evaluation wrapper (plan 0005 slice 14): design_evaluation's ``head_space`` bound to a head
folder P outside the scientific root. The last test is native: it evaluates the k64 baseline's k8 design on a clone
of the scratch root's ixi002 package and table in a private folder and asks for the baseline's numbers bit for bit."""
from __future__ import annotations

import json
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.workflows import design_evaluation as de  # noqa: E402
from eeglayoutlab.forward import head_package as hp  # noqa: E402
from eeglayoutlab.workflows import personal_head as ph  # noqa: E402

PERSONAL = "personal-0123456789ab"
SCRATCH = ROOT / "artifacts/qa-k-channel-2026-11-28"  # the QA scratch root of plan 0005 (never the checkout's results)
CASE = "evaluate-k8-head-ixi002"


def personal_folder(base, name=PERSONAL):
    """A folder P with a (placeholder) package.json where the wrapper looks for it."""
    folder = base / name
    package = folder / "results/v2/heads" / name / "package.json"
    package.parent.mkdir(parents=True)
    package.write_text("{}")
    return folder


def test_bind_routes_head_space_to_the_folder_and_restores_it(monkeypatch, tmp_path):
    calls = []
    def original(root, head_id, *args, **kwargs):
        calls.append((root, head_id, args, kwargs))
        return "fields"
    monkeypatch.setattr(de, "head_space", original)
    folder = tmp_path / PERSONAL
    restore = ph.bind(folder)
    assert de.head_space is not original
    assert de.head_space(ROOT, PERSONAL, "points", "data", "progress", spacing_mm=3) == "fields"
    assert calls == [(folder, PERSONAL, ("points", "data", "progress"), {"spacing_mm": 3})]
    for other in ("ixi002", "personal-0123456789ac", f"{PERSONAL}/.."):
        with pytest.raises(ValueError) as refused:
            de.head_space(ROOT, other, "points", "data", "progress")
        assert str(refused.value) == ph.MISMATCH
    assert len(calls) == 1
    restore()
    assert de.head_space is original


def test_head_root_needs_a_personal_folder_holding_its_package(tmp_path):
    folder = tmp_path / PERSONAL
    for missing in (folder, tmp_path / "absent"):
        with pytest.raises(ValueError) as refused:
            ph.head_root(missing)
        assert str(refused.value) == ph.NOT_READY
    (folder / "results/v2/heads" / PERSONAL).mkdir(parents=True)
    with pytest.raises(ValueError, match=ph.NOT_READY):
        ph.head_root(folder)  # no package.json yet
    personal_folder(tmp_path / "ready")
    ready = tmp_path / "ready" / PERSONAL
    assert ph.head_root(ready) == Path(os.path.realpath(ready))
    link = tmp_path / "link"
    link.symlink_to(ready)
    assert ph.head_root(link) == Path(os.path.realpath(ready))  # the real folder's name counts
    for name in ("ixi002", "personal-0123456789AB", "personal-0123456789a", f"x{PERSONAL}"):
        with pytest.raises(ValueError, match=ph.NOT_READY):
            ph.head_root(personal_folder(tmp_path / "others", name))


@pytest.mark.parametrize("argv", [[], ["--head-root"], ["--head-root", "{absent}"], ["--head-root", "{ready}", "--x"],
                                  ["--help"], ["--head-root", "{unpublished}"]])
def test_a_bad_head_root_is_one_error_line(monkeypatch, tmp_path, capsys, argv):
    monkeypatch.setattr(de, "main", lambda: pytest.fail("no evaluation without a ready head folder"))
    personal_folder(tmp_path / "ready")
    (tmp_path / "unpublished" / PERSONAL).mkdir(parents=True)
    places = {"absent": tmp_path / "absent" / PERSONAL, "ready": tmp_path / "ready" / PERSONAL,
              "unpublished": tmp_path / "unpublished" / PERSONAL}
    original = de.head_space
    assert ph.main([value.format(**places) for value in argv]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    line = json.loads(lines[0])
    assert set(line) == {"type", "message"} and line["type"] == "error" and line["message"]
    assert de.head_space is original


def test_main_binds_the_folder_for_the_evaluation_only(monkeypatch, tmp_path):
    folder = personal_folder(tmp_path)
    original = de.head_space
    seen = []
    def evaluation(worker):
        # The result names this worker's code (phase 4, slice 14).
        seen.append((de.head_space is not original, worker))
        with pytest.raises(ValueError, match=ph.MISMATCH):
            de.head_space(ROOT, "ixi002", None, None, None)
        return 0
    monkeypatch.setattr(de, "main", evaluation)
    assert ph.main(["--head-root", str(folder)]) == 0
    assert seen == [(True, "personal_head_evaluation")] and de.head_space is original
    def failing(worker):
        raise RuntimeError("evaluation failed")
    monkeypatch.setattr(de, "main", failing)
    with pytest.raises(RuntimeError):
        ph.main(["--head-root", str(folder)])
    assert de.head_space is original


def test_the_worker_reports_a_missing_folder_as_one_line(tmp_path):
    process = subprocess.run([sys.executable, "-m", "eeglayoutlab.workers.personal_head_evaluation",
                              "--head-root", str(tmp_path / PERSONAL)], input="", capture_output=True, text=True,
                             env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(ROOT / "src")},
                             cwd=ROOT, timeout=120)
    assert process.returncode == 1
    assert [json.loads(line) for line in process.stdout.splitlines()] == [{"type": "error", "message": ph.NOT_READY}]


def test_personal_worker_returns_mapped_points_when_scoring_is_refused(monkeypatch, tmp_path, capsys):
    folder = personal_folder(tmp_path)
    positions = de.np.asarray([[4.0 * i, 0.0, 0.0] for i in range(8)])
    positions[-1, 0] = 25.75

    def refuse(*_args, **_kwargs):
        raise de.MappedLayoutRefusal('间距低于评分下限', PERSONAL, positions)

    monkeypatch.setattr(sys, 'stdin', StringIO('{}'))
    monkeypatch.setattr(de, 'evaluate', refuse)
    assert ph.main(['--head-root', str(folder)]) == 1
    assert json.loads(capsys.readouterr().out) == {
        'type': 'error', 'message': '间距低于评分下限',
        'mapped_geometry': {'head_id': PERSONAL, 'head_xyz_mm': positions.tolist()},
    }

def clone(source, target):
    """An APFS clone (``cp -c``) where the volume allows it, otherwise a copy."""
    if subprocess.run(["cp", "-c", "-R", str(source), str(target)], capture_output=True).returncode != 0:
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)


@pytest.mark.native_runtime
@pytest.mark.skipif(not (SCRATCH / "results/v2/heads/ixi002/table.json").is_file(),
                    reason="needs the QA scratch root's ixi002 package and table")
def test_evaluation_on_a_bound_folder_reproduces_the_published_head(monkeypatch, tmp_path):
    source = SCRATCH / "results/v2/heads/ixi002"
    pointer = json.loads((source / "table.json").read_text())
    folder = tmp_path / "ixi002"
    target = folder / "results/v2/heads/ixi002"
    (target / "table").mkdir(parents=True)
    for name in (*hp.FILES, "package.json", "table.json"):
        clone(source / name, target / name)
    clone(source / "table" / pointer["table_id"], target / "table" / pointer["table_id"])
    scores = json.loads((ROOT / "tests/regression/k64-baseline.json").read_text())["scores"]
    expected = scores[CASE]
    design = {"schema": "eeg-electrode-design/1", "coordinate_system": "ernie_native_mm", "unit": "mm",
              "name": "search-k8", "xyz_mm": expected["evaluated_xyz_mm"],
              "region_indices": scores["search-k8"]["region_indices"]}
    request = {"action": "evaluate", "design": design, "radius_mm": 6, "seed": 42, "head_id": "ixi002"}
    roots = []
    published = de.head_space
    monkeypatch.setattr(de, "head_space", lambda root, *args, **kwargs: roots.append(Path(root)) or published(root, *args, **kwargs))
    restore = ph.bind(folder)
    try:
        result = de.evaluate(request, root=SCRATCH)
    finally:
        restore()
    assert roots == [folder]
    assert result["nominal"] == expected["nominal"]
