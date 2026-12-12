"""Where the modules of ``compact_eeg`` are since phase 4 (plan, slices 6 and 7): the module then, the module now.

The package is gone. The file lists of the removed Node host name the files of the first column and stay as the host
had them (``tests/service/key_parity_support.py``); a test that reads one root under both rule sets writes each
moved file under both names (``node_copies`` there). The reception simulation was split at its functions: the
module named here holds the reading and the run, ``eeglayoutlab.core.simulation`` the calculation. So was the data
prior: the module named here holds the reading of a root and the fit over summaries,
``eeglayoutlab.core.models.data_prior`` the calculation. And so was the coordinate evaluation: the module named here
holds the rules of a request and the evaluation itself, ``eeglayoutlab.forward.bank`` its bank and
``eeglayoutlab.forward.layout_fields`` the forward fields of a layout.
"""
from __future__ import annotations

MOVED = {
    # Slice 6: numbers in, numbers out.
    'compact_eeg.metrics': 'eeglayoutlab.core.metrics.metrics',
    'compact_eeg.noise_models': 'eeglayoutlab.core.metrics.noise_models',
    'compact_eeg.scoring': 'eeglayoutlab.core.metrics.scoring',
    'compact_eeg.layout_search_metrics': 'eeglayoutlab.core.metrics.layout_search_metrics',
    'compact_eeg.prototype_metrics': 'eeglayoutlab.core.metrics.prototype_metrics',
    'compact_eeg.prototype_localization': 'eeglayoutlab.core.metrics.prototype_localization',
    'compact_eeg.inverse_pilot': 'eeglayoutlab.core.metrics.inverse_pilot',
    'compact_eeg.evaluation.lmmse': 'eeglayoutlab.core.evaluation.lmmse',
    'compact_eeg.surface': 'eeglayoutlab.core.geometry.surface',
    'compact_eeg.packing_pilot': 'eeglayoutlab.core.geometry.packing_pilot',
    'compact_eeg.fixed64_geometry': 'eeglayoutlab.core.geometry.fixed64_geometry',
    'compact_eeg.multiregion_geometry': 'eeglayoutlab.core.geometry.multiregion_geometry',
    'compact_eeg.geometry.radius_domain': 'eeglayoutlab.core.geometry.radius_domain',
    'compact_eeg.search.local_radius': 'eeglayoutlab.core.search.local_radius',
    'compact_eeg.multiregion_search': 'eeglayoutlab.core.search.multiregion_search',
    'compact_eeg.area_budget_study': 'eeglayoutlab.core.search.area_budget_study',
    # Slice 7: forward-field data and backends.
    'compact_eeg.cortical_fem': 'eeglayoutlab.forward.cortical_fem',
    'compact_eeg.forward_pilot': 'eeglayoutlab.forward.forward_pilot',
    'compact_eeg.surface_admissibility': 'eeglayoutlab.forward.surface_admissibility',
    'compact_eeg.workflows.head_model': 'eeglayoutlab.forward.head_model',
    'compact_eeg.workflows.head_package': 'eeglayoutlab.forward.head_package',
    'compact_eeg.workflows.scalp_node_table': 'eeglayoutlab.forward.scalp_node_table',
    'compact_eeg.workflows.shared_native_forward': 'eeglayoutlab.forward.shared_native_forward',
    'compact_eeg.workflows.reception_forward_provider': 'eeglayoutlab.forward.reception_forward_provider',
    # Slice 7: what reads and writes.
    'compact_eeg.artifacts': 'eeglayoutlab.adapters.artifacts',
    'compact_eeg.code_identity': 'eeglayoutlab.adapters.code_identity',
    'compact_eeg.protocol': 'eeglayoutlab.adapters.protocol',
    'compact_eeg.workflows.paths': 'eeglayoutlab.adapters.paths',
    'compact_eeg.workflows.source_roi': 'eeglayoutlab.adapters.source_roi',
    'compact_eeg.workflows.eeg_recording': 'eeglayoutlab.adapters.formats.eeg_recording',
    # Slice 7: the use cases.
    'compact_eeg.local_radius_compute': 'eeglayoutlab.workflows.local_radius_compute',
    'compact_eeg.workflows.data_prior': 'eeglayoutlab.workflows.data_prior',
    'compact_eeg.workflows.design_evaluation': 'eeglayoutlab.workflows.design_evaluation',
    'compact_eeg.workflows.design_robustness': 'eeglayoutlab.workflows.design_robustness',
    'compact_eeg.workflows.electrode_editor': 'eeglayoutlab.workflows.electrode_editor',
    'compact_eeg.workflows.head_search': 'eeglayoutlab.workflows.head_search',
    'compact_eeg.workflows.personal_head': 'eeglayoutlab.workflows.personal_head',
    'compact_eeg.workflows.radius_capacity': 'eeglayoutlab.workflows.radius_capacity',
    'compact_eeg.workflows.radius_search': 'eeglayoutlab.workflows.radius_search',
    'compact_eeg.workflows.shared_radius_search': 'eeglayoutlab.workflows.shared_radius_search',
    'compact_eeg.workflows.source_reception': 'eeglayoutlab.workflows.source_reception',
    'compact_eeg.workflows.source_reception_v2': 'eeglayoutlab.workflows.source_reception_v2',
}
# The packages that held them: the sub-packages have a counterpart, the package itself has none (its ``__init__.py``
# gave the names of ``protocol``).
MOVED_PACKAGES = {
    'compact_eeg.evaluation': 'eeglayoutlab.core.evaluation',
    'compact_eeg.geometry': 'eeglayoutlab.core.geometry',
    'compact_eeg.search': 'eeglayoutlab.core.search',
    'compact_eeg.workflows': 'eeglayoutlab.workflows',
    'compact_eeg': None,
}


def file_of(module: str) -> str:
    """The root-relative file of a plain module."""
    return f'src/{module.replace(".", "/")}.py'
