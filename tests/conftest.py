"""Explicit data and native-runtime tiers; original scientific tests stay intact."""
import atexit
import os
from pathlib import Path
import shutil
import sys
import tempfile

import pytest

# No test reads or writes the data directory of the machine it runs on (the data packages since phase 4, slice 9;
# the records and caches since slice 11). The variable is set here, before any test module is imported and before a
# fixture of any scope runs; each test then gets a directory of its own (``_no_installed_data_packages``).
_SESSION_DATA_DIR = tempfile.mkdtemp(prefix='eeglayoutlab-tests-data-')
os.environ['EEGLAYOUTLAB_DATA_DIR'] = _SESSION_DATA_DIR
atexit.register(shutil.rmtree, _SESSION_DATA_DIR, True)


def _records_beside_their_root() -> None:
    """In the tests the records of a scientific root are in ``<root>/data-dir/results``: every test builds its own
    root (a temporary tree), often once for a module, and keys are the same in every root since slices 9 and 10,
    so one records directory for a session, or even for a test, would mix the records of roots that the tests
    keep apart. The service's own layout differs in this one answer (``jobs.records.RecordLayout.base``: the data
    directory of ``EEGLAYOUTLAB_DATA_DIR``), which ``tests/service/test_storage.py`` checks on its own."""
    from eeglayoutlab.jobs import nodepath, records

    class RootedLayout(records.RecordLayout):
        def base(self, root: str) -> str:
            return nodepath.join(root, 'data-dir/results')

    records.LAYOUT = RootedLayout()


_records_beside_their_root()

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
# ``NODE_DEPARTURES``). These tests compare the service with what the Node host answered (its recorded answers since
# the host left the repository, tests/node_recording.py), so each runs under Node's rules: the
# ``node_identity_rules`` fixture is set up before the test's other function fixtures, and a module or session fixture
# the test is the first to need is built under them too (every test that shares such a fixture is listed). A module
# named with ``None`` runs every test so, except those of ``PYTHON_RULES``; every other test has Python's rules.
# Without the rules 119 of these comparisons fail (tried in slice 2 of the phase 4 plan), so the rules stay for as
# long as the recordings are compared.
NODE_COMPARISONS = {
    "service/test_key_parity.py": None,
    "service/test_library_parity.py": None,
    "service/test_library_messages.py": None,
    "service/test_library.py": ("test_library_parity", "test_library_parity_covers_each_record_kind",
                                "test_listed_records_carry_their_layout_key"),
    "service/test_catalogs.py": ("test_catalog_parity", "test_validate_editor_result_parity",
                                 "test_catalog_parity_covers_each_outcome"),
    "service/test_bundle.py": ("test_library_bundle_parity", "test_record_bundle_parity", "test_describe_search_parity",
                               "test_parity_covers_each_source_and_export_outcome",
                               "test_negative_zero_sources_bundle_as_in_node"),
    "service/test_health.py": ("test_health_matches_node_byte_for_byte_except_the_token",),
    "service/test_design.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node",
                               "test_the_parity_cases_reach_every_outcome_of_the_run_path"),
    "service/test_source.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node",
                               "test_the_parity_cases_reach_every_outcome_of_the_run_path"),
    "service/test_radius.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node",
                               "test_the_parity_cases_reach_every_outcome_of_the_run_path",
                               "test_validator_messages_equal_node"),
    "service/test_editor.py": ("test_run_path_writes_the_bytes_and_reports_the_states_of_node",
                               "test_the_parity_cases_reach_every_outcome_of_the_run_path"),
    "service/test_compute_routes.py": (
        "test_the_routes_answer_and_write_as_node_does",
        "test_a_results_tree_linked_out_of_the_root_fails_the_task_as_node_does",
        "test_a_results_link_that_spells_the_root_another_way_computes_as_node_does",
        "test_a_context_path_with_a_nul_byte_is_an_internal_fault_as_in_node",
        "test_an_edit_whose_parent_changed_while_it_waited_fails_at_dispatch_with_nodes_message",
        # The step lists that were compared with the host itself: written for Node's rules (under Python's own, the
        # editor's steps do not reach "Parent changed"), so they still run under them.
        "test_the_design_steps_run_on_the_service",
        "test_the_editor_steps_reach_every_outcome_of_an_edit",
        "test_the_reception_steps_reach_every_outcome_of_a_reception",
    ),
    # The recorded cases have the two inspectors as scripts of a root's ``scripts``.
    "service/test_runtime_digest.py": ("test_stub_inspectors_match_node", "test_parity_cases_reach_their_branches"),
    "service/test_project_routes.py": ("test_the_project_steps_run_on_the_service",),
    "service/test_study_routes.py": ("test_the_study_steps_run_on_the_service",
                                     "test_the_robustness_fixture_is_nodes_canonical_requests"),
    # The identities of before plan 0005 slices 14 and 15, on trees of before batch 3.
    "service/test_head_search_identity.py": ("test_ernie_and_design_identities_are_those_of_before_the_slice",),
    "service/test_personal_head_identity.py": (
        "test_requests_off_personal_heads_keep_their_identity_and_key",
        "test_requests_off_personal_heads_keep_their_rows_under_the_managed_runtime",
    ),
    # Since phase 4, slice 11 the service keeps its records in another place than the host did, so every comparison
    # whose host run writes or reads a record tree runs under the host's layout too.
    "service/test_storage.py": ("test_record_writes_match_node", "test_the_cases_reach_every_outcome"),
    "service/test_worker.py": ("test_fake_children_match_node", "test_real_processes_match_node"),
    "service/test_delivery.py": ("test_comparison_links_read_as_nodes", "test_delivery_builds_equal_nodes",
                                 "test_delivery_validation_equals_nodes", "test_delivery_versions_equal_nodes",
                                 "test_the_delivery_fixtures_are_nodes_builds_of_the_checks_inputs"),
    "service/test_legacy_import.py": None,
    "service/test_projects.py": ("test_comparison_links_equal_node",
                                 "test_crafted_metadata_and_snapshots_read_as_node_reads_them",
                                 "test_node_written_projects_read_back_unchanged",
                                 "test_python_continues_node_written_projects_as_node_does",
                                 "test_the_list_and_sharing_are_the_deliberate_differences",
                                 "test_the_service_equals_node", "test_the_store_equals_node"),
    "service/test_queue.py": ("test_views_and_status_equal_nodes_community_queue",
                              "test_a_record_tree_out_of_the_root_fails_the_task_with_nodes_message_after_its_identity"),
    "service/test_studies.py": ("test_export_equals_node", "test_study_time_checks_equal_node_on_iso_strings",
                                # Since phase 4, slice 14 a study and an annotation are written in 1.0's version,
                                # so the comparisons of the files with the host's run under its versions too.
                                "test_store_equals_node", "test_the_store_cases_reach_every_refusal"),
    "service/test_annotations.py": ("test_design_submission_parity", "test_identity_parity",
                                    "test_python_files_read_back_in_node_and_node_files_in_python",
                                    "test_parity_cases_reach_their_branches"),
    "cli/test_evaluate_search_study.py": (
        "test_evaluate_byte_parity_across_options_envelopes_priors_and_failures",
        "test_search_byte_parity_and_off_darwin_runtime_member",
        "test_study_byte_parity_across_noise_seeds_displacements_heads_and_partial_failure",
    ),
}
# Python-only tests of a module listed with ``None``: they pin batch 3's own rules.
PYTHON_RULES = {
    "service/test_key_parity.py": ("test_code_identity_covers_the_radius_worker_modules_only",
                                   "test_python_identities_depart_from_node_in_the_batch_3_rules",
                                   # Its records of 0.x and of 1.0 are read as 1.0 reads them.
                                   "test_real_root_reception_caches_rederive_their_keys"),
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


@pytest.fixture(autouse=True)
def _no_installed_data_packages(tmp_path_factory, monkeypatch):
    """Every test has an empty data directory of its own: the service takes a data package its root does not hold
    from the store there (phase 4, slice 9), a service started in its own process keeps its records and caches
    there (slice 11; in this process they are beside the root, ``_records_beside_their_root``), and the directory
    of the machine the tests run on is none of their business. A test that needs installed packages sets
    ``EEGLAYOUTLAB_DATA_DIR`` or passes a store itself."""
    monkeypatch.setenv("EEGLAYOUTLAB_DATA_DIR", str(tmp_path_factory.mktemp("data-dir")))


@pytest.fixture(autouse=True)
def _python_handles_its_signals():
    """A test that loads SimNIBS leaves PETSc's handlers on SIGPIPE, SIGTERM and four more signals for the rest of
    the run, and a later test that writes to a closed pipe then ends the run with status 15 and no summary
    (``tests/signal_support.py``). Once SimNIBS is loaded, Python's own handling is put back before and after every
    test: before, for a module that loads SimNIBS when it is imported; after, so that the fixtures of the next test
    start with it."""
    import signal_support

    if 'simnibs' in sys.modules:
        signal_support.restore()
    yield
    if 'simnibs' in sys.modules:
        signal_support.restore()


@pytest.fixture(scope="session", autouse=True)
def _node_host_recordings(tmp_path_factory):
    """Every run of the Node host that a test starts is answered from its recording: the host left the repository
    (``tests/node_recording.py``; phase 4 plan, slices 1 and 2). Other runs of ``node`` are not touched."""
    import node_recording

    node_recording.install(str(tmp_path_factory.getbasetemp()))
    yield
    node_recording.uninstall()


def pytest_runtest_setup(item):
    import node_recording

    node_recording.set_current_test(item.nodeid)


def pytest_configure(config):
    # tests/plugins/noise_support.REAL_BANK gives it with data_bundle (plan 0006, slice 12, the review's H1).
    config.addinivalue_line("markers", "real_bank: computes on the checkout's real forward bank; the data tier runs "
                                       "it with the dev and service extras (data.yml)")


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
