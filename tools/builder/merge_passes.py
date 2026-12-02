"""Offline Merge, MergeEnemies (Atlas/Flatten/Debris), MergeSplit, and PlayerMerge passes.

Direct offline YAML equivalents of:
  - tools/downgrade/compat/Merge.cs + unity/MergeScenes.cs
  - tools/downgrade/compat/MergeEnemies.cs + compat/EnemyRebuild.cs
  - tools/downgrade/compat/MergeSplit.cs
  - tools/downgrade/compat/PlayerMerge.cs + unity/PlayerMerge.cs
"""

import collections
import math
import os
from pathlib import Path

import mcs_bake as mcs
import merge_analysis as ma
import numpy as np
import scene_passes as sp
from common import log

from vitakit.builder import textures, unityyaml

# --------------------------------------------------------------------------- Constants

CELL_SIZE = 8.0
MAX_PART_VERTICES = 500
MAX_BYTES = 1536 << 10
MAX_VERTICES = 65000
ENEMY_MAX_BYTES = 8 << 20
ENEMY_MAX_PART_VERTICES = 4000

UI_LAYER = 5

# MergeSplit constants
BIG_MOVER = 1000
MIN_SPLIT_ROOT = 1000
MIN_SPLIT = 32
SPLIT_SWITCHES = {
    'ActivateGameObject',
    'ActivateChildren',
    'PMGlobalBoolToState',
    'RandomNumberEnabled',
    'LightFlicker',
    'DeactivateSelf',
    'RandomVariant',
    'PlaySourceThenDeactivate',
}
MOVER_REASONS = {
    'SetPosition',
    'SetRotation',
    'SetScale',
    'Rotate',
    'LookAt',
    'SmoothLookAt',
    'SmoothLookAt2d',
    'SmoothLookAtDirection',
    'SmoothLookAtWithLimit',
    'MoveTowards',
    'SetRandomRotation',
    'SpinGameObject',
    'SetRotationEveryFrame',
    'RotateAroundAxis',
    'RotationAnimationScript',
    'ScaleAnimationScript',
    'PositionAnimationScript',
    'TransformLock',
    'SetProperty:position',
    'SetProperty:localPosition',
    'SetProperty:rotation',
    'SetProperty:localRotation',
    'SetProperty:eulerAngles',
    'SetProperty:localEulerAngles',
    'SetProperty:localScale',
}

# MergeEnemies constants
LIT_KEYWORDS = (
    '_ALPHATEST_ON',
    '_ALPHABLEND_ON',
    '_ALPHAPREMULTIPLY_ON',
    '_EMISSION',
    '_METALLICGLOSSMAP',
    '_DETAIL_MULX2',
    '_SPECULARHIGHLIGHTS_OFF',
    '_GLOSSYREFLECTIONS_OFF',
)
ATLAS_KEYWORDS = {
    '_ALPHATEST_ON',
    '_METALLICGLOSSMAP',
    '_DETAIL_MULX2',
    '_SPECULARHIGHLIGHTS_OFF',
    '_GLOSSYREFLECTIONS_OFF',
}
TILE_PAD = 2
MAX_TILE = 512
MAX_ATLAS = 2048

STILL_REASONS = {
    'ActivateGameObject',
    'ActivateGameObjectRecursive',
    'DestroyObject',
    'DestroySelf',
    'RandomVariant',
    'RandomNumberEnabled',
    'PMGlobalBoolToState',
    'LightFlicker',
    'DeactivateSelf',
    'PlaySourceThenDeactivate',
    'ActivateComponent',
    'DestroyComponent',
    'SetMaterial',
    'SetRandomMaterial',
    'RandomMaterial',
    'DeactivateRenderer',
    'SetProperty',
    'MeshCombiner',
    'ParticleSystem',
    'SkinnedMeshRenderer',
    'VideoPlayer',
    'UnityEngine_Video_VideoPlayer',
    'PlaySourceOnCollisionEnter',
}

SCRIPT_SWITCHES = {
    'RandomVariant',
    'RandomNumberEnabled',
    'PMGlobalBoolToState',
    'LightFlicker',
    'PlaySourceThenDeactivate',
}


def _env(name: str, fallback: str) -> str:
    v = os.environ.get(name, '')
    return v or fallback


def _fmt_float_r(v: float) -> str:
    return f'{float(v):.9g}'


def _draw_key(g: sp.SceneGraph, anchor_tr: int, mr_doc) -> str:
    go_id = ma.as_int(mr_doc.fields['m_GameObject']['fileID'])
    f = mr_doc.fields
    return (
        f'{anchor_tr}|{g.layer_of(go_id)}|{ma.as_int(f.get("m_CastShadows", 1))}|'
        f'{ma.as_bool(f.get("m_ReceiveShadows"), True)}|'
        f'{ma.as_int(f.get("m_LightProbeUsage", 1))}|{ma.as_int(f.get("m_ReflectionProbeUsage", 1))}'
    )


def _sqr_dist_aabb_point(bmin: np.ndarray, bmax: np.ndarray, pt: np.ndarray) -> float:
    clamped = np.clip(pt, bmin, bmax)
    d = pt - clamped
    return float(np.dot(d, d))


def _estimate_group(slots) -> int:
    total = 0
    for s in slots:
        rel = s['rel']
        vc = int(rel['m_VertexData']['m_VertexCount'])
        ic = int(rel['m_SubMeshes'][s['sub']]['indexCount'])
        total += min(vc, ic) * 40 + ic * 2
    return total


# --------------------------------------------------------------------------- Shared Build & DropMeshes


def _build_group(
    g: sp.SceneGraph,
    slots: list[dict],
    attr_cache: dict,
    wcache: dict,
    merged_script: dict,
    record_poses: bool,
    mat_name_cache: dict,
):
    """Offline equivalent of Merge.Build(scene, group, out vertexTotal, out byteTotal)."""
    first = slots[0]
    anchor_tr = first['anchor']
    to_anchor = np.linalg.inv(g.world_matrix(anchor_tr, wcache)) if anchor_tr else np.eye(4, dtype=np.float64)
    ch_str = sp.mesh_channels_str(first['rel'])

    # Chunk slots so each mesh stays <= MAX_VERTICES (65,000)
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    cur_verts = 0
    for s in slots:
        rel = s['rel']
        mkey = s['mkey']
        attrs = attr_cache.get(mkey)
        if attrs is None:
            attrs = sp.mesh_extract_attrs(rel)
            attr_cache[mkey] = attrs
        src = attrs[6][s['sub']]
        n_uniq = len(np.unique(src)) if len(src) else 0
        if n_uniq > MAX_VERTICES:
            continue
        if cur and cur_verts + n_uniq > MAX_VERTICES:
            chunks.append(cur)
            cur = []
            cur_verts = 0
        cur.append(s)
        cur_verts += n_uniq
    if cur:
        chunks.append(cur)

    created_gos = []
    vert_total = byte_total = 0
    first_mat_name = mat_name_cache.get(sp.mesh_key(first['mat_ref']), 'Material')

    for chunk in chunks:
        slot_args = [(s['tr'], s['rel'], s['mkey'], s['sub'], s['mat_ref']) for s in chunk]
        uniq_mats = len({sp.mesh_key(s['mat_ref']) for s in chunk})
        mesh_name = f'CrowMerged {first_mat_name}' + (f' +{uniq_mats - 1}' if uniq_mats > 1 else '')
        rel_mesh, mat_order, v_out, b_out = mcs.combine_slot_meshes(
            mesh_name,
            slot_args,
            to_anchor,
            ch_str,
            attr_cache,
            wcache,
            g,
            readable=False,
        )
        if rel_mesh is None:
            continue
        mesh_fid = g.sc.add_synthetic(43, rel_mesh)
        first_go_id = ma.as_int(first['mr'].fields['m_GameObject']['fileID'])
        go_doc, _tr_doc = g.add_game_object('CrowMerged', parent_tr=anchor_tr, layer=g.layer_of(first_go_id))
        g.add_component(go_doc.file_id, 33, 'MeshFilter', mcs.make_mesh_filter_fields(mesh_fid))
        g.add_component(
            go_doc.file_id, 23, 'MeshRenderer', mcs.make_mesh_renderer_fields(first['mr'].fields, mat_order)
        )
        seen_mr = set()
        parts_list = []
        poses_list = []
        for s in chunk:
            mrid = s['mr'].file_id
            if mrid in seen_mr:
                continue
            seen_mr.add(mrid)
            parts_list.append({'fileID': str(mrid)})
            if record_poses:
                rel_mat = to_anchor @ g.world_matrix(s['tr'], wcache)
                poses_list.append(sp.matrix_to_yaml(rel_mat))
        g.add_monobehaviour(
            go_doc.file_id,
            merged_script,
            {'parts': parts_list, 'poses': poses_list},
        )
        created_gos.append(go_doc.file_id)
        vert_total += v_out
        byte_total += b_out

    return created_gos, vert_total, byte_total


def _drop_meshes(g: sp.SceneGraph, merged_mr_ids: set[int], mesh_cache: dict) -> tuple[int, int]:
    """Offline equivalent of Merge.DropMeshes."""
    users: dict = {}
    kept: set = set()
    for d in g.sc.docs:
        if d.class_id == 33:
            mkey = sp.mesh_key(d.fields.get('m_Mesh'))
            if mkey is None:
                continue
            go_id = ma.as_int(d.fields['m_GameObject']['fileID'])
            mr = g.component(go_id, 23)
            if mr is None or mr.file_id not in merged_mr_ids:
                kept.add(mkey)
            else:
                users.setdefault(mkey, []).append(d)
        elif d.class_id in {64, 199}:  # MeshCollider
            mkey = sp.mesh_key(d.fields.get('m_Mesh'))
            if mkey is not None:
                kept.add(mkey)
    dropped = drop_bytes = 0
    for mkey, filters in users.items():
        if mkey in kept:
            continue
        for mf in filters:
            mf.fields['m_Mesh'] = {'fileID': '0'}
        dropped += 1
        rel = mesh_cache.get(mkey)
        if rel is not None:
            drop_bytes += int(rel['m_VertexData']['m_VertexCount']) * 48
    return dropped, drop_bytes


# --------------------------------------------------------------------------- Enemy Strip, Flatten, Debris


def _idle_component(g: sp.SceneGraph, doc) -> bool:
    if doc.class_id != 114:
        return False
    name = g.script_name(doc)
    if not name:
        return False
    if name in ma.INERT_SCRIPTS and name != 'MeshCombiner':
        return True
    if name in (
        'RandomRotation',
        'RandomScale',
        'RandomPosition',
        'RandomMaterial',
        'RandomFlip',
        'RandomRotationState',
    ):
        return not ma.as_bool(doc.fields.get('onAwake'), True) and not ma.as_bool(doc.fields.get('onEnable'), True)
    return False


def _reasons(analysis: ma.Analysis, tr_id: int) -> list[str]:
    w = analysis.why.get(tr_id)
    return w.split('+') if w else []


def _strip_enemies(g: sp.SceneGraph, analysis: ma.Analysis, created_gos: list[int]) -> int:
    """Offline equivalent of Merge.Strip(scene, analysis, created)."""
    stripped = 0
    for go_id in created_gos:
        tr_id = g.tr_of_go.get(go_id, 0)
        if not tr_id or not analysis.in_enemy(tr_id):
            continue
        rec = next(
            (
                g.by_id[c]
                for c in g.comps_of_go.get(go_id, ())
                if c in g.by_id and g.script_name(g.by_id[c]) == 'MergedRenderer'
            ),
            None,
        )
        if rec is None:
            continue
        left = []
        for pref in rec.fields.get('parts') or []:
            mr_id = ma.local_fid(pref)
            mr = g.by_id.get(mr_id)
            if mr is None:
                continue
            pgo = ma.as_int(mr.fields['m_GameObject']['fileID'])
            ptr = g.tr_of_go.get(pgo, 0)
            if not ptr or pgo not in g.by_id:
                continue
            if _strip_blocker(g, pgo, ptr, analysis) is None:
                g.destroy_go(pgo, rebuild=False)
                stripped += 1
            else:
                left.append(pref)
        rec.fields['parts'] = left
    if stripped:
        g.flush_drops()
    return stripped


def _strip_blocker(g: sp.SceneGraph, go_id: int, tr_id: int, analysis: ma.Analysis) -> str | None:
    if g.children_of_tr.get(tr_id):
        return 'children'
    for cid in g.comps_of_go.get(go_id, ()):
        cd = g.by_id.get(cid)
        if cd is None:
            return 'missing'
        if cd.class_id in (4, 224, 33, 23):
            continue
        if cd.class_id != 114:
            return cd.class_name
        name = g.script_name(cd)
        if not name:
            return 'missing'
        if name in ma.INERT_SCRIPTS:
            continue
        if (
            name.startswith('Random')
            and not ma.as_bool(cd.fields.get('onAwake'), True)
            and not ma.as_bool(cd.fields.get('onEnable'), True)
        ):
            continue
        return name
    tag = g.tag_of(go_id)
    if tag not in ('Untagged', 'MeshCombineEnemy'):
        return f'tag:{tag}'
    go_name = str(g.by_id[go_id].fields.get('m_Name', ''))
    if go_name in analysis.names:
        return 'named'
    if tr_id in analysis.referenced:
        return 'referenced'
    if tr_id in analysis.marks:
        return 'marked'
    cur = g.parent_of_tr.get(tr_id, 0)
    while cur:
        mark = analysis.marks.get(cur, ma.Mark.NONE)
        if mark & (ma.Mark.NO_CHILD | ma.Mark.EXCLUDE):
            return 'parent'
        if cur in analysis.enemies:
            break
        cur = g.parent_of_tr.get(cur, 0)
    return None


def _is_identity_transform(tr_doc) -> bool:
    f = tr_doc.fields
    lp = f.get('m_LocalPosition') or {}
    lr = f.get('m_LocalRotation') or {}
    ls = f.get('m_LocalScale') or {}
    px, py, pz = ma.as_float(lp.get('x')), ma.as_float(lp.get('y')), ma.as_float(lp.get('z'))
    qw = ma.as_float(lr.get('w', 1.0))
    sx, sy, sz = ma.as_float(ls.get('x', 1.0)), ma.as_float(ls.get('y', 1.0)), ma.as_float(ls.get('z', 1.0))
    return (
        (px * px + py * py + pz * pz) < 1e-10
        and abs(abs(qw) - 1.0) < 1e-6
        and ((sx - 1.0) ** 2 + (sy - 1.0) ** 2 + (sz - 1.0) ** 2) < 1e-10
    )


def _driven(analysis: ma.Analysis, tr_id: int) -> bool:
    mark = analysis.marks.get(tr_id, ma.Mark.NONE)
    if not mark:
        return False
    if mark & ma.Mark.EXCLUDE:
        return True
    return any(r not in STILL_REASONS for r in _reasons(analysis, tr_id))


def _bare_for_flatten(g: sp.SceneGraph, go_id: int, drop: bool, merged_mr_ids: set[int]) -> bool:
    for cid in g.comps_of_go.get(go_id, ()):
        cd = g.by_id.get(cid)
        if cd is None:
            return False
        if cd.class_id in (4, 224):
            continue
        if cd.class_id == 23:
            if not drop or str(cd.fields.get('m_Enabled', '1')) != '0' or cid not in merged_mr_ids:
                return False
            continue
        if cd.class_id == 33:
            mr = g.component(go_id, 23)
            if (
                not drop
                or sp.mesh_key(cd.fields.get('m_Mesh')) is not None
                or mr is None
                or mr.file_id not in merged_mr_ids
            ):
                return False
            continue
        if cd.class_id != 114 or not _idle_component(g, cd):
            return False
    return True


def _flatten_enemies(
    g: sp.SceneGraph,
    analysis: ma.Analysis,
    referenced: set[int],
    merged_mr_ids: set[int],
    drop: bool,
) -> tuple[int, int]:
    """Offline equivalent of Merge.Flatten (on mode; ab records not needed for default builds)."""
    pivots = leaves = 0
    for enemy_tr in list(analysis.enemies):
        if enemy_tr not in g.by_id:
            continue
        all_trs = g.subtree_transforms(enemy_tr)
        guarded = set()
        for tid in all_trs:
            mark = analysis.marks.get(tid, ma.Mark.NONE)
            parent = g.parent_of_tr.get(tid, 0)
            if (mark & (ma.Mark.NO_CHILD | ma.Mark.EXCLUDE)) or (tid != enemy_tr and parent in guarded):
                guarded.add(tid)
        for tid in all_trs:
            if tid == enemy_tr or tid not in g.by_id:
                continue
            tr_doc = g.by_id[tid]
            go_id = ma.as_int(tr_doc.fields['m_GameObject']['fileID'])
            go_doc = g.by_id.get(go_id)
            if go_doc is None or not _bare_for_flatten(g, go_id, drop, merged_mr_ids):
                continue
            parent = g.parent_of_tr.get(tid, 0)
            if tid in analysis.marks or tid in referenced:
                continue
            if str(go_doc.fields.get('m_Name', '')) in analysis.names:
                continue
            if g.tag_of(go_id) not in ('Untagged', 'MeshCombineEnemy'):
                continue
            if parent in guarded:
                continue
            if any(r in ('ActivateChildren', 'DestroyChildren') for r in _reasons(analysis, parent)):
                continue
            if str(go_doc.fields.get('m_IsActive', '1')) == '0':
                continue
            children = list(g.children_of_tr.get(tid, ()))
            if children and not _is_identity_transform(tr_doc) and any(_driven(analysis, ch) for ch in children):
                continue
            # Save poses in case of skew rollback
            saved = []
            for ch in children:
                cf = g.by_id[ch].fields
                saved.append(
                    (
                        ch,
                        dict(cf.get('m_LocalPosition') or {}),
                        dict(cf.get('m_LocalRotation') or {}),
                        dict(cf.get('m_LocalScale') or {}),
                    )
                )
            sib_idx = g.sibling_index(tid)
            skewed = False
            for ch in children:
                sib_idx += 1
                if not g.set_parent(ch, parent, world_position_stays=True, sibling_index=sib_idx):
                    skewed = True
            if skewed:
                for ch, lp, lr, ls in saved:
                    g.set_parent(ch, tid, world_position_stays=False)
                    g.by_id[ch].fields['m_LocalPosition'] = lp
                    g.by_id[ch].fields['m_LocalRotation'] = lr
                    g.by_id[ch].fields['m_LocalScale'] = ls
                continue
            if children:
                pivots += 1
            else:
                leaves += 1
            g.destroy_go(go_id, rebuild=False)
    if pivots or leaves:
        g.flush_drops()
    return pivots, leaves


def _debris_enemies(g: sp.SceneGraph, analysis: ma.Analysis) -> tuple[int, int, int]:
    """Offline equivalent of Merge.Debris."""
    variant_scripts = []
    variants = set()
    for enemy_tr in analysis.enemies:
        if enemy_tr not in g.by_id:
            continue
        for tid in g.subtree_transforms(enemy_tr):
            gid = ma.as_int(g.by_id[tid].fields['m_GameObject']['fileID'])
            for cid in g.comps_of_go.get(gid, ()):
                cd = g.by_id.get(cid)
                if cd is not None and cd.class_id == 114 and g.script_name(cd) == 'RandomVariant':
                    variant_scripts.append(cd.file_id)
                    for v in cd.fields.get('variants') or []:
                        vtr = ma.ref_to_tr(g, v)
                        if vtr:
                            variants.add(vtr)

    parts, parents, siblings = [], [], []
    debris_transforms = 0

    def collect_tops(tr_id, out):
        for ch in g.children_of_tr.get(tr_id, ()):
            cgo = ma.as_int(g.by_id[ch].fields['m_GameObject']['fileID'])
            if str(g.by_id[cgo].fields.get('m_IsActive', '1')) == '0':
                out.append(ch)
            else:
                collect_tops(ch, out)

    for enemy_tr in analysis.enemies:
        if enemy_tr not in g.by_id:
            continue
        tops = []
        collect_tops(enemy_tr, tops)
        for top in tops:
            why = None
            below = g.subtree_transforms(top)
            top_parent = g.parent_of_tr.get(top, 0)
            up = top_parent
            while up and why is None:
                mark = analysis.marks.get(up, ma.Mark.NONE)
                if mark & (ma.Mark.NO_CHILD | ma.Mark.EXCLUDE):
                    why = 'guarded'
                else:
                    is_parent = up == top_parent
                    for r in _reasons(analysis, up):
                        if r == 'ActivateGameObjectRecursive' or (
                            is_parent and r in ('ActivateChildren', 'DestroyChildren')
                        ):
                            why = r
                            break
                if up == enemy_tr:
                    break
                up = g.parent_of_tr.get(up, 0)
            if why is None and len(below) < 2:
                why = 'single'
            if why is None:
                for t in below:
                    if t in variants:
                        why = 'variant'
                        break
                    mark = analysis.marks.get(t, ma.Mark.NONE)
                    if mark & ma.Mark.EXCLUDE:
                        why = 'excluded'
                        break
                    if any(r in SCRIPT_SWITCHES for r in _reasons(analysis, t)):
                        why = 'script'
                        break
                    tgid = ma.as_int(g.by_id[t].fields['m_GameObject']['fileID'])
                    if any(
                        cid in g.by_id
                        and g.by_id[cid].class_id == 114
                        and g.script_name(g.by_id[cid]) in SCRIPT_SWITCHES
                        for cid in g.comps_of_go.get(tgid, ())
                    ):
                        why = 'script'
                        break
            if why is not None:
                continue
            parts.append(top)
            parents.append(top_parent)
            siblings.append(g.sibling_index(top))
            debris_transforms += len(below)

    if not parts and not variant_scripts:
        return 0, 0, 0

    holder_go, holder_tr = g.add_game_object('CrowEnemyDebris', parent_tr=0)
    for part in parts:
        g.set_parent(part, holder_tr.file_id, world_position_stays=False)
    g.add_monobehaviour(
        holder_go.file_id,
        g.script_ref('EnemyDebrisHolder'),
        {
            'parts': [{'fileID': str(p)} for p in parts],
            'parents': [{'fileID': str(p)} for p in parents],
            'siblings': [str(s) for s in siblings],
            'variants': [{'fileID': str(v)} for v in variant_scripts],
        },
    )
    return len(parts), debris_transforms, len(variant_scripts)


# --------------------------------------------------------------------------- Baked Texture Atlas (Enemy & Player)


_variant_sets_cache: dict[Path, set[str] | None] = {}


def _load_variant_sets(project: Path) -> set[str] | None:
    if project in _variant_sets_cache:
        return _variant_sets_cache[project]
    vdir = project / 'Assets' / 'Resources' / 'CrowVita' / 'Variants'
    if not vdir.is_dir():
        _variant_sets_cache[project] = None
        return None
    sets = set()
    for p in vdir.rglob('*.mat'):
        docs = unityyaml.load(p)
        if not docs:
            continue
        kw = str(docs[0].fields.get('m_ShaderKeywords') or '').split()
        sets.add(' '.join(sorted(set(kw))))
    res = sets or None
    _variant_sets_cache[project] = res
    return res


def _keyword_set(keywords) -> str:
    return ' '.join(sorted({k for k in keywords if k in LIT_KEYWORDS}))


def _load_source_texture(g: sp.SceneGraph, tex_ref, tex_cache: dict):
    """Load source PNG/JPG texture as (rgba_f32, clamp_u, clamp_v, point, filter_mode), or (None, why)."""
    key = sp.mesh_key(tex_ref)
    if key is None:
        return None, None
    if key in tex_cache:
        return tex_cache[key]
    guid, _fid = key
    if guid is None:
        tex_cache[key] = (None, 'unreadable local texture')
        return tex_cache[key]
    asset = g.info.db.by_guid.get(guid)
    if asset is None:
        tex_cache[key] = (None, f'unreadable texture {guid}')
        return tex_cache[key]
    path = g.info.project / asset.path
    ext = path.suffix.lower()
    if ext not in ('.png', '.jpg', '.jpeg') or not path.is_file():
        tex_cache[key] = (None, f'unreadable texture {path.stem}')
        return tex_cache[key]
    meta_path = Path(f'{path}.meta')
    settings = textures.meta(meta_path) if meta_path.is_file() else {}
    ts = settings.get('textureSettings') or {}
    wrap_u = ma.as_int(ts.get('nWrapU', ts.get('wrapU', ts.get('wrapMode', 0))))
    wrap_v = ma.as_int(ts.get('nWrapV', ts.get('wrapV', ts.get('wrapMode', 0))))
    if wrap_u in (2, 3) or wrap_v in (2, 3):  # Mirror / MirrorOnce
        tex_cache[key] = (None, f'mirror texture {path.stem}')
        return tex_cache[key]
    filt = ma.as_int(ts.get('filterMode', 1))
    if filt < 0:
        filt = 1
    rgba_u8 = textures.load_rgba(path)  # bottom-row-first (H, W, 4) uint8
    rgba_f = rgba_u8.astype(np.float32) / 255.0
    val = ((rgba_f, wrap_u == 1, wrap_v == 1, filt == 0, filt), None)
    tex_cache[key] = val
    return val


def _sample_source_grid(src, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Vectorized Unity bilinear/point texture sampler on bottom-row-first (H, W, 4) float32 array."""
    rgba, clamp_u, clamp_v, point, _filt = src
    h, w = rgba.shape[:2]

    def wrap(i, n, clamp):
        return np.clip(i, 0, n - 1) if clamp else np.mod(i, n)

    if point:
        px = wrap(np.floor(u * w).astype(np.int64), w, clamp_u)
        py = wrap(np.floor(v * h).astype(np.int64), h, clamp_v)
        return rgba[py, px]
    x = u * w - 0.5
    y = v * h - 0.5
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = (x - x0)[..., None]
    fy = (y - y0)[..., None]
    xa = wrap(x0, w, clamp_u)
    xb = wrap(x0 + 1, w, clamp_u)
    ya = wrap(y0, h, clamp_v)
    yb = wrap(y0 + 1, h, clamp_v)
    a = rgba[ya, xa]
    b = rgba[ya, xb]
    c = rgba[yb, xa]
    d = rgba[yb, xb]
    return (a * (1.0 - fx) + b * fx) * (1.0 - fy) + (c * (1.0 - fx) + d * fx) * fy


def _up4(n: int) -> int:
    return (n + 3) & ~3


def _atlas_merged(
    g: sp.SceneGraph,
    scene_name: str,
    label: str,
    created_gos: list[int],
    ab: bool,
    shader_cache: dict,
    mesh_cache: dict,
    tex_cache: dict,
):
    """Offline equivalent of Merge.Atlas(sceneName, type, merged, ab) for enemies and player."""
    renderers = []
    for go_id in created_gos:
        if go_id not in g.by_id:
            continue
        mf = g.component(go_id, 33)
        mr = g.component(go_id, 23)
        if mf is None or mr is None:
            continue
        mkey = sp.mesh_key(mf.fields.get('m_Mesh'))
        if mkey is None:
            continue
        rel = sp.load_mesh_release(g, mkey, mesh_cache)
        if rel is None:
            continue
        mats = mr.fields.get('m_Materials') or []
        if len(mats) != len(rel['m_SubMeshes']):
            continue
        renderers.append((go_id, mf, mr, mkey, rel))
    if not renderers:
        return 0, 0, 0

    # Collect tiles (one per unique material key) and UV bounds
    tiles = {}
    submeshes_before = 0
    for _go_id, _mf, mr, _mkey, rel in renderers:
        mats = mr.fields.get('m_Materials') or []
        submeshes_before += len(mats)
        pos, _nrm, _tan, _col, uv0, _uv1, subs, _topos, _ch = sp.mesh_extract_attrs(rel)
        if uv0 is None or len(uv0) != len(pos):
            uv0 = np.zeros((len(pos), 2), dtype=np.float32)
        for s, mref in enumerate(mats):
            mk = sp.mesh_key(mref)
            if mk is None:
                continue
            tile = tiles.get(mk)
            if tile is None:
                tile = {
                    'mkey': mk,
                    'mref': mref,
                    'uv_min': np.array([math.inf, math.inf], dtype=np.float64),
                    'uv_max': np.array([-math.inf, -math.inf], dtype=np.float64),
                    'why': None,
                }
                tiles[mk] = tile
            idxs = subs[s]
            if len(idxs):
                uvs = uv0[idxs]
                tile['uv_min'] = np.minimum(tile['uv_min'], uvs.min(axis=0))
                tile['uv_max'] = np.maximum(tile['uv_max'], uvs.max(axis=0))

    # Prepare each tile
    for tile in tiles.values():
        if tile['uv_min'][0] > tile['uv_max'][0]:
            tile['why'] = 'no vertices'
            continue
        mrel = sp.clone_material_release(g, tile['mref'])
        if mrel is None:
            tile['why'] = 'no material'
            continue
        tile['mrel'] = mrel
        sname, sq = sp.shader_info(g, mrel.get('m_Shader'), shader_cache)
        if sname not in ('CrowVita/Lit', 'Standard'):
            tile['why'] = f'shader {sname}'
            continue
        custom_q = int(mrel.get('m_CustomRenderQueue', -1))
        rq = custom_q if custom_q != -1 else sq
        if rq > 2500:
            tile['why'] = 'queue'
            continue
        kws = [k for k in str(mrel.get('m_ShaderKeywords') or '').split() if k]
        other = next((k for k in kws if k not in ATLAS_KEYWORDS), None)
        if other is not None:
            tile['why'] = f'keyword {other}'
            continue
        sp_props = mrel['m_SavedProperties']
        floats = dict(sp_props['m_Floats'])
        colors = dict(sp_props['m_Colors'])
        texenvs = dict(sp_props['m_TexEnvs'])
        if floats.get('_Mode', 0.0) > 1.5:
            tile['why'] = 'blend mode'
            continue
        detailed = '_DETAIL_MULX2' in kws
        has_gloss = '_METALLICGLOSSMAP' in kws
        if detailed and floats.get('_UVSec', 0.0) > 0.5:
            tile['why'] = 'detail on uv1'
            continue
        if detailed and sp.mesh_key((texenvs.get('_DetailMask') or {}).get('m_Texture')) is not None:
            tile['why'] = 'detail mask'
            continue

        def st_of(prop, texenvs=texenvs):
            te = texenvs.get(prop) or {}
            sc = te.get('m_Scale') or {'x': 1.0, 'y': 1.0}
            of = te.get('m_Offset') or {'x': 0.0, 'y': 0.0}
            return (float(sc['x']), float(sc['y']), float(of['x']), float(of['y']))

        main_tex_ref = (texenvs.get('_MainTex') or {}).get('m_Texture')
        main_src, why = _load_source_texture(g, main_tex_ref, tex_cache)
        if why is not None:
            tile['why'] = why
            continue
        detail_src = None
        detail_st = (1.0, 1.0, 0.0, 0.0)
        if detailed:
            detail_src, why = _load_source_texture(
                g, (texenvs.get('_DetailAlbedoMap') or {}).get('m_Texture'), tex_cache
            )
            if why is not None:
                tile['why'] = why
                continue
            detail_st = st_of('_DetailAlbedoMap')
        gloss_src = None
        if has_gloss:
            gloss_src, why = _load_source_texture(
                g, (texenvs.get('_MetallicGlossMap') or {}).get('m_Texture'), tex_cache
            )
            if why is not None:
                tile['why'] = why
                continue

        col_d = colors.get('_Color') or {'r': 1.0, 'g': 1.0, 'b': 1.0, 'a': 1.0}
        main_st = st_of('_MainTex')
        filt = main_src[4] if main_src is not None else 1
        rest_kw = [k for k in kws if k not in ('_DETAIL_MULX2', '_METALLICGLOSSMAP')]
        cutout = '_ALPHATEST_ON' in kws

        def prop_str(pname, floats=floats):
            return _fmt_float_r(floats[pname]) if pname in floats else '-'

        tile.update(
            {
                'shader': sname,
                'rq': rq,
                'kws': kws,
                'detailed': detailed,
                'has_gloss': has_gloss,
                'main': main_src,
                'main_st': main_st,
                'detail': detail_src,
                'detail_st': detail_st,
                'gloss': gloss_src,
                'color': np.array(
                    [float(col_d['r']), float(col_d['g']), float(col_d['b']), float(col_d['a'])], dtype=np.float32
                ),
                'metallic': float(floats.get('_Metallic', 0.0)),
                'smoothness': float(floats.get('_Glossiness', 0.5)),
                'gloss_scale': float(floats.get('_GlossMapScale', 1.0)),
                'filter': filt,
                'key': (
                    f'{sname}|{rq}|{_keyword_set(rest_kw)}|'
                    f'{_fmt_float_r(floats.get("_Cutoff", 0.5)) if cutout else "-"}|'
                    f'{prop_str("_SrcBlend")}|{prop_str("_DstBlend")}|{prop_str("_ZWrite")}|{filt}'
                ),
            }
        )
        # Compute Grid
        grid_src = None
        grid_st = (0.0, 0.0, 0.0, 0.0)
        best_density = -1.0
        for opt_src, opt_st in ((main_src, main_st), (detail_src, detail_st), (gloss_src, main_st)):
            if opt_src is None:
                continue
            oh, ow = opt_src[0].shape[:2]
            dens = abs(opt_st[0] * ow * opt_st[1] * oh)
            if dens > best_density:
                best_density = dens
                grid_src = opt_src
                grid_st = opt_st
        tile['grid'] = grid_src
        tile['grid_st'] = grid_st
        if grid_src is None:
            tile['bx'] = tile['by'] = 0
            tile['w'] = tile['h'] = 1
        else:
            if grid_st[0] == 0.0 or grid_st[1] == 0.0:
                tile['why'] = 'zero st'
                continue
            gh, gw = grid_src[0].shape[:2]
            umin, umax = tile['uv_min'], tile['uv_max']
            s0 = min(umin[0] * grid_st[0], umax[0] * grid_st[0]) + grid_st[2]
            s1 = max(umin[0] * grid_st[0], umax[0] * grid_st[0]) + grid_st[2]
            t0 = min(umin[1] * grid_st[1], umax[1] * grid_st[1]) + grid_st[3]
            t1 = max(umin[1] * grid_st[1], umax[1] * grid_st[1]) + grid_st[3]
            bx = math.floor(s0 * gw + 1e-4)
            by = math.floor(t0 * gh + 1e-4)
            tw = max(1, math.ceil(s1 * gw - 1e-4) - bx)
            th = max(1, math.ceil(t1 * gh - 1e-4) - by)
            tile['bx'], tile['by'], tile['w'], tile['h'] = bx, by, tw, th
            if tw > MAX_TILE or th > MAX_TILE:
                tile['why'] = f'tile {tw}x{th}'

    # Common filter mode
    cands = [t for t in tiles.values() if t['why'] is None]
    if cands:
        common_filt = collections.Counter(t['filter'] for t in cands).most_common(1)[0][0]
        for t in cands:
            if t['filter'] != common_filt:
                t['why'] = f'filter {t["filter"]}'

    variant_sets = _load_variant_sets(g.info.project)
    groups: dict[str, list[dict]] = {}
    for t in tiles.values():
        if t['why'] is None:
            groups.setdefault(t['key'], []).append(t)

    atlas_tiles: list[dict] = []
    group_gloss: dict[str, bool] = {}
    for gkey, grp in groups.items():
        gloss = (
            any(t['has_gloss'] for t in grp)
            or len({(_fmt_float_r(t['metallic']), _fmt_float_r(t['smoothness'])) for t in grp}) > 1
        )
        kw_list = [k for k in grp[0]['kws'] if k not in ('_DETAIL_MULX2', '_METALLICGLOSSMAP')]
        if gloss:
            kw_list.append('_METALLICGLOSSMAP')
        kw_set = _keyword_set(kw_list)
        if variant_sets is not None and kw_set not in variant_sets:
            for t in grp:
                t['why'] = f'no variant {kw_set}'
            continue
        if len(grp) < 2 and not any(
            sum(
                1
                for mref in (mr.fields.get('m_Materials') or [])
                if sp.mesh_key(mref) in tiles and tiles[sp.mesh_key(mref)].get('key') == gkey
            )
            > 1
            for _go, _mf, mr, _mk, _rel in renderers
        ):
            for t in grp:
                t['why'] = 'alone'
            continue
        group_gloss[gkey] = gloss
        atlas_tiles.extend(grp)

    if not atlas_tiles:
        return 0, submeshes_before, submeshes_before

    # Shelf pack into power-of-two atlas
    order = sorted(atlas_tiles, key=lambda t: (-t['h'], -t['w']))
    width = height = 0
    side = 64
    while side <= MAX_ATLAS:
        x = y = row = 0
        fits = True
        for t in order:
            tw = _up4(t['w'] + 2 * TILE_PAD)
            th = _up4(t['h'] + 2 * TILE_PAD)
            if tw > side:
                fits = False
                break
            if x + tw > side:
                x = 0
                y += row
                row = 0
            t['x'] = x + TILE_PAD
            t['y'] = y + TILE_PAD
            x += tw
            row = max(row, th)
        used = y + row
        if fits and used <= side:
            width = side
            height = 4
            while height < used:
                height *= 2
            break
        side *= 2
    if not width:
        return 0, submeshes_before, submeshes_before

    alpha = any('_ALPHATEST_ON' in t['kws'] for t in atlas_tiles)
    any_gloss = any(group_gloss.values())
    albedo_img = np.zeros((height, width, 4), dtype=np.uint8)
    albedo_img[:, :, 3] = 255
    gloss_img = np.zeros((height, width, 4), dtype=np.uint8) if any_gloss else None

    for t in atlas_tiles:
        fw = _up4(t['w'] + 2 * TILE_PAD)
        fh = _up4(t['h'] + 2 * TILE_PAD)
        xs = np.arange(-TILE_PAD, fw - TILE_PAD, dtype=np.float64)
        ys = np.arange(-TILE_PAD, fh - TILE_PAD, dtype=np.float64)
        gx, gy = np.meshgrid(xs, ys)
        if t['grid'] is None:
            uv_mid = (t['uv_min'] + t['uv_max']) * 0.5 if t['uv_min'][0] <= t['uv_max'][0] else np.zeros(2)
            u = np.full_like(gx, uv_mid[0])
            v = np.full_like(gy, uv_mid[1])
        else:
            gh, gw = t['grid'][0].shape[:2]
            gs = t['grid_st']
            s_coord = (t['bx'] + gx + 0.5) / gw
            t_coord = (t['by'] + gy + 0.5) / gh
            u = (s_coord - gs[2]) / gs[0]
            v = (t_coord - gs[3]) / gs[1]
        ms = t['main_st']
        if t['main'] is None:
            main_c = np.ones((fh, fw, 4), dtype=np.float32)
        else:
            main_c = _sample_source_grid(t['main'], u * ms[0] + ms[2], v * ms[1] + ms[3])
        alb = main_c * t['color'][None, None, :]
        if t['detailed']:
            if t['detail'] is None:
                det_c = np.array([0.5, 0.5, 0.5, 1.0], dtype=np.float32)
            else:
                ds = t['detail_st']
                det_c = _sample_source_grid(t['detail'], u * ds[0] + ds[2], v * ds[1] + ds[3])
            alb[:, :, :3] *= det_c[..., :3] * 2.0
        alb_u8 = np.clip(np.round(alb * 255.0), 0, 255).astype(np.uint8)
        y0 = t['y'] - TILE_PAD
        x0 = t['x'] - TILE_PAD
        albedo_img[y0 : y0 + fh, x0 : x0 + fw] = alb_u8
        if gloss_img is not None:
            if t['has_gloss']:
                if t['gloss'] is None:
                    gc = np.ones((fh, fw, 4), dtype=np.float32)
                else:
                    gc = _sample_source_grid(t['gloss'], u * ms[0] + ms[2], v * ms[1] + ms[3])
                gl = np.zeros((fh, fw, 4), dtype=np.float32)
                gl[:, :, 0] = gc[:, :, 0]
                gl[:, :, 3] = gc[:, :, 3] * t['gloss_scale']
            else:
                gl = np.zeros((fh, fw, 4), dtype=np.float32)
                gl[:, :, 0] = t['metallic']
                gl[:, :, 3] = t['smoothness']
            gloss_img[y0 : y0 + fh, x0 : x0 + fw] = np.clip(np.round(gl * 255.0), 0, 255).astype(np.uint8)

    filt_mode = atlas_tiles[0]['filter']
    tex_dict, dxt_bytes = sp.make_atlas_texture_release(f'CrowEnemyAtlas {label}', albedo_img, alpha, filt_mode)
    atlas_fid = g.sc.add_synthetic(28, tex_dict, stream_data=dxt_bytes)

    gloss_fid = 0
    if gloss_img is not None:
        # Half-res 2x2 average of R and A channels (exact match to MergeEnemies.cs)
        g4 = gloss_img.reshape(height // 2, 2, width // 2, 2, 4).astype(np.int32)
        half = np.zeros((height // 2, width // 2, 4), dtype=np.uint8)
        half[:, :, 0] = ((g4[:, :, :, :, 0].sum(axis=(1, 3)) + 2) // 4).astype(np.uint8)
        half[:, :, 3] = ((g4[:, :, :, :, 3].sum(axis=(1, 3)) + 2) // 4).astype(np.uint8)
        gtex_dict, gdxt_bytes = sp.make_atlas_texture_release(f'CrowEnemyAtlas {label} metallic', half, True, filt_mode)
        gloss_fid = g.sc.add_synthetic(28, gtex_dict, stream_data=gdxt_bytes)

    # Create synthetic Material per group
    made = 0
    for gkey, grp in groups.items():
        if gkey not in group_gloss:
            continue
        gloss = group_gloss[gkey]
        first = grp[0]
        made += 1
        mrel = sp.clone_material_release(g, first['mref'])
        mrel['m_Name'] = f'CrowEnemyAtlas {label} {made}'
        kws = [k for k in first['kws'] if k not in ('_DETAIL_MULX2', '_METALLICGLOSSMAP')]
        if gloss:
            kws.append('_METALLICGLOSSMAP')
        mrel['m_ShaderKeywords'] = ' '.join(sorted(set(kws)))

        sp_props = mrel['m_SavedProperties']

        def set_tex(prop, fid, sp_props=sp_props):
            entry = {
                'm_Texture': {'fileID': fid},
                'm_Scale': {'x': 1.0, 'y': 1.0},
                'm_Offset': {'x': 0.0, 'y': 0.0},
            }
            new_list = []
            replaced = False
            for k, v in sp_props['m_TexEnvs']:
                if k == prop:
                    new_list.append((k, entry))
                    replaced = True
                else:
                    new_list.append((k, v))
            if not replaced:
                new_list.append((prop, entry))
            sp_props['m_TexEnvs'] = new_list

        def set_float(prop, val, sp_props=sp_props):
            new_list = []
            replaced = False
            for k, v in sp_props['m_Floats']:
                if k == prop:
                    new_list.append((k, float(val)))
                    replaced = True
                else:
                    new_list.append((k, v))
            if not replaced:
                new_list.append((prop, float(val)))
            sp_props['m_Floats'] = new_list

        def set_color(prop, val, sp_props=sp_props):
            new_list = []
            replaced = False
            for k, v in sp_props['m_Colors']:
                if k == prop:
                    new_list.append((k, dict(val)))
                    replaced = True
                else:
                    new_list.append((k, v))
            if not replaced:
                new_list.append((prop, dict(val)))
            sp_props['m_Colors'] = new_list

        set_tex('_MainTex', atlas_fid)
        set_color('_Color', {'r': 1.0, 'g': 1.0, 'b': 1.0, 'a': 1.0})
        set_tex('_DetailAlbedoMap', 0)
        if gloss:
            set_tex('_MetallicGlossMap', gloss_fid)
            set_float('_GlossMapScale', 1.0)
        else:
            set_tex('_MetallicGlossMap', 0)
            set_float('_Metallic', first['metallic'])
            set_float('_Glossiness', first['smoothness'])
        mat_fid = g.sc.add_synthetic(21, mrel)
        for t in grp:
            t['atlas_mat_ref'] = {'fileID': str(mat_fid)}

    # Rewrite UVs and collapse submeshes on each merged renderer
    changed = submeshes_after = 0
    atlas_rec_script = g.script_ref('EnemyAtlasRecord') if ab else None
    for go_id, mf, mr, _mkey, rel in renderers:
        mats = list(mr.fields.get('m_Materials') or [])
        pos, nrm, tan, col, uv0, uv1, subs, _topos, _ch = sp.mesh_extract_attrs(rel)
        vcount = len(pos)
        if uv0 is None or len(uv0) != vcount:
            uv0 = np.zeros((vcount, 2), dtype=np.float32)
        remapped = uv0.copy()
        owner = [None] * vcount
        new_mats = []
        new_mat_keys = []
        new_indices: list[list[np.ndarray]] = []
        conflict = False
        for s, mref in enumerate(mats):
            idxs = subs[s]
            mk = sp.mesh_key(mref)
            tile = tiles.get(mk)
            atlased = tile is not None and 'atlas_mat_ref' in tile
            target_ref = tile['atlas_mat_ref'] if atlased else mref
            target_key = sp.mesh_key(target_ref)
            if atlased and len(idxs):
                uniq_v = np.unique(idxs)
                for v in uniq_v:
                    vi = int(v)
                    if owner[vi] is None:
                        owner[vi] = tile
                    elif owner[vi] is not tile:
                        conflict = True
                        break
                if conflict:
                    break
                if tile['grid'] is None:
                    remapped[uniq_v, 0] = (tile['x'] + 0.5) / width
                    remapped[uniq_v, 1] = (tile['y'] + 0.5) / height
                else:
                    gh, gw = tile['grid'][0].shape[:2]
                    gs = tile['grid_st']
                    sv = uv0[uniq_v, 0] * gs[0] + gs[2]
                    tv = uv0[uniq_v, 1] * gs[1] + gs[3]
                    remapped[uniq_v, 0] = (tile['x'] + sv * gw - tile['bx']) / width
                    remapped[uniq_v, 1] = (tile['y'] + tv * gh - tile['by']) / height
            at = new_mat_keys.index(target_key) if (atlased and target_key in new_mat_keys) else -1
            if at < 0:
                new_mats.append(target_ref)
                new_mat_keys.append(target_key)
                new_indices.append([])
                at = len(new_mats) - 1
            new_indices[at].append(idxs)
        if conflict or len(new_mats) == len(mats):
            submeshes_after += len(mats)
            continue
        merged_subs = [np.concatenate(parts, axis=0) if parts else np.zeros(0, dtype=np.int32) for parts in new_indices]
        rebuilt = sp.make_mesh_release_full(
            f'{rel["m_Name"]} atlas',
            pos,
            merged_subs,
            normals=nrm,
            tangents=tan,
            colors=col,
            uv0=remapped,
            uv1=uv1,
            readable=False,
        )
        old_mesh_ref = dict(mf.fields['m_Mesh'])
        new_mesh_fid = g.sc.add_synthetic(43, rebuilt)
        if ab and atlas_rec_script is not None:
            g.add_monobehaviour(
                go_id,
                atlas_rec_script,
                {
                    'originalMesh': old_mesh_ref,
                    'atlasMesh': {'fileID': str(new_mesh_fid)},
                    'originalMaterials': [dict(m) for m in mats],
                    'atlasMaterials': [dict(m) for m in new_mats],
                },
            )
        mf.fields['m_Mesh'] = {'fileID': str(new_mesh_fid)}
        mr.fields['m_Materials'] = [dict(m) for m in new_mats]
        if not ab:
            old_fid = ma.local_fid(old_mesh_ref)
            if old_fid and old_fid in g.sc.synthetic:
                g.sc.synthetic.pop(old_fid, None)
        changed += 1
        submeshes_after += len(new_mats)

    log(
        f'BUILDER_ATLAS {scene_name} type={label} changed={changed} '
        f'submeshes={submeshes_before}->{submeshes_after} atlas={width}x{height}'
        f'{" DXT5" if alpha else " DXT1"}{"+DXT5" if gloss_fid else ""}'
    )
    return changed, submeshes_before, submeshes_after


# --------------------------------------------------------------------------- Pass 0a: MergeScenes (Merge.Process)


def merge_scene(g: sp.SceneGraph, mode: str, switches: dict, mesh_cache: dict):
    """Offline CrowMergeScenes.MergeScene (compat/Merge.cs + compat/MergeEnemies.cs)."""
    if mode == 'off' or g.name in sp.SKIPPED_SCENES:
        return
    drop = mode == 'on'
    max_part_verts = (
        int(switches['CROW_MERGE_MAX_VERTICES']) if switches.get('CROW_MERGE_MAX_VERTICES') else MAX_PART_VERTICES
    )
    max_bytes = int(switches['CROW_MERGE_MAX_KB']) * 1024 if switches.get('CROW_MERGE_MAX_KB') else MAX_BYTES
    enemies_on = _env('CROW_MERGE_ENEMIES', 'on') != 'off'
    strip_on = drop and enemies_on and _env('CROW_MERGE_ENEMY_STRIP', 'on') != 'off'
    rebuild_on = enemies_on

    analysis = ma.analyze(
        g,
        bake=True,
        player_rules=False,
        collect_references=(strip_on or rebuild_on),
        enemies_enabled=enemies_on,
        max_part_verts=max_part_verts,
        mesh_cache=mesh_cache,
    )

    wcache = {}
    mat_cache = {}
    shader_cache = {}
    batch_cache = {}
    attr_cache = {}

    # Point and spot lights (excluding ForceVertex == 2)
    lights = []
    for d in g.sc.docs:
        if d.class_id != 108:
            continue
        ltype = ma.as_int(d.fields.get('m_Type', 2))  # 0=Spot, 2=Point
        if ltype not in (0, 2):
            continue
        if ma.as_int(d.fields.get('m_RenderMode', 0)) == 2:
            continue
        lgo = ma.as_int(d.fields['m_GameObject']['fileID'])
        ltr = g.tr_of_go.get(lgo, 0)
        if not ltr:
            continue
        lpos = g.world_matrix(ltr, wcache)[:3, 3]
        lrange = ma.as_float(d.fields.get('m_Range', 10.0))
        lights.append((d.file_id, lpos, lrange * lrange))

    groups: dict[str, list[dict]] = {}
    mat_name_cache: dict = {}

    for mr in list(g.sc.docs):
        if mr.class_id != 23 or str(mr.fields.get('m_Enabled', '1')) == '0':
            continue
        go_id = ma.as_int(mr.fields['m_GameObject']['fileID'])
        tr_id = g.tr_of_go.get(go_id, 0)
        if not tr_id:
            continue
        why, anchor = ma.blocker(g, mr, analysis)
        if why is not None:
            continue
        mf = g.component(go_id, 33)
        mkey = sp.mesh_key(mf.fields.get('m_Mesh')) if mf is not None else None
        rel = sp.load_mesh_release(g, mkey, mesh_cache) if mkey is not None else None
        mats = mr.fields.get('m_Materials') or []
        enemy = analysis.enemy_like(tr_id)
        if rel is None or int(rel['m_VertexData']['m_VertexCount']) == 0:
            continue
        if ma.as_int((mr.fields.get('m_StaticBatchInfo') or {}).get('subMeshCount', 0)) > 0:
            continue
        lm_idx = ma.as_int(mr.fields.get('m_LightmapIndex', 65535))
        if 0 <= lm_idx < 65534:
            continue
        if len(mats) != len(rel['m_SubMeshes']):
            continue
        if ma.local_fid(mr.fields.get('m_ProbeAnchor')) != 0:
            continue
        vcount = int(rel['m_VertexData']['m_VertexCount'])
        if vcount > (ENEMY_MAX_PART_VERTICES if enemy else max_part_verts):
            continue
        if any(int(sub.get('topology', 0)) != 0 for sub in rel['m_SubMeshes']):
            continue
        bad_mat = False
        for mref in mats:
            minfo = sp.material_info(g, mref, mat_cache, shader_cache)
            if minfo is None:
                bad_mat = True
                break
            mname, _sname, rq, _dl = minfo
            if rq > 2500 and not enemy:
                bad_mat = True
                break
            mrel_shader = None
            mk = sp.mesh_key(mref)
            mat_name_cache[mk] = mname
            if mk[0] is not None:
                a = g.info.db.by_guid.get(mk[0])
                if a is not None and a.is_yaml and mk[1] in a.docs:
                    mrel_shader = a.docs[mk[1]].fields.get('m_Shader')
            if mrel_shader is not None and sp.shader_disable_batching(g, mrel_shader, batch_cache):
                bad_mat = True
                break
        if bad_mat:
            continue

        ch_str = sp.mesh_channels_str(rel)
        if enemy:
            common = f'E|{_draw_key(g, anchor, mr)}|{ch_str}'
        else:
            bmin, bmax = ma.renderer_world_bounds(g, tr_id, rel, wcache)
            lit = ''.join(f'{lid},' for lid, lpos, lr2 in lights if _sqr_dist_aabb_point(bmin, bmax, lpos) <= lr2)
            ctr = (bmin + bmax) * 0.5
            cell = f'{math.floor(ctr[0] / CELL_SIZE)},{math.floor(ctr[1] / CELL_SIZE)},{math.floor(ctr[2] / CELL_SIZE)}'
            common = f'{_draw_key(g, anchor, mr)}|{ch_str}|{lit}|{cell}'

        for s, mref in enumerate(mats):
            mk = sp.mesh_key(mref)
            key = common if enemy else f'{mk}|{common}'
            groups.setdefault(key, []).append(
                {
                    'mr': mr,
                    'tr': tr_id,
                    'mkey': mkey,
                    'rel': rel,
                    'sub': s,
                    'mat_ref': mref,
                    'anchor': anchor,
                }
            )

    def is_single(grp):
        return len(grp) < 2 or all(x['mr'].file_id == grp[0]['mr'].file_id for x in grp)

    merging = [grp for grp in groups.values() if not is_single(grp)]
    merged_mrs = {s['mr'].file_id for grp in merging for s in grp}
    for grp in groups.values():
        if is_single(grp) and grp:
            merged_mrs.discard(grp[0]['mr'].file_id)

    # Prune groups whose renderers lost another slot
    changed_prune = True
    while changed_prune:
        changed_prune = False
        new_merging = []
        for grp in merging:
            kept_slots = [s for s in grp if s['mr'].file_id in merged_mrs]
            if is_single(kept_slots):
                for s in kept_slots:
                    if s['mr'].file_id in merged_mrs:
                        merged_mrs.discard(s['mr'].file_id)
                        changed_prune = True
            else:
                new_merging.append(kept_slots)
        merging = new_merging

    # Apply memory budget (most renderers saved per byte first)
    merging.sort(key=lambda grp: (len(grp) - 1) / max(1, _estimate_group(grp)), reverse=True)
    budget = enemy_budget = 0
    kept_groups = []
    for grp in merging:
        est = _estimate_group(grp)
        is_eg = analysis.enemy_like(grp[0]['tr'])
        if (enemy_budget if is_eg else budget) + est > (ENEMY_MAX_BYTES if is_eg else max_bytes):
            for s in grp:
                merged_mrs.discard(s['mr'].file_id)
            continue
        if is_eg:
            enemy_budget += est
        else:
            budget += est
        kept_groups.append(grp)
    merging = [
        g_list
        for g_list in ([s for s in grp if s['mr'].file_id in merged_mrs] for grp in kept_groups)
        if not is_single(g_list)
    ]
    merged_mrs = {s['mr'].file_id for grp in merging for s in grp}

    # Apply merge
    for comb in analysis.enemy_combiners:
        comb.fields['m_Enabled'] = '0'
    merged_script = g.script_ref('MergedRenderer')
    created_gos = []
    verts_total = bytes_total = 0
    for grp in merging:
        gos, gv, gb = _build_group(g, grp, attr_cache, wcache, merged_script, False, mat_name_cache)
        created_gos.extend(gos)
        verts_total += gv
        bytes_total += gb
    for mrid in merged_mrs:
        if mrid in g.by_id:
            g.by_id[mrid].fields['m_Enabled'] = '0'
    dropped = 0
    if drop:
        dropped, _drop_bytes = _drop_meshes(g, merged_mrs, mesh_cache)

    stripped = 0
    if strip_on:
        stripped = _strip_enemies(g, analysis, created_gos)

    # Enemy rebuild: atlas + flatten + debris
    pivots = leaves = debris_parts = debris_trs = 0
    if rebuild_on and analysis.enemies:
        atlas_mode = _env('CROW_ENEMY_ATLAS', 'on')
        flatten_mode = _env('CROW_ENEMY_FLATTEN', 'on')
        debris_mode = _env('CROW_ENEMY_DEBRIS', 'out')
        by_type: dict[str, list[int]] = {}
        for etr in analysis.enemies:
            if etr in g.by_id:
                by_type.setdefault(ma.enemy_type_of(g, etr), []).append(etr)
        if atlas_mode != 'off':
            tex_cache = {}
            for etype, etrs in by_type.items():
                type_gos = [
                    gid
                    for gid in created_gos
                    if gid in g.by_id and any(g.inside(g.tr_of_go.get(gid, 0), etr) for etr in etrs)
                ]
                if type_gos:
                    _atlas_merged(g, g.name, etype, type_gos, atlas_mode == 'ab', shader_cache, mesh_cache, tex_cache)
        # Collect script references for Flatten
        referenced = set(analysis.referenced)
        for d in g.sc.docs:
            if d.class_id != 114 or _idle_component(g, d):
                continue
            sn = g.script_name(d)
            if sn in ('PlayMakerFSM', 'MergedRenderer'):
                continue
            refs = []
            ma.collect_local_refs(d.fields, refs)
            for fid in refs:
                tid = ma.ref_to_tr(g, {'fileID': str(fid)})
                if tid:
                    referenced.add(tid)
        if flatten_mode != 'off':
            pivots, leaves = _flatten_enemies(g, analysis, referenced, merged_mrs, drop)
        if debris_mode != 'off':
            debris_parts, debris_trs, _vs = _debris_enemies(g, analysis)

    log(
        f'BUILDER_MERGE {g.name} mode={mode} parts={len(merged_mrs)} groups={len(merging)} '
        f'meshes={len(created_gos)} verts={verts_total} dropped={dropped} stripped={stripped} '
        f'pivots={pivots} leaves={leaves} debris={debris_parts}/{debris_trs}'
    )


# --------------------------------------------------------------------------- Pass 0b: MergeSplit (Merge.Split)


def _anchor_reason(reason: str) -> bool:
    return reason not in ma.OWN_ACTIONS and reason not in (
        'MeshCombiner',
        'SetMaterial',
        'DeactivateRenderer',
        'VideoPlayer',
        'UnityEngine_Video_VideoPlayer',
        'RandomMaterial',
        'SkinnedMeshRenderer',
        'ParticleSystem',
        'SetProperty',
    )


def _mover_reason(reason: str) -> bool:
    return reason in MOVER_REASONS or reason.startswith('DOTweenTransform')


def _split_way(g: sp.SceneGraph, tr_id: int, analysis: ma.Analysis, size: int, movers: bool) -> tuple[bool, bool]:
    """Return (can_pass, switched)."""
    mark = analysis.marks.get(tr_id, ma.Mark.NONE)
    if mark & (ma.Mark.ANCHOR | ma.Mark.EXCLUDE | ma.Mark.NO_CHILD):
        reasons = _reasons(analysis, tr_id)
        switched = (mark & (ma.Mark.EXCLUDE | ma.Mark.NO_CHILD)) == 0 and all(
            r in SPLIT_SWITCHES
            or not _anchor_reason(r)
            or (movers and (r in ('DestroyObject', 'DestroySelf') or (size >= BIG_MOVER and _mover_reason(r))))
            for r in reasons
        )
        if not switched:
            return False, False
        return True, True
    tr_doc = g.by_id.get(tr_id)
    if tr_doc is None or tr_doc.class_id == 224:  # RectTransform
        return False, False
    go_id = ma.as_int(tr_doc.fields['m_GameObject']['fileID'])
    if g.component(go_id, 198) is not None:  # ParticleSystem
        return False, False
    return True, False


def _is_split_mover(g: sp.SceneGraph, tr_id: int, analysis: ma.Analysis) -> bool:
    mark = analysis.marks.get(tr_id, ma.Mark.NONE)
    if not mark or (mark & ma.Mark.EXCLUDE):
        return False
    moves = False
    for r in _reasons(analysis, tr_id):
        if _mover_reason(r):
            moves = True
        elif r not in SPLIT_SWITCHES and _anchor_reason(r) and r not in ('DestroyObject', 'DestroySelf'):
            return False
    if not moves:
        return False
    tr_doc = g.by_id.get(tr_id)
    if tr_doc is None or tr_doc.class_id == 224:
        return False
    go_id = ma.as_int(tr_doc.fields['m_GameObject']['fileID'])
    return g.component(go_id, 198) is None


def split_scene(g: sp.SceneGraph, mode: str, mesh_cache: dict):
    """Offline CrowMergeScenes Split (tools/downgrade/compat/MergeSplit.cs)."""
    if mode == 'off' or g.name in sp.SKIPPED_SCENES:
        return
    movers = mode == 'movers'
    analysis = ma.analyze(g, bake=False, player_rules=False, collect_references=False, mesh_cache=mesh_cache)
    split_part_script = g.script_ref('SplitPart')
    split_holder_script = g.script_ref('SplitHolder')

    parts = held = skewed = off = moving = moved_trs = before_trs = 0
    for root_tr in list(g.root_transforms()):
        if root_tr not in g.by_id:
            continue
        root_go = ma.as_int(g.by_id[root_tr].fields['m_GameObject']['fileID'])
        if any(
            cid in g.by_id and g.by_id[cid].class_id == 114 and g.script_name(g.by_id[cid]) == 'EnemyDebrisHolder'
            for cid in g.comps_of_go.get(root_go, ())
        ):
            continue
        all_trs = g.subtree_transforms(root_tr)
        if len(all_trs) < MIN_SPLIT_ROOT:
            continue
        before_trs += len(all_trs)
        idx_of = {tid: i for i, tid in enumerate(all_trs)}
        size = [0] * len(all_trs)
        inside = [False] * len(all_trs)
        inside_mover = [False] * len(all_trs)
        for i in range(len(all_trs) - 1, -1, -1):
            tid = all_trs[i]
            size[i] += 1
            mark = analysis.marks.get(tid, ma.Mark.NONE)
            why = analysis.why.get(tid, '')
            if (mark & ma.Mark.EXCLUDE) or ((mark & ma.Mark.OWN) and 'MeshCombiner' in why):
                inside[i] = True
                inside_mover[i] = why != 'CachedComponents'
            if i == 0:
                continue
            p = idx_of.get(g.parent_of_tr.get(tid, 0))
            if p is not None:
                size[p] += size[i]
                inside[p] |= inside[i]
                inside_mover[p] |= inside_mover[i]

        cuts: list[tuple[int, bool]] = []
        mover_cuts: set[int] = set()
        queue = collections.deque()
        ok_root, root_sw = _split_way(g, root_tr, analysis, len(all_trs), movers)
        if ok_root:
            queue.append((root_tr, root_sw))
        while queue:
            node_tr, node_sw = queue.popleft()
            for ch in g.children_of_tr.get(node_tr, ()):
                ci = idx_of.get(ch)
                if ci is None:
                    continue
                if movers and not inside_mover[ci] and size[ci] < BIG_MOVER and _is_split_mover(g, ch, analysis):
                    cuts.append((ch, node_sw))
                    mover_cuts.add(ch)
                    continue
                small = size[ci] < MIN_SPLIT
                if small and not movers:
                    continue
                ok_ch, ch_sw = _split_way(g, ch, analysis, size[ci], movers)
                if not ok_ch:
                    continue
                if not small and not inside[ci] and ch not in analysis.marks:
                    cuts.append((ch, node_sw))
                else:
                    queue.append((ch, node_sw or ch_sw))

        for cut_tr, is_held in cuts:
            part_tr = cut_tr
            parent_tr = g.parent_of_tr.get(part_tr, 0)
            if not parent_tr or parent_tr not in g.by_id:
                continue
            is_mover = part_tr in mover_cuts
            mover_size = size[idx_of[part_tr]]
            part_go_id = ma.as_int(g.by_id[part_tr].fields['m_GameObject']['fileID'])
            part_name = str(g.by_id[part_go_id].fields.get('m_Name', ''))

            if is_mover:
                orig_sib = g.sibling_index(part_tr)
                split_go, split_tr = g.add_game_object(
                    f'{part_name} (split parent)',
                    parent_tr=parent_tr,
                    layer=g.layer_of(part_go_id),
                    sibling_index=orig_sib,
                )
                g.set_parent(part_tr, split_tr.file_id, world_position_stays=False)
                moving += 1
                part_tr = split_tr.file_id
                part_go_id = split_go.file_id

            tr_doc = g.by_id[part_tr]
            go_doc = g.by_id[part_go_id]
            sibling = g.sibling_index(part_tr)
            pos = dict(tr_doc.fields.get('m_LocalPosition') or {'x': '0', 'y': '0', 'z': '0'})
            rot = dict(tr_doc.fields.get('m_LocalRotation') or {'x': '0', 'y': '0', 'z': '0', 'w': '1'})
            scl = dict(tr_doc.fields.get('m_LocalScale') or {'x': '1', 'y': '1', 'z': '1'})
            active = str(go_doc.fields.get('m_IsActive', '1')) != '0'
            parent_go = ma.as_int(g.by_id[parent_tr].fields['m_GameObject']['fileID'])
            switch_off = active and (is_held or not g.active_in_hierarchy(parent_go))
            if switch_off:
                go_doc.fields['m_IsActive'] = '0'

            if not g.set_parent(part_tr, 0, world_position_stays=True):
                # Roll back skewed reparent
                g.set_parent(part_tr, parent_tr, world_position_stays=False, sibling_index=sibling)
                tr_doc.fields['m_LocalPosition'] = pos
                tr_doc.fields['m_LocalRotation'] = rot
                tr_doc.fields['m_LocalScale'] = scl
                go_doc.fields['m_IsActive'] = '1' if active else '0'
                if is_mover:
                    own_tr = g.children_of_tr[part_tr][0]
                    g.set_parent(own_tr, parent_tr, world_position_stays=False, sibling_index=sibling)
                    g.destroy_go(part_go_id, rebuild=False)
                    moving -= 1
                skewed += 1
                continue

            holder_id = 0
            if is_held:
                lp_t = (ma.as_float(pos.get('x')), ma.as_float(pos.get('y')), ma.as_float(pos.get('z')))
                lr_t = (
                    ma.as_float(rot.get('x')),
                    ma.as_float(rot.get('y')),
                    ma.as_float(rot.get('z')),
                    ma.as_float(rot.get('w', 1.0)),
                )
                ls_t = (
                    ma.as_float(scl.get('x', 1.0)),
                    ma.as_float(scl.get('y', 1.0)),
                    ma.as_float(scl.get('z', 1.0)),
                )
                place_go, _place_tr = g.add_game_object(
                    f'{go_doc.fields["m_Name"]} (split)',
                    parent_tr=parent_tr,
                    active=active,
                    sibling_index=sibling,
                    local_pos=lp_t,
                    local_rot=lr_t,
                    local_scale=ls_t,
                )
                hdoc = g.add_monobehaviour(
                    place_go.file_id,
                    split_holder_script,
                    {'part': {'fileID': str(part_go_id)}, 'own': '1'},
                )
                holder_id = hdoc.file_id
                held += 1
            elif switch_off:
                off += 1

            g.add_monobehaviour(
                part_go_id,
                split_part_script,
                {
                    'parent': {'fileID': str(parent_tr)},
                    'sibling': str(sibling),
                    'position': pos,
                    'scale': scl,
                    'rotation': rot,
                    'active': '1' if active else '0',
                    'holder': {'fileID': str(holder_id)},
                },
            )
            parts += 1
            moved_trs += mover_size if is_mover else size[idx_of[part_tr]]

    if skewed:
        g.flush_drops()
    if parts or before_trs:
        log(
            f'BUILDER_SPLIT {g.name} mode={mode} parts={parts} moving={moving} '
            f'transforms={moved_trs}/{before_trs} held={held} skewed={skewed} off={off}'
        )


# --------------------------------------------------------------------------- Pass 5: PlayerMerge


def _player_uses_dir(project: Path) -> Path:
    # Matches unity/PlayerMerge.cs: Path.Combine(Application.dataPath, "..", "..", "player-uses") -> work/player-uses
    return project.parent / 'player-uses'


def player_merge_pass(g: sp.SceneGraph, mode: str, switches: dict, mesh_cache: dict):
    """Offline CrowPlayerMerge (tools/downgrade/unity/PlayerMerge.cs + compat/PlayerMerge.cs)."""
    if mode == 'off':
        return
    uses_dir = _player_uses_dir(g.info.project)
    if g.name != 'CrowMara':
        uses_dir.mkdir(parents=True, exist_ok=True)
        lines = ma.player_uses(g, mesh_cache=mesh_cache)
        (uses_dir / f'{g.name}.txt').write_text('\n'.join(lines), encoding='utf-8')
        return

    # CrowMara: read uses from all non-CrowMara build scenes
    all_lines = []
    missing = []
    for entry in g.info.scenes or []:
        path = entry['path'] if isinstance(entry, dict) else str(entry)
        sname = Path(path).stem
        if sname == 'CrowMara':
            continue
        f = uses_dir / f'{sname}.txt'
        if f.is_file():
            all_lines.extend(f.read_text(encoding='utf-8').splitlines())
        else:
            missing.append(sname)
    partial = switches.get('CROW_PLAYER_MERGE_PARTIAL') == '1'
    if missing and not partial:
        log(f'BUILDER_PLAYER_MERGE skipped: missing uses of {len(missing)} scenes ({", ".join(missing[:5])}...)')
        return

    ab = mode == 'ab'
    analysis = ma.analyze(
        g,
        bake=False,
        player_rules=True,
        collect_references=True,
        enemies_enabled=False,
        mesh_cache=mesh_cache,
    )
    ma.random_anchors(g, analysis)
    finds, _find_vars = ma.find_names(g)
    global_marks = found_marks = 0
    for line in all_lines:
        parts = line.split('\t')
        if len(parts) >= 4 and parts[0] == 'use':
            vals = analysis.global_values.get(parts[1])
            if not vals:
                continue
            mark = ma.Mark(int(parts[2]))
            applied = mark if mark in (ma.Mark.ANCHOR, ma.Mark.OWN) else ma.Mark.EXCLUDE
            for tid in list(vals):
                analysis.add(tid, applied, f'area:{parts[3]}')
                global_marks += 1
        elif len(parts) >= 2 and parts[0] == 'find':
            finds.add(parts[1])
    if '*' in finds:
        log('BUILDER_PLAYER_MERGE CrowMara skipped: a find action looks for a name from a global')
        return
    for d in g.sc.docs:
        if d.class_id not in (4, 224):
            continue
        go_id = ma.as_int(d.fields['m_GameObject']['fileID'])
        go = g.by_id.get(go_id)
        if go is None:
            continue
        nm = str(go.fields.get('m_Name', ''))
        tag = g.tag_of(go_id)
        if nm in finds or (tag != 'Untagged' and tag in finds):
            analysis.add(d.file_id, ma.Mark.EXCLUDE, 'found by name')
            found_marks += 1

    wcache = {}
    mat_cache = {}
    shader_cache = {}
    batch_cache = {}
    attr_cache = {}
    mat_name_cache = {}
    groups: dict[str, list[dict]] = {}

    for mr in list(g.sc.docs):
        if mr.class_id != 23 or str(mr.fields.get('m_Enabled', '1')) == '0':
            continue
        go_id = ma.as_int(mr.fields['m_GameObject']['fileID'])
        tr_id = g.tr_of_go.get(go_id, 0)
        if not tr_id:
            continue
        why, anchor = ma.blocker(g, mr, analysis)
        if why is not None or not anchor:
            continue
        if g.layer_of(go_id) == UI_LAYER:
            continue
        mf = g.component(go_id, 33)
        mkey = sp.mesh_key(mf.fields.get('m_Mesh')) if mf is not None else None
        rel = sp.load_mesh_release(g, mkey, mesh_cache) if mkey is not None else None
        mats = mr.fields.get('m_Materials') or []
        if rel is None or int(rel['m_VertexData']['m_VertexCount']) == 0:
            continue
        if ma.as_int((mr.fields.get('m_StaticBatchInfo') or {}).get('subMeshCount', 0)) > 0:
            continue
        lm_idx = ma.as_int(mr.fields.get('m_LightmapIndex', 65535))
        if 0 <= lm_idx < 65534:
            continue
        if len(mats) != len(rel['m_SubMeshes']):
            continue
        if ma.local_fid(mr.fields.get('m_ProbeAnchor')) != 0:
            continue
        if int(rel['m_VertexData']['m_VertexCount']) > ENEMY_MAX_PART_VERTICES:
            continue
        if any(int(sub.get('topology', 0)) != 0 for sub in rel['m_SubMeshes']):
            continue
        bad_mat = False
        for mref in mats:
            minfo = sp.material_info(g, mref, mat_cache, shader_cache)
            if minfo is None or minfo[2] > 2500:
                bad_mat = True
                break
            mk = sp.mesh_key(mref)
            mat_name_cache[mk] = minfo[0]
            if mk[0] is not None:
                a = g.info.db.by_guid.get(mk[0])
                if (
                    a is not None
                    and a.is_yaml
                    and mk[1] in a.docs
                    and sp.shader_disable_batching(g, a.docs[mk[1]].fields.get('m_Shader'), batch_cache)
                ):
                    bad_mat = True
                    break
        if bad_mat:
            continue

        common = f'P|{_draw_key(g, anchor, mr)}|{sp.mesh_channels_str(rel)}'
        for s, mref in enumerate(mats):
            groups.setdefault(common, []).append(
                {
                    'mr': mr,
                    'tr': tr_id,
                    'mkey': mkey,
                    'rel': rel,
                    'sub': s,
                    'mat_ref': mref,
                    'anchor': anchor,
                }
            )

    merging = [grp for grp in groups.values() if len({s['mr'].file_id for s in grp}) > 1]
    merged_script = g.script_ref('MergedRenderer')
    merged_mrs = set()
    created_gos = []
    verts_total = bytes_total = 0
    for grp in merging:
        gos, gv, gb = _build_group(g, grp, attr_cache, wcache, merged_script, True, mat_name_cache)
        created_gos.extend(gos)
        verts_total += gv
        bytes_total += gb
        for s in grp:
            merged_mrs.add(s['mr'].file_id)
    for mrid in merged_mrs:
        if mrid in g.by_id:
            g.by_id[mrid].fields['m_Enabled'] = '0'
    dropped = 0
    if not ab:
        dropped, _drop_bytes = _drop_meshes(g, merged_mrs, mesh_cache)

    tex_cache = {}
    _atlas_merged(g, g.name, 'Player', created_gos, ab, shader_cache, mesh_cache, tex_cache)
    log(
        f'BUILDER_PLAYER_MERGE CrowMara mode={mode} parts={len(merged_mrs)} groups={len(merging)} '
        f'merged={len(created_gos)} verts={verts_total} dropped={dropped} '
        f'globalMarks={global_marks} foundMarks={found_marks}'
    )
