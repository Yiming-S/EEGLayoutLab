"""Explicit data and native-runtime tiers; original scientific tests stay intact."""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA_TESTS = {
    "test_legacy_cavity_layout_rejected_before_native_solver",
    "test_frozen_problem_region_and_controls",
    "test_real_bank_posterior25_has_same_constraint_32_plus32_solution",
    "test_real_existing_bank_integration",
    "test_real_catalog_and_existing_bank_cli",
    "test_real_fallback_deadline_in_the_one_request_worker",
    "test_real_fallback_deadline_in_the_serving_worker",
    "test_real_final_deadline_checks_in_the_one_request_worker",
    "test_real_final_deadline_checks_in_the_serving_worker",
}
NATIVE_TESTS = {
    "test_four_tetrahedra_continuous_electrodes_and_fallback",
    "test_closed_inner_surface_occluded_outer_surface_exposed",
}

# Optimization batch 3 departs from the frozen Node host's identity rules (tests/service/key_parity_support.py
# ``NODE_DEPARTURES``). These tests compare the service with Node, so each runs under Node's rules: the
# ``node_identity_rules`` fixture is set up before the test's other function fixtures, and a module or session fixture
# the test is the first to need is built under them too (every test that shares such a fixture is listed). A module
# named with ``None`` runs every test so, except those of ``PYTHON_RULES``; every other test has Python's rules.
NODE_COMPARISONS = {
    "service/test_key_parity.py": None,
    "service/test_library_parity.py": None,
    "service/test_library_messages.py": None,
    "service/test_library.py": ("test_library_parity", "test_library_parity_covers_each_record_kind",
                                "test_listed_records_carry_their_layout_key", "test_real_root_library_parity"),
    "service/test_catalogs.py": ("test_catalog_parity", "test_validate_editor_result_parity",
                                 "test_catalog_parity_covers_each_outcome", "test_real_root_catalog_parity"),
    "service/test_bundle.py": ("test_library_bundle_parity", "test_record_bundle_parity", "test_describe_search_parity",
                               "test_parity_covers_each_source_and_export_outcome", "test_real_root_bundle_parity"),
    "service/test_design.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node",
                               "test_the_parity_cases_reach_every_outcome_of_the_run_path"),
    "service/test_source.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node",
                               "test_the_parity_cases_reach_every_outcome_of_the_run_path"),
    "service/test_radius.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node",
                               "test_the_parity_cases_reach_every_outcome_of_the_run_path"),
    "service/test_editor.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node",
                               "test_the_parity_cases_reach_every_outcome_of_the_run_path"),
    "service/test_studies.py": ("test_identity_equals_node",),
    "service/test_compute_routes.py": (
        "test_the_routes_answer_and_write_as_node_does",
        "test_a_results_tree_linked_out_of_the_root_fails_the_task_as_node_does",
        "test_a_results_link_that_spells_the_root_another_way_computes_as_node_does",
        "test_the_design_routes_answer_and_write_as_node_does",
        "test_a_context_path_with_a_nul_byte_is_an_internal_fault_as_in_node",
        "test_an_edit_whose_parent_changed_while_it_waited_fails_at_dispatch_with_nodes_message",
        "test_the_editor_routes_answer_and_write_as_node_does",
        "test_the_reception_routes_answer_and_write_as_node_does",
    ),
    "service/test_project_routes.py": ("test_the_project_routes_answer_and_write_as_node_does",),
    "service/test_study_routes.py": ("test_the_study_routes_answer_and_write_as_node_does",),
    # The identities of before plan 0005 slices 14 and 15, on trees of before batch 3.
    "service/test_head_search_identity.py": ("test_ernie_and_design_identities_are_those_of_before_the_slice",),
    "service/test_personal_head_identity.py": (
        "test_requests_off_personal_heads_keep_their_identity_and_key",
        "test_requests_off_personal_heads_keep_their_rows_under_the_managed_runtime",
    ),
    "cli/test_evaluate_search_study.py": (
        "test_evaluate_byte_parity_across_options_envelopes_priors_and_failures",
        "test_search_byte_parity_and_off_darwin_runtime_member",
        "test_study_byte_parity_across_noise_seeds_displacements_heads_and_partial_failure",
    ),
}
# Python-only tests of a module listed with ``None``: they pin batch 3's own rules.
PYTHON_RULES = {
    "service/test_key_parity.py": ("test_code_identity_covers_the_radius_worker_modules_only",
                                   "test_python_identities_depart_from_node_in_the_batch_3_rules"),
}


def _node_comparison(item) -> bool:
    if not isinstance(item, pytest.Function):
        return False
    try:
        name = Path(item.path).resolve().relative_to(ROOT / "tests").as_posix()
    except ValueError:
        return False
    if name not in NODE_COMPARISONS:
        return False
    listed = NODE_COMPARISONS[name]
    if listed is None:
        return item.originalname not in PYTHON_RULES.get(name, ())
    return item.originalname in listed


@pytest.fixture
def node_identity_rules():
    """The frozen Node host's identity rules for the test (``service.key_parity_support.frozen_node_rules``)."""
    from service.key_parity_support import frozen_node_rules

    with frozen_node_rules():
        yield


@pytest.fixture(scope="session", autouse=True)
def _node_host_recordings(tmp_path_factory):
    """With ``EEG_NODE_RECORDINGS=record``, ``verify`` or ``replay``: every run of the Node host a test starts is
    recorded, held to its recording, or answered from it (``tests/node_recording.py``; phase 4 plan, slice 1).
    Otherwise nothing changes."""
    import node_recording

    if node_recording.MODE not in ("record", "replay", "verify"):
        yield
        return
    node_recording.install(str(tmp_path_factory.getbasetemp()))
    yield
    node_recording.uninstall()


def pytest_runtest_setup(item):
    import node_recording

    node_recording.set_current_test(item.nodeid)


# Tests that cannot pass on a recording of the Node host: each compares a value the host computed from the absolute
# paths of its session (a cache key, an identity) with the service's own for the paths of now, or gives the host an
# input that changes with every session. With ``EEG_NODE_RECORDINGS=replay`` they are skipped
# (``EEG_NODE_RECORDINGS_ALL=1`` runs them all the same, to see what they do). They leave with the host (phase 4
# plan, slice 2, which says what each one guarded).
HOST_SESSION_TESTS = {
    # Keys, identity texts and admission texts against the host's: comparisons of keys alone. A name without
    # brackets is every case of the test. The five tests of the file that run no host are not listed.
    "service/test_key_parity.py": (
        "test_key_parity", "test_node_constants_match", "test_variants_reach_their_branches",
        "test_radius_key_parity", "test_radius_variants_reach_their_branches",
        "test_real_root_key_parity", "test_real_root_radius_key_parity",
        "test_envelope_prepare_parity", "test_envelope_names_never_enter_the_request_worker_input_or_key",
        "test_source_metadata_cannot_change_normalization_context_or_annotation_ids",
        "test_editor_context_parity", "test_editor_variants_reach_their_branches",
        "test_real_root_editor_context_parity",
        "test_reception_context_parity", "test_reception_variants_reach_their_branches",
        "test_all_new_ui_modes_use_the_atlas_version_scientific_context_hashes_both_membership_and_definition",
        "test_real_root_reception_caches_rederive_their_keys", "test_real_runtime_reception_v2_context_parity",
    ),
    # Node cuts an inspected path at 128 characters, so what it answers for these four roots depends on the length
    # of pytest's directory, and so does the service's own message.
    "service/test_library_messages.py": tuple(
        f"test_library_messages_parity[pointer-nul-{name}]" for name in ("quote", "quotes", "backtick", "long")),
    "service/test_design.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node[managed]",),
    "service/test_studies.py": ("test_identity_equals_node",),
    # The routes that submit jobs and read their records back: every answer and every record holds the key the host
    # computed, the records are stored under it, and digests and sizes of texts that hold it follow from it. A key
    # of 0.x holds the interpreter's absolute path, so in another environment nothing of that can be compared.
    "service/test_compute_routes.py": (
        "test_the_design_routes_answer_and_write_as_node_does",
        "test_the_editor_routes_answer_and_write_as_node_does",
        "test_the_reception_routes_answer_and_write_as_node_does",
    ),
    "service/test_project_routes.py": ("test_the_project_routes_answer_and_write_as_node_does",),
    "service/test_study_routes.py": ("test_the_study_routes_answer_and_write_as_node_does",),
    # The inspector runs while the service holds ``acquiring.lock``, which names the process and the time of now.
    "test_service_reconciliation.py": (
        "test_actual_node_inspector_reads_legacy_queue_without_initializing_or_starting_service",),
}


def _host_session_test(item) -> bool:
    names = HOST_SESSION_TESTS.get(item.path.relative_to(ROOT / "tests").as_posix(), ())
    return item.name in names or item.name.partition("[")[0] in names


def pytest_collection_modifyitems(items):
    import node_recording

    restored = (ROOT / "results/v2/historical_strict_area_budget_study.json").is_file()
    for item in items:
        if node_recording.MODE == "replay" and not os.environ.get("EEG_NODE_RECORDINGS_ALL") and _host_session_test(item):
            item.add_marker(pytest.mark.skip(reason="compares with the Node host what depends on its session"))
        if _node_comparison(item) and "node_identity_rules" not in item.fixturenames:
            item.fixturenames.insert(0, "node_identity_rules")
        if item.name in NATIVE_TESTS:
            item.add_marker(pytest.mark.native_runtime)
        if item.name in DATA_TESTS:
            item.add_marker(pytest.mark.data_bundle)
            if not restored:
                item.add_marker(pytest.mark.skip(reason="Restore the separately shared scientific data bundle to run this original historical-data regression"))
