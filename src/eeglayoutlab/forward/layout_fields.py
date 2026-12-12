"""The forward fields of a layout on the frozen Ernie head.

The points of a layout are projected onto the screened exterior surface (``candidate_projector``: admission, the
registration distance and the layout's minimum spacing, ``DEFAULT_SPACING_MM`` where a caller names none). New
surface coordinates use native FEM (``native_field``: direct solves for all requested points, no montage
interpolation, on the source model that ``checked_native_model`` qualifies) or, where a root has published a
scalp-node table, the table's rows superposed along the same projection (``table_field``: no volume mesh and no
solve). ``ernie_projection`` is the gate and the projection alone, for a layout whose fields a head package
supplies. ``scenario_tables`` and ``scenario_fields`` give the data-generating fields of a conductivity scenario.
``ernie_scalp`` and ``frozen_sources`` read the frozen surface and sources of a root and check them against the
verified bank (``data``, ``pointer`` and ``bank_report`` are what ``bank.load_bank`` returns).

Until phase 4, slice 7 these were statements of the coordinate evaluation (``workflows/design_evaluation.py``), which
imports from here what its code calls; each is as it was there, so an import inside a function still spells this
package ``..forward``. ``DEFAULT_SPACING_MM`` is here because the projection's default and the rules of a request both
read it, and this is the lower of the two modules. This module imports no use case and nothing of the task system.
The native libraries are imported inside the functions that need them, and importing the module sets nothing:
``native_field`` limits the thread pools around its own solves.
"""
from __future__ import annotations

import json
import time

import numpy as np
from scipy.spatial.distance import pdist
from threadpoolctl import threadpool_limits, threadpool_info

from ..adapters.artifacts import sha256_file


DEFAULT_SPACING_MM = 4


def ernie_scalp(root, data):
    """Frozen Ernie exterior surface, which must index exactly like the screened bank surface."""
    from ..forward.head_model import load_scalp
    vertices, faces, _mapping, head_hashes = load_scalp(root)
    if not np.array_equal(faces, data['_surface_faces']) or not np.allclose(vertices, data['_surface_vertices_mm'], rtol=0, atol=1e-9):
        raise ValueError('Native and screened surface indexing differ')
    return vertices, faces, head_hashes


def scenario_tables(root, scenario):
    """Scenario and nominal tables, opened and identity-checked before any forward computation."""
    from ..forward import scalp_node_table
    if not scalp_node_table.available(root, scenario):
        raise ValueError(f'电导率情景 {scenario} 的头皮节点表尚未预计算。')
    if not scalp_node_table.available(root):
        raise ValueError('电导率情景评价需要名义头皮节点表，用于核对同一电极采样。')
    return scalp_node_table.load(root, scenario), scalp_node_table.load(root)


def scenario_fields(root, tables, points, data, h, hb, candidate_ids=None):
    """Data-generating fields of the reference and evaluated points from a scenario table.

    ``tables`` is ``scenario_tables`` output. Both tables are superposed along
    the same projection, and the nominal table must reproduce the nominal fields
    used by the inversion, so the scenario changes conductivities only, never
    electrode sampling. ``candidate_ids`` names bank candidates in errors.
    """
    from ..forward import scalp_node_table
    table, nominal_table = tables
    vertices, faces, head_hashes = ernie_scalp(root, data)
    projection = scalp_node_table.project(vertices, faces, np.vstack([data['reference_xyz_mm'], points]))
    if projection['distances_mm'].max() > 1e-5:
        raise ValueError('情景前向场的表面重投影移动了评价坐标')
    from ..forward.head_package import supporting_rows
    weights = projection['barycentric_weights']
    # Zero-weight corners contribute nothing; point them at the dominant vertex so
    # bank vertices on partly screened triangles stay inside the table.
    rows = supporting_rows(projection['vertex_rows'], weights)
    outside = ~(np.isin(rows, table.vertex_indices) & np.isin(rows, nominal_table.vertex_indices))
    if outside.any():
        k, corner = (int(v) for v in np.argwhere(outside)[0])
        who = (f'标准64参照第{k + 1}点' if k < 64 else f'第{k - 63}个电极'
               + ('' if candidate_ids is None else f'（候选库编号 {int(candidate_ids[k - 64])}）'))
        raise scalp_node_table.TableIdentityError(
            f'{who}所在面片的顶点 {int(rows[k, corner])} 不在电导率情景所用的预计算头皮节点表中；需按当前顶点规则重新预计算头皮节点表。')
    true = table.superpose(rows, weights)
    nominal = nominal_table.superpose(rows, weights)
    expected = np.vstack([hb, h])
    sampling_difference = float(np.linalg.norm(nominal - expected) / np.linalg.norm(expected))
    if not np.all(np.isfinite(true)) or sampling_difference > 1e-8:
        raise ValueError('情景前向场与名义前向场的电极采样不一致，需统一计算版本。')
    qa = {'scenario_table': table.provenance(), 'nominal_table_id': nominal_table.table_id, 'head_hashes': head_hashes,
          'nominal_sampling_relative_difference': sampling_difference,
          'reference_true_vs_nominal_relative_frobenius': float(np.linalg.norm(true[:64] - hb) / np.linalg.norm(hb)),
          'candidate_true_vs_nominal_relative_frobenius': float(np.linalg.norm(true[64:] - h) / np.linalg.norm(h))}
    return true[64:], true[:64], qa


def candidate_projector(vertices, faces, data, spacing_mm=DEFAULT_SPACING_MM):
    """Admission, registration-distance and spacing checks for requested surface points."""
    import cortech
    def project_candidate(requested):
        projection_surface = cortech.Surface(vertices, faces)
        triangles, weights, projected, _ = projection_surface.project_points(requested, pttris=20)
        if not np.all(data['_eligible_surface'][faces[triangles]]):
            raise ValueError('坐标投影位于外部曝光筛选未通过的面片；请修改该电极位置后重新评价。')
        distances = np.linalg.norm(requested - projected, axis=1)
        if distances.max() > 2:
            raise ValueError(f'坐标距Ernie表面最大{distances.max():.2f} mm，超过2 mm。请先完成配准。')
        if pdist(projected).min() < spacing_mm - 1e-7:
            raise ValueError(f'表面投影后的电极点距小于{spacing_mm} mm。')
        return projected
    return project_candidate


def frozen_sources(root, pointer, bank_report, data, head_hashes):
    """Bank-identical source positions and normals for a native model of the frozen head."""
    manifest = json.loads((root / pointer['path']).parents[2].joinpath('run_manifest.json').read_text())
    if head_hashes != manifest['identity']['head_hashes']:
        raise ValueError('新位置FEM头模与参照前向库不一致；需先统一头模和参照库。')
    source_path = root / manifest['source_inputs']
    if sha256_file(source_path) != bank_report['source_input_sha256']:
        raise ValueError('Native source input identity mismatch')
    with np.load(source_path, allow_pickle=False) as s:
        sources = np.vstack([s['source_xyz_mm'], s['generation_xyz_mm']])
        normals = np.vstack([s['source_normals'], s['generation_normals']])
    if not np.array_equal(sources, np.vstack([data['source_xyz_mm'], data['generation_xyz_mm']])):
        raise ValueError('Native sources and existing bank differ')
    return sources, normals


ERNIE_SOURCE_EXCEPTIONS = [698, 957, 1559, 3408]


def checked_native_model(mesh, cond, vertices, faces, mapping, sources, normals, advance, *, gauge_node=None, exceptions=ERNIE_SOURCE_EXCEPTIONS):
    """FixedMeshLeadfield with the qualified source-interpolation QA enforced.

    ``exceptions`` is the recorded list of sources outside every tissue element
    (Ernie's frozen list by default; a head package records its own).
    """
    from ..forward.cortical_fem import FixedMeshLeadfield
    from ..forward.scalp_node_table import GAUGE_NODE_ONE_BASED
    model = FixedMeshLeadfield(mesh, cond, vertices, faces, mapping, sources, normals, progress=advance,
                               gauge_node=GAUGE_NODE_ONE_BASED if gauge_node is None else gauge_node)
    q = model.source_qa
    if q['fallback_distance_mm']['maximum'] > 3 or q['interpolation_row_sum_max_error'] > 1e-7 or q['normal_operator_constant_field_max_abs'] > 1e-7 or q['official_operator_sample_check']['relative_frobenius_difference'] > 1e-10:
        raise ValueError('Native source interpolation QA failed')
    if exceptions is not None and source_exceptions(model) != list(exceptions):
        raise ValueError('Native source exception list changed')
    return model, q


def source_exceptions(model):
    return np.flatnonzero(model.source_qa_arrays['containing_tissue_tag_or_minus_one'] == -1).tolist()


def ernie_projection(root, points, data, progress, spacing_mm=DEFAULT_SPACING_MM):
    """New coordinates of a head request: table_field's Ernie gate and projections, no Ernie field.

    The head package supplies every field, so no Ernie table or FEM is read;
    the evaluated coordinates are the ones the Ernie path would produce.
    """
    from ..forward import scalp_node_table
    progress(.12, '读取Ernie头皮表面，检查坐标到表面的投影')
    vertices, faces, head_hashes = ernie_scalp(root, data)
    projected = candidate_projector(vertices, faces, data, spacing_mm)(points)
    projection = scalp_node_table.project(vertices, faces, np.vstack([data['reference_xyz_mm'], projected]))
    if projection['distances_mm'].max() > 1e-5:
        raise ValueError('Native surface re-projection moved fixed reference coordinates')
    actual = projection['projected_mm'][64:]
    qa = {'head_hashes': head_hashes, 'projection_distance_mm': {'maximum': float(projection['distances_mm'].max()),
                                                                 'median': float(np.median(projection['distances_mm']))}}
    return actual, float(np.linalg.norm(points - actual, axis=1).max()), qa


def table_field(root, points, data, pointer, bank_report, progress, table=None, spacing_mm=DEFAULT_SPACING_MM):
    """Superpose verified scalp-node rows along native_field's projection path and QA.

    No volume mesh or FEM solve is loaded. Each electrode's row is the
    barycentric sum of three precomputed unit-node rows of the same operator.
    ``table`` is the already opened current nominal table, if any.
    """
    from ..forward import scalp_node_table
    started = time.perf_counter()
    progress(.12, '读取Ernie头皮表面，检查坐标到表面的投影')
    vertices, faces, head_hashes = ernie_scalp(root, data)
    projected = candidate_projector(vertices, faces, data, spacing_mm)(points)
    manifest = json.loads((root / pointer['path']).parents[2].joinpath('run_manifest.json').read_text())
    if head_hashes != manifest['identity']['head_hashes']:
        raise ValueError('新位置FEM头模与参照前向库不一致；需先统一头模和参照库。')
    progress(.3, '读取预计算头皮节点FEM前向场')
    table = scalp_node_table.load(root) if table is None else table
    projection = scalp_node_table.project(vertices, faces, np.vstack([data['reference_xyz_mm'], projected]))
    if projection['distances_mm'].max() > 1e-5:
        raise ValueError('Native surface re-projection moved fixed reference coordinates')
    field = table.superpose(projection['vertex_rows'], projection['barycentric_weights'])
    if not np.all(np.isfinite(field)):
        raise ValueError('预计算头皮节点前向场含非有限值')
    reference_difference = float(np.linalg.norm(field[:64] - data['reference_leadfield_v_per_am']) / np.linalg.norm(data['reference_leadfield_v_per_am']))
    if reference_difference > 1e-8:
        raise ValueError('新FEM参照场与前向库不一致，需统一计算版本。')
    qa = {'head_hashes': head_hashes, 'reference_relative_difference': reference_difference,
          'scalp_node_table': table.provenance(), 'electrode_count': int(len(field)),
          'projection_distance_mm': {'maximum': float(projection['distances_mm'].max()),
                                     'median': float(np.median(projection['distances_mm']))},
          'superposition': 'barycentric sum of three unit-node rows per electrode (cortical_fem.balanced_sampling_rhs linearity)',
          'timings_seconds': {'table_superposition': time.perf_counter() - started}}
    actual = projection['projected_mm'][64:]
    return field[64:], actual, float(np.linalg.norm(points - actual, axis=1).max()), qa


def native_field(root, points, data, pointer, bank_report, progress, *, reception_publisher=None,
                 spacing_mm=DEFAULT_SPACING_MM):
    """Direct FEM for all requested points, no montage interpolation."""
    # This loader enforces the frozen head mesh, mapping and conductivity hashes.
    from ..forward.head_model import load_head
    progress(.12, '读取Ernie体积网格，检查坐标到表面的投影')
    mesh, cond, vertices, faces, mapping, head_hashes = load_head(root)
    if not np.array_equal(faces, data['_surface_faces']) or not np.allclose(vertices, data['_surface_vertices_mm'], rtol=0, atol=1e-9):
        raise ValueError('Native and screened surface indexing differ')
    project_candidate = candidate_projector(vertices, faces, data, spacing_mm)
    projected = project_candidate(points)
    sources, normals = frozen_sources(root, pointer, bank_report, data, head_hashes)
    preparing_reception = False
    def advance(stage, **values):
        if stage == 'cortical_fem_electrode_block_complete':
            start, span = (.81, .02) if preparing_reception else (.35, .45)
            progress(start + span * values['completed_electrodes'] / values['total_electrodes'], f"新位置FEM：{values['completed_electrodes']}/{values['total_electrodes']}点")
        elif stage == 'cortical_fem_factorization_start':
            progress(.3, '分解头模矩阵；本机单任务、单线程')
    model, q = checked_native_model(mesh, cond, vertices, faces, mapping, sources, normals, advance)
    # Recompute the reference with the same new native solve, and require it to
    # reproduce the saved reference before using any cross-layout ratio.
    projection = model.project(np.vstack([data['reference_xyz_mm'], projected]))
    if projection.distances_mm.max() > 1e-5:
        raise ValueError('Native surface re-projection moved fixed reference coordinates')
    # Apply again after SimNIBS/MUMPS imports: native libraries load lazily.
    # Nested MUMPS OpenMP + OpenBLAS OpenMP stalled with two threads on this host.
    with threadpool_limits(limits=1):
        native_threads = threadpool_info()
        if any(p['num_threads'] != 1 for p in native_threads):
            raise ValueError('Native FEM thread limit could not be enforced')
        h, qa = model.evaluate(projection, block_size=4)
    def checked_qa(field, solve_qa):
        if solve_qa['max_relative_full_system_residual'] > 1e-7 or solve_qa['max_relative_free_dof_residual'] > 1e-7 or solve_qa['point_transfer_reciprocity_relative_frobenius'] > 1e-8 or not np.all(np.isfinite(field)):
            raise ValueError('Native FEM residual/reciprocity QA failed')
        for key in ('net_prescribed_current_A_per_electrode', 'net_assembled_current_A_per_electrode', 'reaction_current_relative_error_per_electrode'):
            if np.max(np.abs(solve_qa[key])) > 1e-7:
                raise ValueError('Native FEM current conservation QA failed')
        reference_difference = float(np.linalg.norm(field[:64] - data['reference_leadfield_v_per_am']) / np.linalg.norm(data['reference_leadfield_v_per_am']))
        if reference_difference > 1e-8:
            raise ValueError('新FEM参照场与前向库不一致，需统一计算版本。')
        return {'head_hashes': head_hashes, 'reference_relative_difference': reference_difference,
                'source_qa': q, 'fem_qa': solve_qa, 'timings_seconds': dict(model.timings),
                'threadpools': native_threads}
    design_qa = checked_qa(h, qa)
    actual = projection.projected_mm[64:]
    if reception_publisher is not None:
        from ..forward.shared_native_forward import IdentityChanged, IntegrityError
        try:
            # Reception historically calls native_field(actual), performing both
            # projections again. Repeat that exact path: even sub-ULP coordinate
            # changes must not silently substitute the design's numerical field.
            progress(.81, '复用已分解的头模，准备信号实验的精确前向场')
            reception_projection = model.project(np.vstack([data['reference_xyz_mm'], project_candidate(actual)]))
            if reception_projection.distances_mm.max() > 1e-5:
                raise ValueError('Native surface re-projection moved fixed reference coordinates')
            same_sampling = all(
                getattr(reception_projection, name).dtype == getattr(projection, name).dtype
                and getattr(reception_projection, name).shape == getattr(projection, name).shape
                and getattr(reception_projection, name).tobytes() == getattr(projection, name).tobytes()
                for name in ('requested_mm', 'projected_mm', 'triangle_ids', 'barycentric_weights',
                             'node_rows', 'distances_mm'))
            if same_sampling:
                reception_h, reception_qa = h, design_qa
            else:
                preparing_reception = True
                with threadpool_limits(limits=1):
                    reception_h, reception_solve_qa = model.evaluate(reception_projection, block_size=4)
                reception_qa = checked_qa(reception_h, reception_solve_qa)
            reception_publisher(actual, reception_h[64:], reception_projection.projected_mm[64:], reception_qa)
        except (IdentityChanged, IntegrityError):
            raise
        except Exception as error:
            # Reception is optional: a second-path numerical or cache-write
            # failure cannot invalidate the already qualified design field.
            # Cancellation is a BaseException and still propagates unchanged.
            design_qa['reception_preparation'] = {'status': 'unavailable',
                'error_type': type(error).__name__, 'message': str(error)}
    return h[64:], actual, float(np.linalg.norm(points - actual, axis=1).max()), design_qa
