"""Integrity of the shipped Ernie <-> MNI mapping (no data bundle or SimNIBS needed)."""

import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "webapp/public"
MAPPING = json.loads((PUBLIC / "data/ernie-mni-mapping.json").read_text())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# Later versions of the builder that build this very mapping: a rebuild gives the committed buffer byte for byte and
# the committed mapping but for the builder's digest and the identifier, which is the digest of the content. The
# mapping is not rebuilt for such a version, so that its identifier, which stored designs name, stays. A digest is
# added here only after that rebuild (the builder with --repository-root <a root with the Ernie data> and
# --output-dir <a scratch folder>, then the two files compared); any other change of the builder needs a new mapping.
SAME_MAPPING_BUILDERS = {
    "d9a59e4c677f196247c93aaf574867abb0677795c958f46c453ed3c2f6c4c6d5",  # phase 4, slice 7: three import lines
    # Phase 4, slice 7: the bank is read from eeglayoutlab.forward.bank (one import line, one spelling of a call).
    "0d74342ec3dc558560a3404a3abf34621291f25570bd88ffeadf7a6c19da4660",
}


def test_mapping_is_bound_to_its_buffers_builder_and_content():
    display = json.loads((PUBLIC / "models/ernie/manifest.json").read_text())
    scalp = next(mesh for mesh in display["meshes"] if mesh["id"] == "scalp")
    assert MAPPING["scalp_buffer"]["sha256"] == scalp["sha256"] == sha256(PUBLIC / "models/ernie/scalp.bin")
    assert MAPPING["mni_buffer"]["sha256"] == sha256(PUBLIC / "data/ernie-scalp-mni.bin")
    builder = sha256(ROOT / MAPPING["builder"]["path"])
    assert builder == MAPPING["builder"]["sha256"] or builder in SAME_MAPPING_BUILDERS, "rebuild the mapping after changing its builder"
    assert MAPPING["builder"]["sha256"] not in SAME_MAPPING_BUILDERS  # the list is of later versions only
    content = {key: value for key, value in MAPPING.items() if key != "mapping_id"}
    assert MAPPING["mapping_id"] == hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def test_buffer_layout_and_usable_triangles():
    vertices, triangles = MAPPING["scalp_buffer"]["vertices"], MAPPING["scalp_buffer"]["triangles"]
    raw = (PUBLIC / "data/ernie-scalp-mni.bin").read_bytes()
    assert len(raw) == MAPPING["mni_buffer"]["byte_length"] == vertices * 12 + triangles
    mni = np.frombuffer(raw, "<f4", count=vertices * 3).reshape(-1, 3)
    usable = np.frombuffer(raw, np.uint8, offset=vertices * 12)
    assert np.all(np.isfinite(mni)) and set(np.unique(usable)) <= {0, 1}
    assert int(usable.sum()) == MAPPING["mni_buffer"]["usable_triangles"]
    assert int(np.all(mni == 0, axis=1).sum()) == MAPPING["mni_buffer"]["zero_warp_vertices"]
    # The unusable part is a minority on the lower head; electrode sites of the bank are almost all usable.
    assert usable.mean() > 0.9
    assert MAPPING["mni_buffer"]["bank_candidates_on_unusable_triangles"] < 0.01 * MAPPING["mni_buffer"]["bank_candidates"]


def test_labels_landmarks_and_verification():
    labels = MAPPING["labels"]
    names = [row[0] for row in labels["positions_mm"]]
    assert len(names) == len({name.lower() for name in names}) == 343
    assert all(target in names for target in labels["aliases"].values())
    golden = MAPPING["golden"]["standard64"]
    assert len(golden["names"]) == 64 and set(golden["names"]) <= set(names)
    lookup = {row[0]: row[1:] for row in labels["positions_mm"]}
    assert np.abs(np.array([lookup[name] for name in golden["names"]]) - np.array(golden["xyz_mm"])).max() < 1e-9
    native, mni = MAPPING["landmarks"]["native_mm"], MAPPING["landmarks"]["mni_mm"]
    for frame in (native, mni):  # x right, y anterior: RPA right of LPA, nasion in front of both
        assert frame["RPA"][0] > frame["LPA"][0] and frame["Nz"][1] > max(frame["LPA"][1], frame["RPA"][1]) > frame["Iz"][1]
    check = MAPPING["verification"]
    assert check["standard64_reference_vs_cap_max_mm"] < 1e-9 and check["cap_to_scalp_distance_mm"]["maximum"] < 1e-9
    assert check["cap_labels_on_unusable_triangles"] == []
    assert check["mni_cap_to_warped_scalp_mm"]["maximum"] <= MAPPING["method"]["mni_import_limit_mm"]
    assert check["surface_forward_vs_direct_warp_mm"]["maximum"] < 0.5
