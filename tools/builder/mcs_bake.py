"""Offline MeshCombineStudio CombineAll bake (tools/downgrade/unity/MeshCombineBake.cs).

Bakes active, enabled MeshCombiners with combineInRuntime=1 and combineOnStart=1 at build time,
producing combined meshes under a 'Cells' child of the combiner, disabling source MeshRenderers,
recording foundObjects on MeshCombinerData for Pass 30 (MeshCombineStrip), and setting
combineInRuntime=0 / combined=1 so MeshCombineStudio does not combine again at runtime.
"""

import math

import merge_analysis as ma
import numpy as np
import scene_passes as sp
from common import log

from vitakit.builder import mesh_ops as mo
from vitakit.builder import scene_edit as se


def _mcs_condition_key(g: se.SceneGraph, mr_doc, go_id: int, mat_ref, rel_mesh, cond: dict):
    parts = [mo.mesh_channels_str(rel_mesh)]
    if se.as_bool(cond.get('sameMaterial'), True):
        parts.append(str(mo.mesh_key(mat_ref)))
    if se.as_bool(cond.get('sameShadowCastingMode'), True):
        parts.append(str(mr_doc.fields.get('m_CastShadows', '1')))
    if se.as_bool(cond.get('sameReceiveShadows'), True):
        parts.append(str(mr_doc.fields.get('m_ReceiveShadows', '1')))
    if se.as_bool(cond.get('sameLightProbeUsage'), True):
        parts.append(str(mr_doc.fields.get('m_LightProbeUsage', '1')))
    if se.as_bool(cond.get('sameReflectionProbeUsage'), True):
        parts.append(str(mr_doc.fields.get('m_ReflectionProbeUsage', '1')))
    if se.as_bool(cond.get('sameLayer'), True):
        parts.append(str(g.layer_of(go_id)))
    if se.as_bool(cond.get('sameMotionVectorGenerationMode'), False):
        parts.append(str(mr_doc.fields.get('m_MotionVectors', '1')))
    if se.as_bool(cond.get('sameStaticEditorFlags'), False):
        parts.append(str(g.by_id[go_id].fields.get('m_StaticEditorFlags', '0')))
    return '|'.join(parts)


def mesh_combine_bake(g: se.SceneGraph, mesh_cache=None):
    """Offline CrowMeshCombineBake (tools/downgrade/unity/MeshCombineBake.cs): CullHidden + CombineAll."""
    combiners = [d for d in g.sc.docs if d.class_id == 114 and g.script_name(d) == 'MeshCombiner']
    if not combiners:
        return
    sp.cull_hidden(g)
    if mesh_cache is None:
        mesh_cache = {}
    attr_cache = {}
    wcache = {}

    try:
        cached_script = g.script_ref('CachedComponents', 'MeshCombineStudio', 'MeshCombineStudio.Runtime.dll')
    except KeyError:
        cached_script = None

    baked = later = empty = meshes_made = unreadable = 0
    verts_before = verts_after = 0

    for c in combiners:
        f = c.fields
        if not se.as_bool(f.get('combineInRuntime'), False):
            continue
        cgo = se.as_int(f['m_GameObject']['fileID'])
        if (
            not se.as_bool(f.get('m_Enabled'), True)
            or not g.active_in_hierarchy(cgo)
            or not se.as_bool(f.get('combineOnStart'), False)
        ):
            later += 1
            continue
        parents = ma.mcs_search_parents(g, c)
        if not parents:
            empty += 1
            continue

        seen_tr = set()
        valid_sources = []
        for pgo in parents:
            ptr = g.tr_of_go.get(pgo, 0)
            if not ptr:
                continue
            for tid in g.subtree_transforms(ptr):
                if tid in seen_tr:
                    continue
                seen_tr.add(tid)
                if not ma.mcs_valid_object(g, c, tid, mesh_cache, wcache):
                    continue
                gid = se.as_int(g.by_id[tid].fields['m_GameObject']['fileID'])
                mr = g.component(gid, 23)
                mf = g.component(gid, 33)
                mkey = mo.mesh_key(mf.fields.get('m_Mesh'))
                rel = mo.load_mesh_release(g, mkey, mesh_cache)
                if rel is None:
                    continue
                mats = mr.fields.get('m_Materials') or []
                if len(mats) != len(rel['m_SubMeshes']):
                    continue
                valid_sources.append((mr, mf, tid, gid, mkey, rel))

        if not valid_sources:
            empty += 1
            continue

        combine_mode = se.as_int(f.get('combineMode', 0))  # 0=StaticObjects, 1=DynamicObjects
        cell_size = max(1.0, se.as_float(f.get('cellSize', 32)))
        co = f.get('cellOffset') or {}
        cell_off = np.array(
            [se.as_float(co.get('x')), se.as_float(co.get('y')), se.as_float(co.get('z'))],
            dtype=np.float64,
        )
        obj_center = se.as_int((f.get('searchOptions') or {}).get('objectCenter', 0))
        cond = f.get('combineConditionSettings') or {}
        use_vlim = se.as_bool(f.get('useVertexOutputLimit'), False)
        vlim = min(65000, se.as_int(f.get('vertexOutputLimit', 64000))) if use_vlim else 65000
        make_unreadable = se.as_bool(f.get('makeMeshesUnreadable'), True)
        add_colliders = se.as_bool(f.get('addMeshColliders'), False)
        exclude_single = se.as_bool(f.get('excludeSingleMeshes'), False)

        groups = {}
        for mr, mf, tid, gid, mkey, rel in valid_sources:
            if combine_mode == 0:
                if obj_center == 1:
                    pt = g.world_matrix(tid, wcache)[:3, 3]
                else:
                    bmin, bmax = mo.renderer_world_bounds(g, tid, rel, wcache)
                    pt = (bmin + bmax) * 0.5
                cell = (
                    math.floor((pt[0] - cell_off[0]) / cell_size),
                    math.floor((pt[1] - cell_off[1]) / cell_size),
                    math.floor((pt[2] - cell_off[2]) / cell_size),
                )
            else:
                cell = (0, 0, 0)
            for s, mat_ref in enumerate(mr.fields.get('m_Materials') or []):
                if mo.mesh_key(mat_ref) is None:
                    continue
                gkey = (cell, _mcs_condition_key(g, mr, gid, mat_ref, rel, cond))
                groups.setdefault(gkey, []).append((mr, mf, tid, gid, mkey, rel, s, mat_ref))

        ctr = g.tr_of_go[cgo]
        if combine_mode == 0:
            c_world = g.world_matrix(ctr, wcache)
            cpos, crot, cscl = se.decompose_trs(np.linalg.inv(c_world))
            cells_go, cells_tr = g.add_game_object(
                'Cells', parent_tr=ctr, local_pos=cpos, local_rot=crot, local_scale=cscl
            )
            target_inv = np.eye(4, dtype=np.float64)
        else:
            cells_go, cells_tr = g.add_game_object('Cells', parent_tr=ctr)
            target_inv = np.linalg.inv(g.world_matrix(ctr, wcache))

        combined_sources = set()
        found_entries = []
        created_any = False

        for (cell, _ckey), items in groups.items():
            uniq_mrs = {it[0].file_id for it in items}
            if exclude_single and len(uniq_mrs) < 2:
                continue
            chunks = []
            cur_chunk = []
            cur_verts = 0
            for it in items:
                vc = int(it[5]['m_VertexData']['m_VertexCount'])
                if cur_chunk and cur_verts + vc > vlim:
                    chunks.append(cur_chunk)
                    cur_chunk = []
                    cur_verts = 0
                cur_chunk.append(it)
                cur_verts += vc
            if cur_chunk:
                chunks.append(cur_chunk)

            for chunk in chunks:
                first_mr, _first_mf, _first_tid, first_gid, _first_mkey, first_rel, _first_s, _first_mat = chunk[0]
                ch_str = mo.mesh_channels_str(first_rel)
                slot_args = [(it[2], it[5], it[4], it[6], it[7]) for it in chunk]
                mesh_name = f'Combined Mesh {cell[0]}_{cell[1]}_{cell[2]}'
                rel_out, mat_order, v_out, _b_out = mo.combine_slot_meshes(
                    mesh_name,
                    slot_args,
                    target_inv,
                    ch_str,
                    attr_cache,
                    wcache,
                    g,
                    readable=(not make_unreadable) or add_colliders,
                )
                if rel_out is None:
                    continue
                mesh_fid = g.sc.add_synthetic(43, rel_out)
                c_go, c_tr = g.add_game_object(
                    mesh_name,
                    parent_tr=cells_tr.file_id,
                    layer=g.layer_of(first_gid),
                )
                mf_doc = g.add_component(c_go.file_id, 33, 'MeshFilter', se.make_mesh_filter_fields(mesh_fid))
                mr_doc = g.add_component(
                    c_go.file_id, 23, 'MeshRenderer', se.make_mesh_renderer_fields(first_mr.fields, mat_order)
                )
                if add_colliders:
                    g.add_component(
                        c_go.file_id,
                        64,
                        'MeshCollider',
                        {
                            'm_Enabled': '1',
                            'm_Material': {'fileID': '0'},
                            'm_IsTrigger': '0',
                            'm_Convex': '0',
                            'm_CookingOptions': '14',
                            'm_SkinWidth': '0.01',
                            'm_Mesh': {'fileID': str(mesh_fid)},
                        },
                    )
                if cached_script is not None:
                    g.add_monobehaviour(
                        c_go.file_id,
                        cached_script,
                        {
                            'go': {'fileID': str(c_go.file_id)},
                            't': {'fileID': str(c_tr.file_id)},
                            'mr': {'fileID': str(mr_doc.file_id)},
                            'mf': {'fileID': str(mf_doc.file_id)},
                            'garbageCollectMesh': {'fileID': '0'},
                        },
                    )
                meshes_made += 1
                if make_unreadable and not add_colliders:
                    unreadable += 1
                verts_after += v_out
                created_any = True
                for it in chunk:
                    mr_src, mf_src = it[0], it[1]
                    if mr_src.file_id not in combined_sources:
                        combined_sources.add(mr_src.file_id)
                        mr_src.fields['m_Enabled'] = '0'
                        verts_before += int(it[5]['m_VertexData']['m_VertexCount'])
                        found_entries.append(
                            {'mr': {'fileID': str(mr_src.file_id)}, 'mf': {'fileID': str(mf_src.file_id)}}
                        )

        if not created_any:
            g.destroy_go(cells_go.file_id)
            empty += 1
            continue

        f['combineInRuntime'] = '0'
        f['combined'] = '1'
        f['combineTime'] = '0'
        f['combinedActive'] = '1'
        f['activeOriginal'] = '0'
        f['originalTotalVertices'] = str(verts_before)
        f['newTotalVertices'] = str(verts_after)

        dref = f.get('data')
        data_doc = g.by_id.get(se.local_fid(dref)) if isinstance(dref, dict) else None
        if data_doc is None:
            data_doc = next(
                (
                    g.by_id[cid]
                    for cid in g.comps_of_go.get(cgo, ())
                    if cid in g.by_id and g.script_name(g.by_id[cid]) == 'MeshCombinerData'
                ),
                None,
            )
        if data_doc is not None:
            data_doc.fields.setdefault('foundObjects', []).extend(found_entries)
        baked += 1

    if baked + later + empty > 0:
        log(
            f'BUILDER_MCS {g.name} baked={baked} later={later} empty={empty} '
            f'meshes={meshes_made} unreadable={unreadable} vertices={verts_before}->{verts_after}'
        )
