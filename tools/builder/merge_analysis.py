"""Offline analysis engine for Crow Country's Merge, MergeSplit, MergeEnemies, and PlayerMerge passes.

Direct offline YAML equivalent of:
  - tools/downgrade/compat/Merge.cs (Analyze, AnalyzeFsm, Known, Secondary, Combiner, Blocker, PickSeed)
  - tools/downgrade/compat/PlayerMerge.cs (KnownPlayer, ReadOnlyActions, FindNames, PlayerUses, RandomAnchors)
"""

import math
import struct
from enum import IntFlag

import numpy as np
import scene_passes as sp

# --------------------------------------------------------------------------- Constants & sets


class Mark(IntFlag):
    NONE = 0
    EXCLUDE = 1
    OWN = 2
    ANCHOR = 4
    NO_CHILD = 8


# Built-in Unity class IDs that mark Exclude / Anchor / Own in Merge.Analyze
EXCLUDE_CLASS_IDS = {
    95,  # Animator
    111,  # Animation
    205,  # LODGroup
    183,  # Cloth
    57,  # FixedJoint / HingeJoint / SpringJoint / CharacterJoint / ConfigurableJoint
    59,  # HingeJoint
    138,  # FixedJoint
    144,  # CharacterJoint
    145,  # SpringJoint
    153,  # ConfigurableJoint
}
JOINT_CLASS_IDS = {57, 59, 138, 144, 145, 153}
CLASS_NAMES_FOR_MARK = {
    95: 'Animator',
    111: 'Animation',
    205: 'LODGroup',
    183: 'Cloth',
    57: 'Joint',
    59: 'HingeJoint',
    138: 'FixedJoint',
    144: 'CharacterJoint',
    145: 'SpringJoint',
    153: 'ConfigurableJoint',
    54: 'Rigidbody',
    137: 'SkinnedMeshRenderer',
    198: 'ParticleSystem',
}

INERT_SCRIPTS = {
    'PrimitivePlusMaterial',
    'MaterialCombiner',
    'OptimiseSetup',
    'RuntimeStatic',
    'RandomDeactivate',
    'ManualRandomiser',
    'FindOddNegativeScaling',
    'MeshCombinerData',
    'GarbageCollectMesh',
    'LocalisePlayMakerFSM',
    'ProBuilderMesh',
    'Entity',
    'EntityBehaviour',
    'ColliderBehaviour',
    'TriggerBehaviour',
    'PolyShape',
    'BezierShape',
    'PlayMakerUnity2DProxy',
    'PlayMakerFixedUpdate',
    'PlayMakerOnGUI',
    'PlayMakerGUI',
    'PlayMakerGlobals',
    'MergedRenderer',
    'MeshCombiner',
    'EnemyAtlasRecord',
    'EnemyFlattenRecord',
    'EnemyDebrisHolder',
}

ANCHOR_ACTIONS = {
    'ActivateGameObject',
    'DestroyObject',
    'DestroySelf',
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
    'DOTweenRigidbodyMove',
    'AddForce',
    'AddExplosionForce',
    'SetVelocity',
    'SetAngularVelocity',
    'SetIsKinematic',
    'UseGravity',
    'SetParent',
    'PMActivateMara',
}

OWN_ACTIONS = {'SetMaterial', 'SetRandomMaterial', 'ActivateComponent', 'DestroyComponent'}

CHILD_ACTIONS = {
    'ActivateChildren',
    'DestroyChildren',
    'GetChild',
    'GetChildCount',
    'FindChild',
    'GameObjectHasChildren',
}

FINDING_ACTIONS = {
    'Raycast',
    'Raycast2IgnoreTriggers',
    'RaycastAdvanced',
    'TriggerEvent',
    'CollisionEvent',
    'GetProperty',
    'WorldToScreenPoint',
}

MOTION_REASONS = {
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
    'TransformLock',
}

READ_ONLY_ACTIONS = {
    'GetPosition',
    'GetRotation',
    'GetScale',
    'GetWorldDistance',
    'GetDistance',
    'GetName',
    'GetTag',
    'GetLayer',
    'GetParent',
    'GetOwner',
    'GameObjectCompare',
    'GameObjectCompareTag',
    'GameObjectIsNull',
    'GameObjectIsChildOf',
    'SetTag',
    'SetGameObject',
    'GetFsmBool',
    'GetFsmInt',
    'GetFsmFloat',
    'GetFsmString',
    'GetFsmGameObject',
    'GetFsmVector3',
    'SetFsmBool',
    'SetFsmInt',
    'SetFsmFloat',
    'SetFsmString',
    'SetFsmGameObject',
    'SetFsmVector3',
    'AudioPlay',
    'AudioStop',
    'AudioPause',
    'AudioMute',
    'SetAudioPitch',
    'SetAudioVolume',
    'SetAudioClip',
    'SetAudioLoop',
    'PlaySound',
    'PlayRandomSound',
    'ParticleSystemEmit',
    'SetSpriteColorRGBA',
    'CreateObject',
    'CreateObjectAdvanced',
    'TriggerEvent',
    'CollisionEvent',
    'Raycast',
    'Raycast2IgnoreTriggers',
    'RaycastAdvanced',
    'GetVelocity',
    'GetSpeed',
    'GetAngularVelocity',
    'DOTweenSpriteRendererColor',
}

SELF_ACTIONS = {'EnableBehaviour'}

# HutongGames.PlayMaker.ParamDataType
PARAM_OBJECT_REFERENCE = 5
PARAM_FSM_BOOL = 17
PARAM_FSM_STRING = 18
PARAM_FSM_GAMEOBJECT = 19
PARAM_FSM_OWNER_DEFAULT = 20
PARAM_FSM_OBJECT = 24
PARAM_GAMEOBJECT = 27
PARAM_FSM_PROPERTY = 36
PARAM_FSM_ARRAY = 41

MAX_PART_VERTICES_DEFAULT = 500


# --------------------------------------------------------------------------- Helpers


def as_bool(val, default=False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip() not in ('0', 'false', 'False', '')


def as_float(val, default=0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def as_int(val, default=0) -> int:
    if val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _hex_bytes(val) -> list[int]:
    if isinstance(val, str):
        s = val.strip()
        return list(bytes.fromhex(s)) if s else []
    if isinstance(val, (bytes, bytearray)):
        return list(val)
    return [int(x) for x in (val or ())]


def _hex_i32_list(val) -> list[int]:
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return []
        raw = bytes.fromhex(s)
        return list(struct.unpack(f'<{len(raw) // 4}i', raw))
    return [int(x) for x in (val or ())]


def _short_name(full: str | None) -> str:
    if not full:
        return ''
    i = full.rfind('.')
    return full[i + 1 :] if i >= 0 else full


def local_fid(ref) -> int:
    if not isinstance(ref, dict):
        return 0
    guid = ref.get('guid')
    if guid and guid != '0' * 32:
        return 0
    return as_int(ref.get('fileID', 0))


def ref_to_tr(g: sp.SceneGraph, ref) -> int:
    """Resolve a local YAML reference (GameObject, Transform, or Component) to its Transform fileID, or 0."""
    fid = local_fid(ref)
    if not fid:
        return 0
    doc = g.by_id.get(fid)
    if doc is None:
        return 0
    if doc.class_id == 1:
        return g.tr_of_go.get(fid, 0)
    if doc.class_id in (4, 224):
        return fid
    go_ref = doc.fields.get('m_GameObject')
    if isinstance(go_ref, dict):
        return g.tr_of_go.get(as_int(go_ref.get('fileID', 0)), 0)
    return 0


def collect_local_refs(value, out: list[int]):
    """Collect all local scene object fileIDs from a YAML value (excluding Unity internal header keys)."""
    if isinstance(value, dict):
        if 'fileID' in value and len(value) <= 3 and set(value) <= {'fileID', 'guid', 'type'}:
            fid = local_fid(value)
            if fid:
                out.append(fid)
            return
        for k, v in value.items():
            if k in (
                'm_ObjectHideFlags',
                'm_CorrespondingSourceObject',
                'm_PrefabParentObject',
                'm_PrefabInternal',
                'm_GameObject',
                'm_Script',
                'm_EditorClassIdentifier',
            ):
                continue
            collect_local_refs(v, out)
    elif isinstance(value, list):
        for item in value:
            collect_local_refs(item, out)


def _motion_reason(reason: str) -> bool:
    if reason.startswith(('DOTweenTransform', 'DOTweenRigidbody')):
        return True
    if reason.startswith('SetProperty:'):
        prop = reason.lower()
        return any(w in prop for w in ('position', 'rotation', 'scale', 'euler'))
    return reason in MOTION_REASONS


def enemy_named(name: str) -> bool:
    return name.startswith('Enemy ')


def enemy_is_root(g: sp.SceneGraph, tr_id: int) -> bool:
    tr = g.by_id.get(tr_id)
    if tr is None:
        return False
    go_id = as_int(tr.fields['m_GameObject']['fileID'])
    go = g.by_id.get(go_id)
    return go is not None and enemy_named(str(go.fields.get('m_Name', ''))) and g.component(go_id, 54) is not None


def enemy_root_of(g: sp.SceneGraph, tr_id: int) -> int:
    cur = tr_id
    for _ in range(256):
        if not cur:
            return 0
        if enemy_is_root(g, cur):
            return cur
        cur = g.parent_of_tr.get(cur, 0)
    return 0


def enemy_type_of(g: sp.SceneGraph, root_tr: int) -> str:
    go_id = as_int(g.by_id[root_tr].fields['m_GameObject']['fileID'])
    name = str(g.by_id[go_id].fields.get('m_Name', ''))
    rest = name.removeprefix('Enemy ')
    paren = rest.find(' (')
    if paren > 0:
        rest = rest[:paren]
    return rest.replace(' ', '_')


# --------------------------------------------------------------------------- Unity Random (Xorshift128)


class _UnityRandom:
    def __init__(self, seed: int):
        s0 = seed & 0xFFFFFFFF
        s1 = (s0 * 1812433253 + 1) & 0xFFFFFFFF
        s2 = (s1 * 1812433253 + 1) & 0xFFFFFFFF
        s3 = (s2 * 1812433253 + 1) & 0xFFFFFFFF
        self.s = [s0, s1, s2, s3]

    def next_u32_exact(self) -> int:
        s0, s1, s2, s3 = self.s
        t = (s0 ^ ((s0 << 11) & 0xFFFFFFFF)) & 0xFFFFFFFF
        new_s3 = ((s3 ^ (s3 >> 19)) ^ (t ^ (t >> 8))) & 0xFFFFFFFF
        self.s = [s1, s2, s3, new_s3]
        return new_s3

    def value(self) -> float:
        return (self.next_u32_exact() & 0x7FFFFF) / 8388607.0

    def range_float(self, lo: float, hi: float) -> float:
        return hi - (hi - lo) * self.value()

    def range_int(self, lo: int, hi: int) -> int:
        if hi <= lo:
            return lo
        return lo + (self.next_u32_exact() % (hi - lo))


def _euler_to_quat(ex_deg: float, ey_deg: float, ez_deg: float):
    """Unity Quaternion.Euler(x, y, z): intrinsic Z-X-Y (q = qY * qX * qZ)."""
    hx = math.radians(ex_deg) * 0.5
    hy = math.radians(ey_deg) * 0.5
    hz = math.radians(ez_deg) * 0.5
    cx, sx = math.cos(hx), math.sin(hx)
    cy, sy = math.cos(hy), math.sin(hy)
    cz, sz = math.cos(hz), math.sin(hz)
    qw = cy * cx * cz + sy * sx * sz
    qx = cy * sx * cz + sy * cx * sz
    qy = sy * cx * cz - cy * sx * sz
    qz = cy * cx * sz - sy * sx * cz
    return (qx, qy, qz, qw)


def _quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def _quat_to_euler_deg(q):
    """Approximate Unity Quaternion.eulerAngles (ZXY order) in degrees."""
    qx, qy, qz, qw = q
    m = sp.compose_trs((0.0, 0.0, 0.0), (qx, qy, qz, qw), (1.0, 1.0, 1.0))[:3, :3]
    # R = Ry * Rx * Rz -> m[1,2] = -sin(x)
    sx = max(-1.0, min(1.0, -float(m[1, 2])))
    x = math.asin(sx)
    if abs(sx) < 0.99999:
        y = math.atan2(float(m[0, 2]), float(m[2, 2]))
        z = math.atan2(float(m[1, 0]), float(m[1, 1]))
    else:
        y = math.atan2(-float(m[2, 0]), float(m[0, 0]))
        z = 0.0
    return (math.degrees(x), math.degrees(y), math.degrees(z))


def _do_random(g: sp.SceneGraph, comp_doc, type_name: str):
    """Offline equivalent of com.sfbgames.general.transform.Random*.DoRandom() seeded with PickSeed."""
    rng = _UnityRandom(sp.pick_seed(g, comp_doc, type_name))
    f = comp_doc.fields
    go_id = as_int(f['m_GameObject']['fileID'])
    own_tr = g.tr_of_go.get(go_id, 0)

    def target_tr():
        t = ref_to_tr(g, f.get('target'))
        return t or own_tr

    if type_name == 'RandomRotation':
        tr_id = target_tr()
        if not tr_id or tr_id not in g.by_id:
            return False
        tr = g.by_id[tr_id]
        lr = tr.fields.get('m_LocalRotation') or {}
        q = (as_float(lr.get('x', 0)), as_float(lr.get('y', 0)), as_float(lr.get('z', 0)), as_float(lr.get('w', 1)))
        ex, ey, ez = _quat_to_euler_deg(q)
        if as_bool(f.get('useX')):
            ex = rng.range_float(as_float(f.get('xMin')), as_float(f.get('xMax')))
        if as_bool(f.get('useY')):
            ey = rng.range_float(as_float(f.get('yMin')), as_float(f.get('yMax')))
        if as_bool(f.get('useZ')):
            ez = rng.range_float(as_float(f.get('zMin')), as_float(f.get('zMax')))
        nq = _euler_to_quat(ex, ey, ez)
        tr.fields['m_LocalRotation'] = {
            'x': repr(nq[0]),
            'y': repr(nq[1]),
            'z': repr(nq[2]),
            'w': repr(nq[3]),
        }
        return True

    if type_name == 'RandomRotationState':
        tr_id = target_tr()
        rots = f.get('rotations') or []
        if not tr_id or tr_id not in g.by_id or not rots:
            return False
        pick = rots[rng.range_int(0, len(rots))]
        nq = _euler_to_quat(as_float(pick.get('x')), as_float(pick.get('y')), as_float(pick.get('z')))
        g.by_id[tr_id].fields['m_LocalRotation'] = {
            'x': repr(nq[0]),
            'y': repr(nq[1]),
            'z': repr(nq[2]),
            'w': repr(nq[3]),
        }
        return True

    if type_name == 'RandomScale':
        tr_id = target_tr()
        if not tr_id or tr_id not in g.by_id:
            return False
        tr = g.by_id[tr_id]
        ls = tr.fields.get('m_LocalScale') or {}
        sx, sy, sz = as_float(ls.get('x', 1)), as_float(ls.get('y', 1)), as_float(ls.get('z', 1))
        if as_bool(f.get('useXForAll')):
            v = rng.range_float(as_float(f.get('xMin', 1)), as_float(f.get('xMax', 1)))
            sx = sy = sz = v
        else:
            if as_bool(f.get('useX')):
                sx = rng.range_float(as_float(f.get('xMin', 1)), as_float(f.get('xMax', 1)))
            if as_bool(f.get('useY')):
                sy = rng.range_float(as_float(f.get('yMin', 1)), as_float(f.get('yMax', 1)))
            if as_bool(f.get('useZ')):
                sz = rng.range_float(as_float(f.get('zMin', 1)), as_float(f.get('zMax', 1)))
        tr.fields['m_LocalScale'] = {'x': repr(sx), 'y': repr(sy), 'z': repr(sz)}
        return True

    if type_name == 'RandomPosition':
        tr_id = target_tr()
        if not tr_id or tr_id not in g.by_id:
            return False
        tr = g.by_id[tr_id]
        lp = tr.fields.get('m_LocalPosition') or {}
        px, py, pz = as_float(lp.get('x', 0)), as_float(lp.get('y', 0)), as_float(lp.get('z', 0))
        if as_bool(f.get('useX')):
            px = rng.range_float(as_float(f.get('xMin')), as_float(f.get('xMax')))
        if as_bool(f.get('useY')):
            py = rng.range_float(as_float(f.get('yMin')), as_float(f.get('yMax')))
        if as_bool(f.get('useZ')):
            pz = rng.range_float(as_float(f.get('zMin')), as_float(f.get('zMax')))
        tr.fields['m_LocalPosition'] = {'x': repr(px), 'y': repr(py), 'z': repr(pz)}
        return True

    if type_name == 'RandomFlip':
        tr_id = target_tr()
        if not tr_id or tr_id not in g.by_id:
            return False
        tr = g.by_id[tr_id]
        ls = tr.fields.get('m_LocalScale') or {}
        sx, sy, sz = as_float(ls.get('x', 1)), as_float(ls.get('y', 1)), as_float(ls.get('z', 1))
        chance = as_float(f.get('chanceOfFlipping', 0.5))
        if as_bool(f.get('flipAllSame')):
            if rng.value() < chance:
                if as_bool(f.get('flipX')):
                    sx = -sx
                if as_bool(f.get('flipY')):
                    sy = -sy
                if as_bool(f.get('flipZ')):
                    sz = -sz
        else:
            if as_bool(f.get('flipX')) and rng.value() < chance:
                sx = -sx
            if as_bool(f.get('flipY')) and rng.value() < chance:
                sy = -sy
            if as_bool(f.get('flipZ')) and rng.value() < chance:
                sz = -sz
        tr.fields['m_LocalScale'] = {'x': repr(sx), 'y': repr(sy), 'z': repr(sz)}
        return True

    if type_name == 'RandomMaterial':
        mats = f.get('materials') or []
        if not mats:
            return False
        chosen = mats[rng.range_int(0, len(mats))]
        mat_idx = as_int(f.get('materialIndex', 0))
        renderers = []
        if as_bool(f.get('singleTarget'), True):
            t = local_fid(f.get('target'))
            if t and t in g.by_id:
                renderers.append(g.by_id[t])
        else:
            for item in f.get('targets') or []:
                t = local_fid(item)
                if t and t in g.by_id:
                    renderers.append(g.by_id[t])
        if not renderers:
            mr = g.component(go_id, 23)
            if mr is not None:
                renderers.append(mr)
        for mr in renderers:
            mlist = list(mr.fields.get('m_Materials') or [])
            if 0 <= mat_idx < len(mlist):
                mlist[mat_idx] = dict(chosen)
                mr.fields['m_Materials'] = mlist
        return True

    return False


# --------------------------------------------------------------------------- Analysis state


class Analysis:
    def __init__(self, g: sp.SceneGraph):
        self.g = g
        self.marks: dict[int, Mark] = {}  # tr_id -> Mark
        self.why: dict[int, str] = {}  # tr_id -> reason string
        self.unknown_targets: dict[str, int] = {}
        self.global_values: dict[str, list[int]] = {}  # global_name -> [tr_id]
        self.global_uses: list[tuple[str, Mark, str]] = []
        self.unresolved: dict[str, int] = {}
        self.fsms = 0
        self.actions = 0
        self.globals = 0
        self.baked = 0
        self.combined = 0
        self.enemies: set[int] = set()  # enemy root tr_ids
        self.enemy_combiners: list = []  # MeshCombiner docs
        self.referenced: set[int] = set()  # tr_ids
        self.names: set[str] = set()
        self.still_animations: set[int] = set()  # component file_ids
        self.animations: list[tuple[int, int]] = []  # (comp_fid, target_tr_id)
        self.state_driven: set[int] = set()  # component file_ids
        self.movers: set[int] = set()  # tr_ids
        self.bodies: set[int] = set()  # rigidbody tr_ids
        self.secondary = 0

    def add(self, tr_id: int, mark: Mark, reason: str):
        if not tr_id:
            return
        if (mark & Mark.ANCHOR) and _motion_reason(reason):
            self.movers.add(tr_id)
        known = self.marks.get(tr_id, Mark.NONE)
        if (known & mark) == mark:
            return
        self.marks[tr_id] = known | mark
        before = self.why.get(tr_id)
        self.why[tr_id] = f'{before}+{reason}' if before else reason

    def add_ref(self, ref, mark: Mark, reason: str):
        self.add(ref_to_tr(self.g, ref), mark, reason)

    def unknown(self, what: str):
        self.unknown_targets[what] = self.unknown_targets.get(what, 0) + 1

    def global_value(self, name: str, tr_ids):
        lst = self.global_values.setdefault(name, [])
        for tid in tr_ids:
            if tid:
                lst.append(tid)

    def resolve_globals(self):
        for gname, mark, reason in self.global_uses:
            vals = self.global_values.get(gname)
            if vals:
                for tid in vals:
                    self.add(tid, mark, reason)
            elif mark == Mark.ANCHOR:
                key = f'{gname}:{reason}'
                self.unresolved[key] = self.unresolved.get(key, 0) + 1

    def enemy_of(self, tr_id: int) -> int:
        if not self.enemies:
            return 0
        cur = tr_id
        for _ in range(256):
            if not cur:
                return 0
            if cur in self.enemies:
                return cur
            cur = self.g.parent_of_tr.get(cur, 0)
        return 0

    def in_enemy(self, tr_id: int) -> bool:
        return self.enemy_of(tr_id) != 0

    def enemy_like(self, tr_id: int) -> bool:
        if self.enemy_of(tr_id):
            return True
        if not self.bodies:
            return False
        cur = tr_id
        for _ in range(256):
            if not cur:
                return False
            if cur in self.bodies:
                return True
            cur = self.g.parent_of_tr.get(cur, 0)
        return False


# --------------------------------------------------------------------------- MeshCombiner.ValidObject


def mcs_search_parents(g: sp.SceneGraph, combiner_doc) -> list[int]:
    """Return list of search parent GameObject fileIDs for a MeshCombiner."""
    opts = combiner_doc.fields.get('searchOptions') or {}
    parents = []
    p = local_fid(opts.get('parent'))
    if p and p in g.by_id:
        parents.append(p)
    for item in opts.get('parentGOs') or []:
        fid = local_fid(item)
        if fid and fid in g.by_id:
            parents.append(fid)
    return parents


def mcs_enemy_combiner(g: sp.SceneGraph, combiner_doc, parent_gos: list[int], analysis: Analysis) -> bool:
    if not analysis.enemies:
        return False
    cgo = as_int(combiner_doc.fields['m_GameObject']['fileID'])
    ctr = g.tr_of_go.get(cgo, 0)
    if analysis.in_enemy(ctr):
        return True
    return bool(parent_gos) and all(analysis.in_enemy(g.tr_of_go.get(p, 0)) for p in parent_gos)


def renderer_world_bounds(g: sp.SceneGraph, tr_id: int, rel_mesh, wcache):
    """Compute world-space AABB (min3, max3) of a MeshRenderer from its mesh's local AABB."""
    aabb = rel_mesh['m_LocalAABB']
    c = np.array([aabb['m_Center']['x'], aabb['m_Center']['y'], aabb['m_Center']['z']], dtype=np.float64)
    e = np.array([aabb['m_Extent']['x'], aabb['m_Extent']['y'], aabb['m_Extent']['z']], dtype=np.float64)
    mat = g.world_matrix(tr_id, wcache)
    wc = mat[:3, :3] @ c + mat[:3, 3]
    we = np.abs(mat[:3, :3]) @ e
    return wc - we, wc + we


def mcs_valid_object(g: sp.SceneGraph, combiner_doc, tr_id: int, mesh_cache, wcache) -> bool:
    """Offline equivalent of MeshCombiner.ValidObject(parent, t, Mesh, checkConditions=true)."""
    tr = g.by_id.get(tr_id)
    if tr is None:
        return False
    go_id = as_int(tr.fields['m_GameObject']['fileID'])
    go = g.by_id.get(go_id)
    if go is None:
        return False
    opts = combiner_doc.fields.get('searchOptions') or {}
    if as_bool(opts.get('onlyActive'), True) and not g.active_in_hierarchy(go_id):
        return False
    if as_bool(opts.get('onlyStatic'), False) and not (as_int(go.fields.get('m_StaticEditorFlags', 0)) & 1):
        return False
    mr = g.component(go_id, 23)
    if mr is None:
        return False
    if as_bool(opts.get('onlyActiveMeshRenderers'), True) and str(mr.fields.get('m_Enabled', '1')) == '0':
        return False
    mf = g.component(go_id, 33)
    if mf is None:
        return False
    mkey = sp.mesh_key(mf.fields.get('m_Mesh'))
    if mkey is None:
        return False
    rel = sp.load_mesh_release(g, mkey, mesh_cache)
    if rel is None:
        return False
    vcount = int(rel['m_VertexData']['m_VertexCount'])
    if vcount == 0:
        return False
    if as_bool(opts.get('useLayerMask')):
        bits = as_int((opts.get('layerMask') or {}).get('m_Bits', 0xFFFFFFFF))
        layer = g.layer_of(go_id)
        if not (bits & (1 << layer)):
            return False
    if as_bool(opts.get('useTag')):
        tag = str(opts.get('tag') or '')
        if tag and g.tag_of(go_id) != tag:
            return False
    if as_bool(opts.get('useNameContains')):
        go_name = str(go.fields.get('m_Name', ''))
        patterns = [str(x) for x in (opts.get('nameContainList') or []) if x]
        if patterns and not any(pat in go_name for pat in patterns):
            return False
    if as_bool(opts.get('useVertexInputLimit')):
        limit = as_int(opts.get('vertexInputLimit', 5000))
        if vcount > limit:
            return False
    if as_bool(opts.get('useComponentsFilter')):
        cond = as_int(opts.get('componentCondition', 0))  # 0=And, 1=Or, 2=Not
        names = [str(x) for x in (opts.get('componentNameList') or []) if x]
        if names:
            present = set()
            for cid in g.comps_of_go.get(go_id, ()):
                cd = g.by_id.get(cid)
                if cd is None:
                    continue
                if cd.class_id == 114:
                    sn = g.script_name(cd)
                    if sn:
                        present.add(sn)
                else:
                    present.add(cd.class_name)
            if cond == 0 and not all(n in present for n in names):
                return False
            if cond == 1 and not any(n in present for n in names):
                return False
            if cond == 2 and any(n in present for n in names):
                return False
    combine_mode = as_int(combiner_doc.fields.get('combineMode', 0))
    if combine_mode == 0 and as_bool(opts.get('useMaxBoundsFactor')):
        factor = as_float(opts.get('maxBoundsFactor', 1.5))
        cell_size = as_float(combiner_doc.fields.get('cellSize', 32))
        max_len = cell_size * factor
        bmin, bmax = renderer_world_bounds(g, tr_id, rel, wcache)
        size = bmax - bmin
        if size[0] > max_len or size[1] > max_len or size[2] > max_len:
            return False
    if as_bool(opts.get('useSearchBox')):
        sb = opts.get('searchBoxBounds') or {}
        sc = sb.get('m_Center') or {}
        se = sb.get('m_Extent') or {}
        smin = np.array(
            [
                as_float(sc.get('x')) - as_float(se.get('x')),
                as_float(sc.get('y')) - as_float(se.get('y')),
                as_float(sc.get('z')) - as_float(se.get('z')),
            ],
            dtype=np.float64,
        )
        smax = np.array(
            [
                as_float(sc.get('x')) + as_float(se.get('x')),
                as_float(sc.get('y')) + as_float(se.get('y')),
                as_float(sc.get('z')) + as_float(se.get('z')),
            ],
            dtype=np.float64,
        )
        bmin, bmax = renderer_world_bounds(g, tr_id, rel, wcache)
        mid = (bmin + bmax) * 0.5
        if np.any(mid < smin) or np.any(mid > smax):
            return False
    # Ignore objects that already belong to this combiner's own output or have MCSDynamicObject
    for cid in g.comps_of_go.get(go_id, ()):
        cd = g.by_id.get(cid)
        if cd is not None and cd.class_id == 114 and g.script_name(cd) == 'CachedComponents':
            return False
    return True


# --------------------------------------------------------------------------- PlayMaker FSM analysis


def _get_fsm_dict(g: sp.SceneGraph, mb_doc):
    fsm = mb_doc.fields.get('fsm')
    if isinstance(fsm, dict) and (fsm.get('states') or (fsm.get('variables') or {})):
        return fsm
    tpl_ref = mb_doc.fields.get('fsmTemplate')
    if isinstance(tpl_ref, dict):
        guid = tpl_ref.get('guid')
        fid = as_int(tpl_ref.get('fileID', 0))
        if guid and guid in g.info.db.by_guid:
            asset = g.info.db.by_guid[guid]
            if asset.is_yaml and fid in asset.docs:
                return asset.docs[fid].fields.get('fsm')
    return fsm


def _fsm_values(g: sp.SceneGraph, fsm_go, locals_map: dict[str, list[int]]) -> list[int]:
    if not isinstance(fsm_go, dict):
        return []
    use_var = as_bool(fsm_go.get('useVariable'))
    name = fsm_go.get('name') or ''
    if use_var and name and name in locals_map:
        return [t for t in locals_map[name] if t]
    tid = ref_to_tr(g, fsm_go.get('value'))
    return [tid] if tid else []


def _fsm_owner_targets(g: sp.SceneGraph, owner_default, owner_tr: int, locals_map: dict[str, list[int]]) -> list[int]:
    if not isinstance(owner_default, dict):
        return []
    if as_int(owner_default.get('ownerOption', 0)) == 0:
        return [owner_tr] if owner_tr else []
    return _fsm_values(g, owner_default.get('gameObject'), locals_map)


def _collect_fsm_references(g: sp.SceneGraph, fsm: dict, states: list, analysis: Analysis):
    def note_ref(ref):
        tid = ref_to_tr(g, ref)
        if tid:
            analysis.referenced.add(tid)

    def note_name(val):
        if isinstance(val, str) and val:
            analysis.names.add(val)

    def note_arr(item):
        if not isinstance(item, dict):
            return
        for r in item.get('objectReferences') or []:
            note_ref(r)
        for s in item.get('stringValues') or []:
            note_name(s)

    variables = fsm.get('variables') or {}
    for key in ('gameObjectVariables', 'objectVariables', 'stringVariables', 'arrayVariables'):
        for item in variables.get(key) or []:
            if key == 'arrayVariables':
                note_arr(item)
            elif key == 'stringVariables':
                note_name(item.get('value') if isinstance(item, dict) else None)
            elif isinstance(item, dict):
                note_ref(item.get('value'))

    for state in states:
        ad = state.get('actionData') if isinstance(state, dict) else None
        if not isinstance(ad, dict):
            continue
        for key in (
            'fsmGameObjectParams',
            'fsmOwnerDefaultParams',
            'unityObjectParams',
            'fsmObjectParams',
            'fsmEventTargetParams',
            'fsmVarParams',
            'fsmArrayParams',
            'fsmStringParams',
            'stringParams',
            'fsmPropertyParams',
        ):
            for item in ad.get(key) or []:
                if item is None:
                    continue
                if key in ('fsmGameObjectParams', 'fsmObjectParams'):
                    if isinstance(item, dict):
                        note_ref(item.get('value'))
                elif key == 'fsmOwnerDefaultParams':
                    if isinstance(item, dict) and isinstance(item.get('gameObject'), dict):
                        note_ref(item['gameObject'].get('value'))
                elif key == 'fsmEventTargetParams':
                    if isinstance(item, dict):
                        go_p = item.get('gameObject')
                        if isinstance(go_p, dict) and isinstance(go_p.get('gameObject'), dict):
                            note_ref(go_p['gameObject'].get('value'))
                elif key == 'fsmVarParams':
                    if isinstance(item, dict):
                        note_ref(item.get('objectReference'))
                        note_name(item.get('stringValue'))
                elif key == 'fsmArrayParams':
                    note_arr(item)
                elif key == 'fsmStringParams':
                    if isinstance(item, dict):
                        note_name(item.get('value'))
                elif key == 'fsmPropertyParams':
                    if isinstance(item, dict) and isinstance(item.get('TargetObject'), dict):
                        note_ref(item['TargetObject'].get('value'))
                elif key == 'stringParams':
                    note_name(item)
                else:
                    note_ref(item)


def _player_unknown_mark(action: str) -> Mark:
    if action in READ_ONLY_ACTIONS:
        return Mark.NONE
    if action in SELF_ACTIONS:
        return Mark.ANCHOR
    return Mark.EXCLUDE


def _analyze_fsm(
    g: sp.SceneGraph,
    owner_doc,
    analysis: Analysis,
    player_rules: bool,
    collect_references: bool,
):
    fsm = _get_fsm_dict(g, owner_doc)
    if not isinstance(fsm, dict):
        return
    states = fsm.get('states') or []
    if not states:
        return
    analysis.fsms += 1
    if collect_references:
        _collect_fsm_references(g, fsm, states, analysis)

    owner_go = as_int(owner_doc.fields['m_GameObject']['fileID'])
    owner_tr = g.tr_of_go.get(owner_go, 0)
    variables = fsm.get('variables') or {}
    locals_map: dict[str, list[int]] = {}
    for var in variables.get('gameObjectVariables') or []:
        if isinstance(var, dict) and var.get('name') is not None:
            tid = ref_to_tr(g, var.get('value'))
            locals_map[str(var['name'])] = [tid] if tid else []
    own = set(locals_map.keys())
    array_items = []
    for arr in variables.get('arrayVariables') or []:
        if isinstance(arr, dict):
            for ref in arr.get('objectReferences') or []:
                tid = ref_to_tr(g, ref)
                if tid:
                    array_items.append(tid)

    found: set[str] = set()
    found_under: dict[str, list[int]] = {}
    actions_list: list[tuple[str, list[tuple[str, object]]]] = []

    for state in states:
        ad = state.get('actionData') if isinstance(state, dict) else None
        if not isinstance(ad, dict):
            continue
        names = ad.get('actionNames') or []
        if not names:
            continue
        enabled = _hex_bytes(ad.get('actionEnabled'))
        starts = _hex_i32_list(ad.get('actionStartIndex'))
        types = _hex_i32_list(ad.get('paramDataType'))
        positions = _hex_i32_list(ad.get('paramDataPos'))
        param_names = ad.get('paramName') or []
        if not starts or not types or not positions:
            continue
        for a, raw_name in enumerate(names):
            if enabled and a < len(enabled) and not enabled[a]:
                continue
            action = _short_name(raw_name)
            first = starts[a] if a < len(starts) else len(types)
            last = starts[a + 1] if a + 1 < len(starts) else len(types)
            params: list[tuple[str, object]] = []
            for p in range(first, min(last, len(types))):
                kind = types[p]
                pos = positions[p] if p < len(positions) else -1
                if kind == PARAM_FSM_GAMEOBJECT:
                    lname = 'fsmGameObjectParams'
                elif kind == PARAM_FSM_OWNER_DEFAULT:
                    lname = 'fsmOwnerDefaultParams'
                elif kind in (PARAM_OBJECT_REFERENCE, PARAM_GAMEOBJECT):
                    lname = 'unityObjectParams'
                elif kind == PARAM_FSM_OBJECT:
                    lname = 'fsmObjectParams'
                elif kind == PARAM_FSM_PROPERTY:
                    lname = 'fsmPropertyParams'
                elif kind == PARAM_FSM_ARRAY:
                    lname = 'fsmArrayParams'
                elif kind == PARAM_FSM_BOOL and action == 'ActivateGameObject':
                    lname = 'fsmBoolParams'
                else:
                    continue
                items = ad.get(lname)
                if not isinstance(items, list) or pos < 0 or pos >= len(items):
                    continue
                pname = str(param_names[p]) if p < len(param_names) else ''
                params.append((f'{kind}:{pname}', items[pos]))
            actions_list.append((action, params))
            analysis.actions += 1

            finds = action in FINDING_ACTIONS
            copies = action == 'SetGameObject'
            from_array = action == 'ArrayGet'
            if not (finds or copies or from_array or action in CHILD_ACTIONS or action == 'CreateObjectAdvanced'):
                continue
            source = None
            if copies:
                for pkey, pval in params:
                    if pkey == f'{PARAM_FSM_GAMEOBJECT}:gameObject':
                        source = pval
            for pkey, pval in params:
                if not pkey.startswith(f'{PARAM_FSM_GAMEOBJECT}:'):
                    continue
                if copies and pkey == f'{PARAM_FSM_GAMEOBJECT}:gameObject':
                    continue
                if not isinstance(pval, dict) or not as_bool(pval.get('useVariable')):
                    continue
                vname = str(pval.get('name') or '')
                if not vname:
                    continue
                vlist = locals_map.setdefault(vname, [])
                if finds:
                    found.add(vname)
                elif action in ('GetChild', 'FindChild'):
                    plist = found_under.setdefault(vname, [])
                    for tkey, tval in params:
                        if tkey.startswith(f'{PARAM_FSM_OWNER_DEFAULT}:'):
                            plist.extend(_fsm_owner_targets(g, tval, owner_tr, locals_map))
                elif copies:
                    if (
                        player_rules
                        and isinstance(source, dict)
                        and as_bool(source.get('useVariable'))
                        and str(source.get('name') or '') not in own
                    ):
                        analysis.global_uses.append((str(source.get('name') or ''), Mark.EXCLUDE, 'SetGameObject copy'))
                    copied = _fsm_values(g, source, locals_map)
                    vlist.extend(copied)
                    if vname not in own:
                        analysis.global_value(vname, copied)
                elif from_array:
                    vlist.extend(array_items)

    owner_path = g.hierarchy_path(owner_tr, 3)
    for action, params in actions_list:
        if (
            action in ANCHOR_ACTIONS
            or action.startswith('DOTweenTransform')
            or action in ('ActivateChildren', 'DestroyChildren')
        ):
            mark = Mark.ANCHOR
        elif action in OWN_ACTIONS:
            mark = Mark.OWN
        elif action in CHILD_ACTIONS:
            mark = Mark.NO_CHILD
        else:
            mark = Mark.NONE

        eff_action = action
        for pkey, pval in params:
            if (
                pkey == f'{PARAM_FSM_BOOL}:recursive'
                and isinstance(pval, dict)
                and (as_bool(pval.get('useVariable'), True) or as_bool(pval.get('value'), True))
            ):
                eff_action = 'ActivateGameObjectRecursive'

        if eff_action == 'SetProperty':
            for pkey, pval in params:
                if not pkey.startswith(f'{PARAM_FSM_PROPERTY}:') or not isinstance(pval, dict):
                    continue
                tobj = pval.get('TargetObject')
                if not isinstance(tobj, dict):
                    continue
                tfid = local_fid(tobj.get('value'))
                tdoc = g.by_id.get(tfid)
                if tdoc is None:
                    continue
                prop = str(pval.get('PropertyName') or '')
                if tdoc.class_id in (23, 33, 137, 199, 212):  # Renderer / MeshFilter
                    analysis.add(ref_to_tr(g, tobj.get('value')), Mark.OWN, 'SetProperty')
                elif tdoc.class_id in (1, 4, 224):  # GameObject / Transform
                    analysis.add(ref_to_tr(g, tobj.get('value')), Mark.ANCHOR, f'SetProperty:{prop}')
            continue

        if mark == Mark.NONE:
            if not player_rules:
                continue
            mark = _player_unknown_mark(eff_action)
            if mark == Mark.NONE:
                continue
            eff_action = f'unknown:{eff_action}'
            analysis.unknown(eff_action)

        for pkey, pval in params:
            val = pval
            if pkey.startswith(f'{PARAM_FSM_OWNER_DEFAULT}:'):
                if not isinstance(val, dict):
                    continue
                if as_int(val.get('ownerOption', 0)) == 0:
                    analysis.add(owner_tr, mark, eff_action)
                    continue
                val = val.get('gameObject')
            elif pkey != f'{PARAM_FSM_GAMEOBJECT}:gameObject':
                continue
            if not isinstance(val, dict):
                continue
            use_var = as_bool(val.get('useVariable'))
            vname = str(val.get('name') or '') if use_var else ''
            if use_var and vname:
                if vname not in own:
                    analysis.global_uses.append((vname, mark, eff_action))
                    if vname not in locals_map:
                        analysis.globals += 1
                        analysis.unknown(f'global {vname} {eff_action}')
                elif vname in found:
                    analysis.unknown(f'{owner_path} {eff_action} {vname}')
                    if mark == Mark.ANCHOR:
                        key = f'found {vname}:{eff_action}'
                        analysis.unresolved[key] = analysis.unresolved.get(key, 0) + 1
                if mark != Mark.NO_CHILD and vname in found_under:
                    for p_tr in found_under[vname]:
                        analysis.add(p_tr, Mark.EXCLUDE, f'{eff_action} found child')
            for tid in _fsm_values(g, val, locals_map):
                analysis.add(tid, mark, eff_action)


# --------------------------------------------------------------------------- Known scripts


def _anchor_all(fields: dict, analysis: Analysis, name: str, *list_names: str):
    for lname in list_names:
        for item in fields.get(lname) or []:
            analysis.add_ref(item, Mark.ANCHOR, name)


def _known(g: sp.SceneGraph, doc, name: str, analysis: Analysis, bake: bool) -> bool:
    f = doc.fields
    go_id = as_int(f['m_GameObject']['fileID'])
    tr_id = g.tr_of_go.get(go_id, 0)

    if name in ('RandomRotation', 'RandomScale', 'RandomRotationState'):
        target = ref_to_tr(g, f.get('target')) or tr_id
        on_awake = as_bool(f.get('onAwake'), True)
        on_enable = as_bool(f.get('onEnable'), False)
        if analysis.in_enemy(tr_id):
            if bake:
                _do_random(g, doc, name)
            f['onAwake'] = '0'
            if 'onEnable' in f:
                f['onEnable'] = '0'
            analysis.baked += 1
            return True
        if on_enable:
            analysis.add(target, Mark.ANCHOR, name)
        elif on_awake and bake:
            if _do_random(g, doc, name):
                f['onAwake'] = '0'
                analysis.baked += 1
            else:
                analysis.add(target, Mark.ANCHOR, name)
        return True

    if name == 'RandomVariant':
        if not as_bool(f.get('onAwake'), True) and not as_bool(f.get('onEnable'), True):
            return True
        for v in f.get('variants') or []:
            analysis.add_ref(v, Mark.ANCHOR, name)
        return True

    if name == 'RandomDestroyObject':
        analysis.add_ref(f.get('target'), Mark.ANCHOR, name)
        return True

    if name == 'RandomForce':
        analysis.add_ref(f.get('rigidbody'), Mark.ANCHOR, name)
        analysis.add_ref(f.get('target'), Mark.ANCHOR, name)
        return True

    if name == 'DeactivateSelf':
        analysis.add(tr_id, Mark.ANCHOR, name)
        return True

    if name == 'LightFlicker':
        _anchor_all(f, analysis, name, 'lightOff', 'lightOn')
        return True

    if name in ('RandomMaterial', 'RandomPosition', 'RandomFlip'):
        on_awake = as_bool(f.get('onAwake'), True)
        on_enable = as_bool(f.get('onEnable'), False)
        targets = [ref_to_tr(g, f.get('target')), *(ref_to_tr(g, item) for item in (f.get('targets') or []))]
        targets = [t for t in targets if t] or [tr_id]
        mark = Mark.OWN if name == 'RandomMaterial' else Mark.ANCHOR
        if analysis.in_enemy(tr_id):
            if bake:
                _do_random(g, doc, name)
            f['onAwake'] = '0'
            if 'onEnable' in f:
                f['onEnable'] = '0'
            analysis.baked += 1
            return True
        if on_enable or (on_awake and not bake):
            for t in targets:
                analysis.add(t, mark, name)
        elif on_awake and bake:
            if _do_random(g, doc, name):
                f['onAwake'] = '0'
                analysis.baked += 1
            else:
                for t in targets:
                    analysis.add(t, mark, name)
        return True

    if name == 'RandomNumberEnabled':
        _anchor_all(f, analysis, name, 'gameObjects')
        return True

    if name == 'PMGlobalBoolToState':
        _anchor_all(f, analysis, name, 'statesTrue', 'statesFalse')
        return True

    if name == 'PlaySourceThenDeactivate':
        analysis.add_ref(f.get('deactivateTarget'), Mark.ANCHOR, name)
        return True

    if name == 'BlobTrailSpawn':
        _anchor_all(f, analysis, name, 'pool')
        analysis.add_ref(f.get('wiggle'), Mark.ANCHOR, name)
        return True

    if name == 'BlobTrailPiece':
        analysis.add(tr_id, Mark.ANCHOR, name)
        analysis.add_ref(f.get('scaleTarget'), Mark.ANCHOR, name)
        analysis.add_ref(f.get('parent'), Mark.ANCHOR, name)
        return True

    if name in ('RandomExplosiveForce', 'RandomAngularVelocity'):
        analysis.add_ref(f.get('rigidbody'), Mark.ANCHOR, name)
        return True

    if name in (
        'TransformLock',
        'SpinGameObject',
        'SetRotationEveryFrame',
        'SetOnGround',
        'RotateAroundAxis',
        'MCSDynamicObject',
    ):
        analysis.add(tr_id, Mark.ANCHOR, name)
        return True

    if name == 'DeactivateRenderer':
        analysis.add_ref(f.get('renderer'), Mark.OWN, name)
        return True

    if name in ('VideoPlayer', 'UnityEngine_Video_VideoPlayer'):
        analysis.add(tr_id, Mark.OWN, name)
        refs = []
        collect_local_refs(f, refs)
        for fid in refs:
            analysis.add(ref_to_tr(g, {'fileID': str(fid)}), Mark.OWN, name)
        return True

    if name in ('RotationAnimationScript', 'ScaleAnimationScript', 'PositionAnimationScript'):
        if doc.file_id in analysis.still_animations:
            return True
        target_self = as_bool(f.get('targetSelf'), True)
        target = 0 if target_self else ref_to_tr(g, f.get('target'))
        analysis.animations.append((doc.file_id, target or tr_id))
        return True

    if name == 'SetPMGlobalGameObject':
        t = ref_to_tr(g, f.get('gameObject'))
        analysis.add(t, Mark.ANCHOR, name)
        gname = str(f.get('pmGlobalGameObject') or '')
        if gname and t:
            analysis.global_value(gname, [t])
        return True

    return name in (
        'RandomDeactivateBehaviour',
        'EnableBehaviourAfter',
        'AnimationState',
        'PlatformSpecificAnimation',
        'PlaySourceOnCollisionEnter',
        'WaitThenPlaySource',
        'TestFlipper',
    )


def _known_player(g: sp.SceneGraph, doc, name: str, analysis: Analysis) -> bool:
    f = doc.fields
    go_id = as_int(f['m_GameObject']['fileID'])
    tr_id = g.tr_of_go.get(go_id, 0)

    if name == 'CharacterAndCamera':
        analysis.add(tr_id, Mark.ANCHOR, name)
        for fld in ('character', 'camera', 'cameraRotateMe'):
            analysis.add_ref(f.get(fld), Mark.ANCHOR, name)
        return True
    if name in ('PMGlobalFloatToRotation', 'ActivateGameObject'):
        analysis.add_ref(f.get('target'), Mark.ANCHOR, name)
        return True
    if name == 'PMGlobalVectorsToTransform':
        analysis.add_ref(f.get('gameObject'), Mark.ANCHOR, name)
        return True
    if name == 'PMFollow':
        analysis.add(tr_id, Mark.ANCHOR, name)
        return True
    if name == 'PMGlobalBoolsToState':
        _anchor_all(f, analysis, name, 'statesTrue', 'statesFalse')
        return True
    if name == 'PMKeyOrCon':
        _anchor_all(f, analysis, name, 'keyboardObjects', 'controllerObjects')
        return True
    if name == 'PMGlobalIntToState':
        for st in f.get('states') or []:
            if isinstance(st, dict):
                for item in st.get('gameObjects') or []:
                    analysis.add_ref(item, Mark.ANCHOR, name)
        return True
    if name in ('ActiveResetter', 'TransformResetter'):
        for pt in f.get('resetPoints') or []:
            if not isinstance(pt, dict):
                continue
            if name == 'ActiveResetter':
                gid = local_fid(pt.get('gameObject'))
                if gid and gid in g.by_id:
                    cur_active = str(g.by_id[gid].fields.get('m_IsActive', '1')) != '0'
                    if cur_active != as_bool(pt.get('active'), not cur_active):
                        analysis.add(g.tr_of_go.get(gid, 0), Mark.ANCHOR, name)
            else:
                tid = local_fid(pt.get('transform'))
                tdoc = g.by_id.get(tid)
                if tdoc is None:
                    continue
                if _transform_differs_from_point(tdoc.fields, pt):
                    analysis.add(tid, Mark.ANCHOR, name)
        return True
    if name == 'RuntimeReparent':
        analysis.add(tr_id, Mark.ANCHOR, name)
        return True
    return name in (
        'RigidbodyResetter',
        'CloneRestter',
        'PMTransformToGlobalVectors',
        'SetPMGlobalFloat',
        'SetPMGlobalBool',
        'PlatformLightSettings',
        'PlayRandomClipAtInterval',
        'SetVideoClip',
        'HideMouse',
        'ShowFramerate',
        'CrowCountryKeyMapCheck',
        'KeyboardOrControllerCheck',
        'CrowCountryCamEffect',
        'SplitMirror',
    )


def _vec_close(a, b, keys, tol=1e-5) -> bool:
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    return all(abs(as_float(a.get(k)) - as_float(b.get(k))) <= tol for k in keys)


def _transform_differs_from_point(tr_fields: dict, pt: dict) -> bool:
    if not _vec_close(tr_fields.get('m_LocalPosition'), pt.get('localPosition'), 'xyz'):
        return True
    if not _vec_close(tr_fields.get('m_LocalScale'), pt.get('localScale'), 'xyz'):
        return True
    lr, pr = tr_fields.get('m_LocalRotation'), pt.get('localRotation')
    if not isinstance(lr, dict) or not isinstance(pr, dict):
        return True
    dot = sum(as_float(lr.get(k)) * as_float(pr.get(k)) for k in 'xyzw')
    return abs(abs(dot) - 1.0) > 1e-4


# --------------------------------------------------------------------------- Main Analyze + Secondary + Blocker


def _secondary(g: sp.SceneGraph, analysis: Analysis, bake: bool, player_rules: bool, max_part_verts: int, mesh_cache):
    still = []
    for comp_fid, target_tr in analysis.animations:
        if not bake or player_rules or comp_fid in analysis.state_driven:
            continue
        # Check Small(target_tr)
        sub_trs = g.subtree_transforms(target_tr)
        mfs = []
        for tid in sub_trs:
            gid = as_int(g.by_id[tid].fields['m_GameObject']['fileID'])
            mf = g.component(gid, 33)
            if mf is not None:
                mfs.append(mf)
        if not mfs:
            continue
        small = True
        for mf in mfs:
            mkey = sp.mesh_key(mf.fields.get('m_Mesh'))
            if mkey is None:
                continue
            rel = sp.load_mesh_release(g, mkey, mesh_cache)
            if rel is not None and int(rel['m_VertexData']['m_VertexCount']) > max_part_verts:
                small = False
                break
        if not small:
            continue
        # Walk up to nearest Rigidbody
        body = target_tr
        while body:
            gid = as_int(g.by_id[body].fields['m_GameObject']['fileID'])
            if g.component(gid, 54) is not None:
                break
            body = g.parent_of_tr.get(body, 0)
        if not body or body == target_tr or enemy_root_of(g, body):
            continue
        # Check whether target_tr's parent chain up to body has any mover
        moved = False
        cur = g.parent_of_tr.get(target_tr, 0)
        while cur:
            if cur in analysis.movers:
                moved = True
                break
            if cur == body:
                break
            cur = g.parent_of_tr.get(cur, 0)
        if not moved:
            continue
        still.append((comp_fid, target_tr))
        analysis.bodies.add(body)

    still_set = set(still)
    for comp_fid, _ in still:
        doc = g.by_id.get(comp_fid)
        if doc is not None:
            doc.fields['m_Enabled'] = '0'
    for comp_fid, target_tr in analysis.animations:
        if (comp_fid, target_tr) not in still_set:
            doc = g.by_id.get(comp_fid)
            sname = g.script_name(doc) if doc is not None else 'AnimationScript'
            analysis.add(target_tr, Mark.ANCHOR, sname or 'AnimationScript')
    analysis.secondary = len(still)


def analyze(
    g: sp.SceneGraph,
    bake: bool = False,
    player_rules: bool = False,
    collect_references: bool = False,
    enemies_enabled: bool = True,
    max_part_verts: int = MAX_PART_VERTICES_DEFAULT,
    mesh_cache=None,
) -> Analysis:
    """Offline equivalent of Merge.Analyze(scene, scripts, bake)."""
    if mesh_cache is None:
        mesh_cache = {}
    wcache = {}
    analysis = Analysis(g)

    if enemies_enabled:
        for d in g.sc.docs:
            if d.class_id == 54:  # Rigidbody
                go_id = as_int(d.fields['m_GameObject']['fileID'])
                go = g.by_id.get(go_id)
                if go is not None and enemy_named(str(go.fields.get('m_Name', ''))):
                    tr_id = g.tr_of_go.get(go_id, 0)
                    if tr_id:
                        analysis.enemies.add(tr_id)

    # PlatformSpecificAnimation (onNS == false -> stillAnimations unless stateDriven)
    if bake:
        for d in g.sc.docs:
            if d.class_id != 114:
                continue
            sn = g.script_name(d)
            if sn == 'AnimationState':
                for item in d.fields.get('animations') or []:
                    fid = local_fid(item)
                    if fid:
                        analysis.state_driven.add(fid)
            elif sn == 'RandomDeactivateBehaviour':
                fid = local_fid(d.fields.get('target'))
                if fid:
                    analysis.state_driven.add(fid)
            elif sn == 'EnableBehaviourAfter':
                fid = local_fid(d.fields.get('behaviour'))
                if fid:
                    analysis.state_driven.add(fid)
        for d in g.sc.docs:
            if d.class_id != 114 or g.script_name(d) != 'PlatformSpecificAnimation':
                continue
            if as_bool(d.fields.get('onNS'), True):
                continue
            for item in d.fields.get('animationScripts') or []:
                fid = local_fid(item)
                if fid and fid not in analysis.state_driven:
                    analysis.still_animations.add(fid)

    # Walk every component in the scene
    for d in list(g.sc.docs):
        if d.class_id in (1, 4, 224) or 'm_GameObject' not in d.fields:
            continue
        go_id = as_int(d.fields['m_GameObject']['fileID'])
        tr_id = g.tr_of_go.get(go_id, 0)
        if not tr_id:
            continue
        if d.class_id in EXCLUDE_CLASS_IDS:
            analysis.add(tr_id, Mark.EXCLUDE, CLASS_NAMES_FOR_MARK.get(d.class_id, d.class_name))
        elif d.class_id == 54:
            analysis.add(tr_id, Mark.ANCHOR, 'Rigidbody')
        elif d.class_id in (137, 198):
            analysis.add(tr_id, Mark.OWN, CLASS_NAMES_FOR_MARK[d.class_id])
        if d.class_id != 114:
            continue
        name = g.script_name(d)
        if not name:
            continue
        if name == 'PlayMakerFSM':
            _analyze_fsm(g, d, analysis, player_rules, collect_references)
            continue
        if name == 'MeshCombiner':
            parents = mcs_search_parents(g, d)
            if mcs_enemy_combiner(g, d, parents, analysis):
                analysis.enemy_combiners.append(d)
            else:
                seen_p = set()
                for pgo in parents:
                    if pgo in seen_p:
                        continue
                    seen_p.add(pgo)
                    ptr = g.tr_of_go.get(pgo, 0)
                    if not ptr:
                        continue
                    for sub_tr in g.subtree_transforms(ptr):
                        sub_go = as_int(g.by_id[sub_tr].fields['m_GameObject']['fileID'])
                        if g.component(sub_go, 23) is None:
                            continue
                        if mcs_valid_object(g, d, sub_tr, mesh_cache, wcache):
                            analysis.add(sub_tr, Mark.OWN, 'MeshCombiner')
                            analysis.combined += 1
            continue
        if name in INERT_SCRIPTS or (name.startswith('PlayMaker') and name != 'PlayMakerFSM'):
            continue
        if name == 'CachedComponents' and analysis.in_enemy(tr_id):
            continue
        if _known(g, d, name, analysis, bake):
            continue
        if player_rules and _known_player(g, d, name, analysis):
            continue
        # Unknown script: exclude itself and every scene object it references
        analysis.add(tr_id, Mark.EXCLUDE, name)
        refs = []
        collect_local_refs(d.fields, refs)
        for fid in refs:
            analysis.add(ref_to_tr(g, {'fileID': str(fid)}), Mark.EXCLUDE, f'ref:{name}')

    analysis.resolve_globals()
    _secondary(g, analysis, bake, player_rules, max_part_verts, mesh_cache)
    return analysis


def blocker(g: sp.SceneGraph, mr_doc, analysis: Analysis) -> tuple[str | None, int]:
    """Offline equivalent of Merge.Blocker(renderer, analysis, out anchor). Returns (reason_or_None, anchor_tr)."""
    go_id = as_int(mr_doc.fields['m_GameObject']['fileID'])
    start_tr = g.tr_of_go.get(go_id, 0)
    anchor = 0
    cur = start_tr
    for _ in range(256):
        if not cur or cur not in g.by_id:
            break
        mark = analysis.marks.get(cur, Mark.NONE)
        if mark:
            if mark & Mark.EXCLUDE:
                return f'exclude:{analysis.why[cur]}', anchor
            if cur == start_tr and (mark & Mark.OWN):
                return f'own:{analysis.why[cur]}', anchor
            if (mark & Mark.ANCHOR) and not anchor:
                anchor = cur
                if mark & Mark.NO_CHILD:
                    return f'nochild:{analysis.why[cur]}', anchor
        cur_go = as_int(g.by_id[cur].fields['m_GameObject']['fileID'])
        if not anchor and str(g.by_id[cur_go].fields.get('m_IsActive', '1')) == '0':
            return 'inactive', anchor
        cur = g.parent_of_tr.get(cur, 0)
    return None, anchor


# --------------------------------------------------------------------------- PlayerUses / FindNames / RandomAnchors


def find_names(g: sp.SceneGraph) -> tuple[set[str], list[str]]:
    """Offline equivalent of Merge.FindNames(roots). Returns (names_set, find_variables_list)."""
    names: set[str] = set()
    find_vars: list[str] = []
    for d in g.sc.docs:
        if d.class_id != 114 or g.script_name(d) != 'PlayMakerFSM':
            continue
        fsm = _get_fsm_dict(g, d)
        if not isinstance(fsm, dict):
            continue
        states = fsm.get('states') or []
        if not states:
            continue
        own: set[str] = set()
        held: set[str] = set()
        variables = fsm.get('variables') or {}
        for var in variables.get('stringVariables') or []:
            if not isinstance(var, dict):
                continue
            if var.get('name') is not None:
                own.add(str(var['name']))
            v = var.get('value')
            if isinstance(v, str) and v:
                held.add(v)
        for st in states:
            ad = st.get('actionData') if isinstance(st, dict) else None
            if not isinstance(ad, dict):
                continue
            for item in ad.get('fsmStringParams') or []:
                if isinstance(item, dict):
                    v = item.get('value')
                    if isinstance(v, str) and v:
                        held.add(v)
            for item in ad.get('stringParams') or []:
                if isinstance(item, str) and item:
                    held.add(item)
        go_id = as_int(d.fields['m_GameObject']['fileID'])
        tr_id = g.tr_of_go.get(go_id, 0)
        for st in states:
            ad = st.get('actionData') if isinstance(st, dict) else None
            if not isinstance(ad, dict):
                continue
            actions = ad.get('actionNames') or []
            starts = _hex_i32_list(ad.get('actionStartIndex'))
            types = _hex_i32_list(ad.get('paramDataType'))
            positions = _hex_i32_list(ad.get('paramDataPos'))
            strings = ad.get('fsmStringParams') or []
            if not actions or not starts or not types or not positions:
                continue
            for a, raw_name in enumerate(actions):
                action = _short_name(raw_name)
                if not action.startswith('Find') and 'WithTag' not in action:
                    continue
                first = starts[a] if a < len(starts) else len(types)
                last = starts[a + 1] if a + 1 < len(starts) else len(types)
                for p in range(first, min(last, len(types))):
                    if types[p] != PARAM_FSM_STRING or not strings:
                        continue
                    at = positions[p] if p < len(positions) else -1
                    if at < 0 or at >= len(strings):
                        continue
                    val = strings[at]
                    if not isinstance(val, dict):
                        continue
                    if as_bool(val.get('useVariable')):
                        vname = str(val.get('name') or '')
                        tag = '' if vname in own else '(global)'
                        find_vars.append(f'{g.hierarchy_path(tr_id, 3)}:{action}:{vname}{tag}')
                        if vname in own:
                            names.update(held)
                        else:
                            names.add('*')
                    else:
                        text = val.get('value')
                        if isinstance(text, str) and text:
                            names.add(text)
    return names, find_vars


def player_uses(g: sp.SceneGraph, mesh_cache=None) -> list[str]:
    """Offline equivalent of Merge.PlayerUses(scene)."""
    analysis = analyze(g, bake=False, player_rules=True, collect_references=False, mesh_cache=mesh_cache)
    lines = set()
    for gname, mark, action in analysis.global_uses:
        lines.add(f'use\t{gname}\t{int(mark)}\t{action}')
    names, find_vars = find_names(g)
    for nm in names:
        lines.add(f'find\t{nm}')
    for where in find_vars:
        lines.add(f'findvar\t{where}')
    return sorted(lines)


def random_anchors(g: sp.SceneGraph, analysis: Analysis):
    """Offline equivalent of Merge.RandomAnchors(roots, analysis) for CrowMara."""
    for d in g.sc.docs:
        if d.class_id != 114:
            continue
        name = g.script_name(d)
        if name not in ('RandomRotation', 'RandomScale', 'RandomRotationState', 'RandomPosition', 'RandomFlip'):
            continue
        f = d.fields
        if not as_bool(f.get('onAwake'), True) and not as_bool(f.get('onEnable'), True):
            continue
        go_id = as_int(f['m_GameObject']['fileID'])
        tr_id = g.tr_of_go.get(go_id, 0)
        targets = [ref_to_tr(g, f.get('target')), *(ref_to_tr(g, item) for item in (f.get('targets') or []))]
        targets = [t for t in targets if t] or [tr_id]
        for t in targets:
            analysis.add(t, Mark.ANCHOR, name)
