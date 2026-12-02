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


def combine_slot_meshes(
    name: str,
    slots: list[tuple],
    target_inv_mat: np.ndarray,
    channels_str: str,
    attr_cache: dict,
    wcache: dict,
    g: sp.SceneGraph,
    readable: bool = False,
):
    """Combine a list of (tr_id, rel_mesh, mkey, submesh_idx, mat_ref) into one release Mesh dict.

    Returns (mesh_release_dict, used_mat_refs, vert_count, byte_count).
    """
    has_n = 'n' in channels_str
    has_t = 't' in channels_str
    has_c = 'c' in channels_str
    has_0 = '0' in channels_str
    has_1 = '1' in channels_str

    mat_order: list = []
    mat_key_to_idx: dict = {}
    sub_indices: list[list[np.ndarray]] = []

    pos_parts: list[np.ndarray] = []
    nrm_parts: list[np.ndarray] = []
    tan_parts: list[np.ndarray] = []
    col_parts: list[np.ndarray] = []
    uv0_parts: list[np.ndarray] = []
    uv1_parts: list[np.ndarray] = []
    v_offset = 0

    for tr_id, rel_mesh, mkey, sub_idx, mat_ref in slots:
        attrs = attr_cache.get(mkey)
        if attrs is None:
            attrs = sp.mesh_extract_attrs(rel_mesh)
            attr_cache[mkey] = attrs
        pos, nrm, tan, col, uv0, uv1, subs, topos, _ch = attrs
        if pos is None or sub_idx >= len(subs) or topos[sub_idx] != 0:
            continue
        src_idx = subs[sub_idx]
        if len(src_idx) < 3:
            continue
        src_idx = src_idx[: (len(src_idx) // 3) * 3]
        # Remap only referenced vertices of this submesh (preserving first-appearance order)
        uniq, first_pos = np.unique(src_idx, return_index=True)
        order = np.argsort(first_pos)
        used_verts = uniq[order]
        local_map = np.empty(len(pos), dtype=np.int32)
        local_map[used_verts] = np.arange(len(used_verts), dtype=np.int32)
        remapped = local_map[src_idx] + v_offset

        wmat = g.world_matrix(tr_id, wcache)
        mat = target_inv_mat @ wmat
        lin = mat[:3, :3]
        det = float(np.linalg.det(lin))
        flip = det < 0.0

        p_sub = pos[used_verts].astype(np.float64)
        p_out = (p_sub @ lin.T + mat[:3, 3]).astype(np.float32)
        pos_parts.append(p_out)

        if has_n:
            if nrm is not None and len(nrm) == len(pos):
                try:
                    nmat = np.linalg.inv(lin).T
                except np.linalg.LinAlgError:
                    nmat = np.eye(3, dtype=np.float64)
                n_out = nrm[used_verts].astype(np.float64) @ nmat.T
                nl = np.linalg.norm(n_out, axis=1, keepdims=True)
                n_out = np.where(nl > 1e-12, n_out / np.where(nl > 1e-12, nl, 1.0), 0.0).astype(np.float32)
            else:
                n_out = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(used_verts), 1))
            nrm_parts.append(n_out)

        if has_t:
            if tan is not None and len(tan) == len(pos):
                t_sub = tan[used_verts]
                td = t_sub[:, :3].astype(np.float64) @ lin.T
                tl = np.linalg.norm(td, axis=1, keepdims=True)
                td = np.where(tl > 1e-12, td / np.where(tl > 1e-12, tl, 1.0), 0.0).astype(np.float32)
                tw = (-t_sub[:, 3:4]) if flip else t_sub[:, 3:4]
                t_out = np.concatenate([td, tw.astype(np.float32)], axis=1)
            else:
                t_out = np.tile(np.array([[1.0, 0.0, 0.0, 1.0]], dtype=np.float32), (len(used_verts), 1))
            tan_parts.append(t_out)

        if has_c:
            if col is not None and len(col) == len(pos):
                col_parts.append(col[used_verts])
            else:
                col_parts.append(np.full((len(used_verts), 4), 255, dtype=np.uint8))

        if has_0:
            if uv0 is not None and len(uv0) == len(pos):
                uv0_parts.append(uv0[used_verts])
            else:
                uv0_parts.append(np.zeros((len(used_verts), 2), dtype=np.float32))

        if has_1:
            if uv1 is not None and len(uv1) == len(pos):
                uv1_parts.append(uv1[used_verts])
            else:
                uv1_parts.append(np.zeros((len(used_verts), 2), dtype=np.float32))

        if flip:
            t3 = remapped.reshape(-1, 3).copy()
            t3[:, [1, 2]] = t3[:, [2, 1]]
            remapped = t3.ravel()

        mk = sp.mesh_key(mat_ref)
        mi = mat_key_to_idx.get(mk)
        if mi is None:
            mi = len(mat_order)
            mat_key_to_idx[mk] = mi
            mat_order.append(mat_ref)
            sub_indices.append([])
        sub_indices[mi].append(remapped)
        v_offset += len(used_verts)

    if v_offset == 0:
        return None, [], 0, 0

    all_pos = np.concatenate(pos_parts, axis=0)
    all_nrm = np.concatenate(nrm_parts, axis=0) if has_n else None
    all_tan = np.concatenate(tan_parts, axis=0) if has_t else None
    all_col = np.concatenate(col_parts, axis=0) if has_c else None
    all_uv0 = np.concatenate(uv0_parts, axis=0) if has_0 else None
    all_uv1 = np.concatenate(uv1_parts, axis=0) if has_1 else None
    all_subs = [np.concatenate(parts, axis=0) for parts in sub_indices]
    total_idx = sum(len(s) for s in all_subs)
    stride = (
        12
        + (12 if has_n else 0)
        + (16 if has_t else 0)
        + (4 if has_c else 0)
        + (8 if has_0 else 0)
        + (8 if has_1 else 0)
    )
    byte_count = v_offset * stride + total_idx * (4 if v_offset > 65535 else 2)
    rel = sp.make_mesh_release_full(
        name,
        all_pos,
        all_subs,
        normals=all_nrm,
        tangents=all_tan,
        colors=all_col,
        uv0=all_uv0,
        uv1=all_uv1,
        readable=readable,
    )
    return rel, mat_order, v_offset, byte_count


def make_mesh_renderer_fields(mr_template_fields: dict, mat_refs: list) -> dict:
    """Create MeshRenderer YAML fields copying shadow/probe settings from a source renderer."""
    return {
        'm_ObjectHideFlags': '0',
        'm_PrefabParentObject': {'fileID': '0'},
        'm_PrefabInternal': {'fileID': '0'},
        'm_Enabled': '1',
        'm_CastShadows': str(mr_template_fields.get('m_CastShadows', '1')),
        'm_ReceiveShadows': str(mr_template_fields.get('m_ReceiveShadows', '1')),
        'm_DynamicOccludee': str(mr_template_fields.get('m_DynamicOccludee', '1')),
        'm_MotionVectors': str(mr_template_fields.get('m_MotionVectors', '1')),
        'm_LightProbeUsage': str(mr_template_fields.get('m_LightProbeUsage', '1')),
        'm_ReflectionProbeUsage': str(mr_template_fields.get('m_ReflectionProbeUsage', '1')),
        'm_RenderingLayerMask': str(mr_template_fields.get('m_RenderingLayerMask', '4294967295')),
        'm_Materials': [dict(m) for m in mat_refs],
        'm_StaticBatchInfo': {'firstSubMesh': '0', 'subMeshCount': '0'},
        'm_StaticBatchRoot': {'fileID': '0'},
        'm_ProbeAnchor': {'fileID': '0'},
        'm_LightProbeVolumeOverride': {'fileID': '0'},
        'm_ScaleInLightmap': '1',
        'm_PreserveUVs': '0',
        'm_IgnoreNormalsForChartDetection': '0',
        'm_ImportantGI': '0',
        'm_StitchLightmapSeams': '0',
        'm_SelectedEditorRenderState': '3',
        'm_MinimumChartSize': '4',
        'm_AutoUVMaxDistance': '0.5',
        'm_AutoUVMaxAngle': '89',
        'm_LightmapParameters': {'fileID': '0'},
        'm_SortingLayerID': str(mr_template_fields.get('m_SortingLayerID', '0')),
        'm_SortingLayer': str(mr_template_fields.get('m_SortingLayer', '0')),
        'm_SortingOrder': str(mr_template_fields.get('m_SortingOrder', '0')),
    }


def make_mesh_filter_fields(mesh_fid: int) -> dict:
    return {
        'm_ObjectHideFlags': '0',
        'm_PrefabParentObject': {'fileID': '0'},
        'm_PrefabInternal': {'fileID': '0'},
        'm_Mesh': {'fileID': str(mesh_fid)},
    }


def _mcs_condition_key(g: sp.SceneGraph, mr_doc, go_id: int, mat_ref, rel_mesh, cond: dict):
    parts = [sp.mesh_channels_str(rel_mesh)]
    if ma.as_bool(cond.get('sameMaterial'), True):
        parts.append(str(sp.mesh_key(mat_ref)))
    if ma.as_bool(cond.get('sameShadowCastingMode'), True):
        parts.append(str(mr_doc.fields.get('m_CastShadows', '1')))
    if ma.as_bool(cond.get('sameReceiveShadows'), True):
        parts.append(str(mr_doc.fields.get('m_ReceiveShadows', '1')))
    if ma.as_bool(cond.get('sameLightProbeUsage'), True):
        parts.append(str(mr_doc.fields.get('m_LightProbeUsage', '1')))
    if ma.as_bool(cond.get('sameReflectionProbeUsage'), True):
        parts.append(str(mr_doc.fields.get('m_ReflectionProbeUsage', '1')))
    if ma.as_bool(cond.get('sameLayer'), True):
        parts.append(str(g.layer_of(go_id)))
    if ma.as_bool(cond.get('sameMotionVectorGenerationMode'), False):
        parts.append(str(mr_doc.fields.get('m_MotionVectors', '1')))
    if ma.as_bool(cond.get('sameStaticEditorFlags'), False):
        parts.append(str(g.by_id[go_id].fields.get('m_StaticEditorFlags', '0')))
    return '|'.join(parts)


def mesh_combine_bake(g: sp.SceneGraph, mesh_cache=None):
    """Offline CrowMeshCombineBake (tools/downgrade/unity/MeshCombineBake.cs): CullHidden + CombineAll."""
    combiners = [d for d in g.sc.docs if d.class_id == 114 and g.script_name(d) == 'MeshCombiner']
    if not combiners:
        return
    sp.cull_hidden(g)
    if mesh_cache is None:
        mesh_cache = {}
    attr_cache = {}
    wcache = {}

    cached_script = None
    try:
        cached_script = g.script_ref('CachedComponents', 'MeshCombineStudio', 'MeshCombineStudio.Runtime.dll')
    except KeyError:
        cached_script = None

    baked = later = empty = meshes_made = unreadable = 0
    verts_before = verts_after = 0

    for c in combiners:
        f = c.fields
        if not ma.as_bool(f.get('combineInRuntime'), False):
            continue
        cgo = ma.as_int(f['m_GameObject']['fileID'])
        if (
            not ma.as_bool(f.get('m_Enabled'), True)
            or not g.active_in_hierarchy(cgo)
            or not ma.as_bool(f.get('combineOnStart'), False)
        ):
            later += 1
            continue
        parents = ma.mcs_search_parents(g, c)
        if not parents:
            empty += 1
            continue

        # Gather valid source MeshRenderers under search parents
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
                gid = ma.as_int(g.by_id[tid].fields['m_GameObject']['fileID'])
                mr = g.component(gid, 23)
                mf = g.component(gid, 33)
                mkey = sp.mesh_key(mf.fields.get('m_Mesh'))
                rel = sp.load_mesh_release(g, mkey, mesh_cache)
                if rel is None:
                    continue
                mats = mr.fields.get('m_Materials') or []
                if len(mats) != len(rel['m_SubMeshes']):
                    continue
                valid_sources.append((mr, mf, tid, gid, mkey, rel))

        if not valid_sources:
            empty += 1
            continue

        combine_mode = ma.as_int(f.get('combineMode', 0))  # 0=StaticObjects, 1=DynamicObjects
        cell_size = max(1.0, ma.as_float(f.get('cellSize', 32)))
        co = f.get('cellOffset') or {}
        cell_off = np.array(
            [ma.as_float(co.get('x')), ma.as_float(co.get('y')), ma.as_float(co.get('z'))],
            dtype=np.float64,
        )
        obj_center = ma.as_int((f.get('searchOptions') or {}).get('objectCenter', 0))
        cond = f.get('combineConditionSettings') or {}
        use_vlim = ma.as_bool(f.get('useVertexOutputLimit'), False)
        vlim = min(65000, ma.as_int(f.get('vertexOutputLimit', 64000))) if use_vlim else 65000
        make_unreadable = ma.as_bool(f.get('makeMeshesUnreadable'), True)
        add_colliders = ma.as_bool(f.get('addMeshColliders'), False)
        exclude_single = ma.as_bool(f.get('excludeSingleMeshes'), False)

        # Group slots by (cell, condition_key)
        groups = {}
        for mr, mf, tid, gid, mkey, rel in valid_sources:
            if combine_mode == 0:
                if obj_center == 1:
                    wmat = g.world_matrix(tid, wcache)
                    pt = wmat[:3, 3]
                else:
                    bmin, bmax = ma.renderer_world_bounds(g, tid, rel, wcache)
                    pt = (bmin + bmax) * 0.5
                cell = (
                    math.floor((pt[0] - cell_off[0]) / cell_size),
                    math.floor((pt[1] - cell_off[1]) / cell_size),
                    math.floor((pt[2] - cell_off[2]) / cell_size),
                )
            else:
                cell = (0, 0, 0)
            mats = mr.fields.get('m_Materials') or []
            for s, mat_ref in enumerate(mats):
                if sp.mesh_key(mat_ref) is None:
                    continue
                gkey = (cell, _mcs_condition_key(g, mr, gid, mat_ref, rel, cond))
                groups.setdefault(gkey, []).append((mr, mf, tid, gid, mkey, rel, s, mat_ref))

        ctr = g.tr_of_go[cgo]
        # Create 'Cells' container under combiner
        if combine_mode == 0:
            # Position Cells so its world transform is identity (matching MeshCombineStudio static cells)
            c_world = g.world_matrix(ctr, wcache)
            cells_local = np.linalg.inv(c_world)
            cpos, crot, cscl = sp.decompose_trs(cells_local)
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
            # Split into chunks of <= vlim vertices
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
                ch_str = sp.mesh_channels_str(first_rel)
                slot_args = [(it[2], it[5], it[4], it[6], it[7]) for it in chunk]
                mesh_name = f'Combined Mesh {cell[0]}_{cell[1]}_{cell[2]}'
                rel_out, mat_order, v_out, _b_out = combine_slot_meshes(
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
                mf_doc = g.add_component(c_go.file_id, 33, 'MeshFilter', make_mesh_filter_fields(mesh_fid))
                mr_doc = g.add_component(
                    c_go.file_id, 23, 'MeshRenderer', make_mesh_renderer_fields(first_mr.fields, mat_order)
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

        # Record foundObjects on MeshCombinerData so Pass 30 (MeshCombineStrip) can strip bare sources
        dref = f.get('data')
        data_doc = g.by_id.get(ma.local_fid(dref)) if isinstance(dref, dict) else None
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
