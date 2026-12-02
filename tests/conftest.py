"""Explicit data and native-runtime tiers; original scientific tests stay intact."""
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


def pytest_collection_modifyitems(items):
    restored = (ROOT / "results/v2/historical_strict_area_budget_study.json").is_file()
    for item in items:
        if _node_comparison(item) and "node_identity_rules" not in item.fixturenames:
            item.fixturenames.insert(0, "node_identity_rules")
        if item.name in NATIVE_TESTS:
            item.add_marker(pytest.mark.native_runtime)
        if item.name in DATA_TESTS:
            item.add_marker(pytest.mark.data_bundle)
            if not restored:
                item.add_marker(pytest.mark.skip(reason="Restore the separately shared scientific data bundle to run this original historical-data regression"))
