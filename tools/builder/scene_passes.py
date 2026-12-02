"""Offline scene passes for Crow Country's vitakit.builder build.

Replaces the Unity editor's DowngradeBuild.AddressablesScenes / SaveMaraScene and IProcessSceneWithReport
passes (tools/downgrade/unity/*.cs) in Unity callbackOrder:
  -20  VariantBake      (CROW_VARIANT_BAKE)
  -15  StackedLayers    (CROW_STACK_FOLD)
  -10  ProBuilderMeshes (CROW_PROBUILDER)
    0  MergeScenes      (CROW_MERGE, CROW_SPLIT)
    5  PlayerMerge      (CROW_PLAYER_MERGE)
   10  MeshCombineBake  (CROW_MCS_BAKE: CullHidden + CombineAll)
   11  GarbageCollectMeshes (clears shared asset mesh refs on GarbageCollectMesh)
   20  StripScenes      (CROW_STRIP)
   30  MeshCombineStrip (CROW_MCS_STRIP)
   45  BackingFaces     (CROW_BACKING)
"""

import hashlib
import math
import re
import struct
from pathlib import Path

import numpy as np
from common import build_switches, log

from vitakit.builder import convert, scripts, shader_object, textures, unityyaml

SKIPPED_SCENES = {'Logos', 'Title', 'CrowMara'}
MARA_KEY = 'CharacterCameraPrefab'
MARA_SCENE_PATH = 'Assets/CrowMara.unity'
MARA_INSTANCE_ID = '1000000001'

INERT_SCRIPTS = {
    'PrimitivePlusMaterial',
    'MaterialCombiner',
    'OptimiseSetup',
    'RuntimeStatic',
    'RandomDeactivate',
    'FindOddNegativeScaling',
    'ManualRandomiser',
}
BAKED_RANDOM_SCRIPTS = {
    'RandomRotation',
    'RandomScale',
    'RandomPosition',
    'RandomMaterial',
    'RandomFlip',
    'RandomRotationState',
}
MCS_LISTS = ('foundObjects', 'foundLodObjects', 'foundLodGroups', 'foundColliders')


# --------------------------------------------------------------------------- CrowMara scene


MARA_SCENE_TEMPLATE = """%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!29 &1
OcclusionCullingSettings:
  m_ObjectHideFlags: 0
  serializedVersion: 2
  m_OcclusionBakeSettings:
    smallestOccluder: 5
    smallestHole: 0.25
    backfaceThreshold: 100
  m_SceneGUID: 00000000000000000000000000000000
  m_OcclusionCullingData: {fileID: 0}
--- !u!104 &2
RenderSettings:
  m_ObjectHideFlags: 0
  serializedVersion: 9
  m_Fog: 0
  m_FogColor: {r: 0.5, g: 0.5, b: 0.5, a: 1}
  m_FogMode: 3
  m_FogDensity: 0.01
  m_LinearFogStart: 0
  m_LinearFogEnd: 300
  m_AmbientSkyColor: {r: 0.212, g: 0.227, b: 0.259, a: 1}
  m_AmbientEquatorColor: {r: 0.114, g: 0.125, b: 0.133, a: 1}
  m_AmbientGroundColor: {r: 0.047, g: 0.043, b: 0.035, a: 1}
  m_AmbientIntensity: 1
  m_AmbientMode: 0
  m_SubtractiveShadowColor: {r: 0.42, g: 0.478, b: 0.627, a: 1}
  m_SkyboxMaterial: {fileID: 10304, guid: 0000000000000000f000000000000000, type: 0}
  m_HaloStrength: 0.5
  m_FlareStrength: 1
  m_FlareFadeSpeed: 3
  m_HaloTexture: {fileID: 0}
  m_SpotCookie: {fileID: 10001, guid: 0000000000000000e000000000000000, type: 0}
  m_DefaultReflectionMode: 0
  m_DefaultReflectionResolution: 128
  m_ReflectionBounces: 1
  m_ReflectionIntensity: 1
  m_CustomReflection: {fileID: 0}
  m_Sun: {fileID: 0}
  m_IndirectSpecularColor: {r: 0, g: 0, b: 0, a: 1}
  m_UseRadianceAmbientProbe: 0
--- !u!157 &3
LightmapSettings:
  m_ObjectHideFlags: 0
  serializedVersion: 11
  m_GIWorkflowMode: 1
  m_GISettings:
    serializedVersion: 2
    m_BounceScale: 1
    m_IndirectOutputScale: 1
    m_AlbedoBoost: 1
    m_TemporalCoherenceThreshold: 1
    m_EnvironmentLightingMode: 0
    m_EnableBakedLightmaps: 1
    m_EnableRealtimeLightmaps: 1
  m_LightmapEditorSettings:
    serializedVersion: 10
    m_Resolution: 2
    m_BakeResolution: 40
    m_AtlasSize: 1024
    m_AO: 0
    m_AOMaxDistance: 1
    m_CompAOExponent: 1
    m_CompAOExponentDirect: 0
    m_Padding: 2
    m_LightmapParameters: {fileID: 0}
    m_LightmapsBakeMode: 1
    m_TextureCompression: 1
    m_FinalGather: 0
    m_FinalGatherFiltering: 1
    m_FinalGatherRayCount: 256
    m_ReflectionCompression: 2
    m_MixedBakeMode: 2
    m_BakeBackend: 1
    m_PVRSampling: 1
    m_PVRDirectSampleCount: 32
    m_PVRSampleCount: 500
    m_PVRBounces: 2
    m_PVRFilterTypeDirect: 0
    m_PVRFilterTypeIndirect: 0
    m_PVRFilterTypeAO: 0
    m_PVRFilteringMode: 1
    m_PVRCulling: 1
    m_PVRFilteringGaussRadiusDirect: 1
    m_PVRFilteringGaussRadiusIndirect: 5
    m_PVRFilteringGaussRadiusAO: 2
    m_PVRFilteringAtrousPositionSigmaDirect: 0.5
    m_PVRFilteringAtrousPositionSigmaIndirect: 2
    m_PVRFilteringAtrousPositionSigmaAO: 1
    m_ShowResolutionOverlay: 1
  m_LightingDataAsset: {fileID: 0}
  m_UseShadowmask: 1
--- !u!196 &4
NavMeshSettings:
  serializedVersion: 2
  m_ObjectHideFlags: 0
  m_BuildSettings:
    serializedVersion: 2
    agentTypeID: 0
    agentRadius: 0.5
    agentHeight: 2
    agentSlope: 45
    agentClimb: 0.4
    ledgeDropHeight: 0
    maxJumpAcrossDistance: 0
    minRegionArea: 2
    manualCellSize: 0
    cellSize: 0.16666667
    manualTileSize: 256
    accuratePlacement: 0
    debug:
      m_Flags: 0
  m_NavMeshData: {fileID: 0}
--- !u!1001 &{instance_id}
Prefab:
  m_ObjectHideFlags: 0
  serializedVersion: 2
  m_Modification:
    m_TransformParent: {fileID: 0}
    m_Modifications:
    - target: {fileID: {root_tr}, guid: {prefab_guid}, type: 2}
      propertyPath: m_LocalPosition.x
      value: 0
      objectReference: {fileID: 0}
    - target: {fileID: {root_tr}, guid: {prefab_guid}, type: 2}
      propertyPath: m_LocalPosition.y
      value: 0
      objectReference: {fileID: 0}
    - target: {fileID: {root_tr}, guid: {prefab_guid}, type: 2}
      propertyPath: m_LocalPosition.z
      value: 0
      objectReference: {fileID: 0}
    - target: {fileID: {root_tr}, guid: {prefab_guid}, type: 2}
      propertyPath: m_LocalRotation.x
      value: 0
      objectReference: {fileID: 0}
    - target: {fileID: {root_tr}, guid: {prefab_guid}, type: 2}
      propertyPath: m_LocalRotation.y
      value: 0
      objectReference: {fileID: 0}
    - target: {fileID: {root_tr}, guid: {prefab_guid}, type: 2}
      propertyPath: m_LocalRotation.z
      value: 0
      objectReference: {fileID: 0}
    - target: {fileID: {root_tr}, guid: {prefab_guid}, type: 2}
      propertyPath: m_LocalRotation.w
      value: 1
      objectReference: {fileID: 0}
    - target: {fileID: {root_tr}, guid: {prefab_guid}, type: 2}
      propertyPath: m_RootOrder
      value: 0
      objectReference: {fileID: 0}
    - target: {fileID: {root_go}, guid: {prefab_guid}, type: 2}
      propertyPath: m_Name
      value: {clone_name}
      objectReference: {fileID: 0}
    - target: {fileID: {root_go}, guid: {prefab_guid}, type: 2}
      propertyPath: m_IsActive
      value: 0
      objectReference: {fileID: 0}
    m_RemovedComponents: []
  m_SourcePrefab: {fileID: 100100000, guid: {prefab_guid}, type: 2}
  m_IsPrefabAsset: 0
"""


def extra_scenes(project: Path):
    """Ensure Assets/CrowMara.unity exists from ProjectSettings/CrowAddressables.txt and return it."""
    addr_list = project / 'ProjectSettings' / 'CrowAddressables.txt'
    if not addr_list.is_file():
        raise FileNotFoundError(f'No {addr_list}: run pipeline.py project')
    added = []
    for raw in addr_list.read_text(encoding='utf-8').splitlines():
        if not raw.strip():
            continue
        fields = raw.split('\t')
        if len(fields) != 2 or fields[0] != MARA_KEY:
            raise ValueError(f'Unsupported Addressables entry in {addr_list}: {raw!r}')
        prefab_rel = fields[1]
        mara_scene = project / MARA_SCENE_PATH
        if not mara_scene.is_file():
            prefab = project / prefab_rel
            meta = Path(f'{prefab}.meta')
            guid = re.search(r'^guid: ([0-9a-f]{32})', meta.read_text(encoding='utf-8'), re.MULTILINE)[1]
            pdocs = unityyaml.load(prefab)
            header = next(d for d in pdocs if d.class_id == 1001)
            root_go = int(header.fields['m_RootGameObject']['fileID'])
            root_tr = next(
                d.file_id
                for d in pdocs
                if d.class_id in (4, 224) and int(d.fields['m_GameObject']['fileID']) == root_go
            )
            content = MARA_SCENE_TEMPLATE.format(
                instance_id=MARA_INSTANCE_ID,
                root_tr=root_tr,
                root_go=root_go,
                prefab_guid=guid,
                clone_name=f'{prefab.stem}(Clone)',
            )
            mara_scene.write_text(content, encoding='utf-8')
        added.append(MARA_SCENE_PATH)
    return added


# --------------------------------------------------------------------------- scene helpers


class SceneGraph:
    """Cached lookups over a scene.Scene for offline passes."""

    def __init__(self, sc, info, script_lib):
        self.sc = sc
        self.info = info
        self.scripts = script_lib
        self.name = Path(info.path).stem
        self._pending_drop = set()
        self.rebuild()

    def rebuild(self):
        self.sc.rebuild_index()
        self.by_id = self.sc.by_id
        self.tr_of_go = {}
        self.go_of_comp = {}
        self.comps_of_go = {}
        self.parent_of_tr = {}
        self.children_of_tr = {}
        for d in self.sc.docs:
            if d.class_id == 1:
                cids = [int(next(iter(c.values()))['fileID']) for c in (d.fields.get('m_Component') or [])]
                self.comps_of_go[d.file_id] = cids
                for cid in cids:
                    self.go_of_comp[cid] = d.file_id
            elif d.class_id in (4, 224):
                go_id = int(d.fields['m_GameObject']['fileID'])
                self.tr_of_go[go_id] = d.file_id
                self.parent_of_tr[d.file_id] = int((d.fields.get('m_Father') or {}).get('fileID', 0))
                self.children_of_tr[d.file_id] = [int(c['fileID']) for c in (d.fields.get('m_Children') or [])]

    def script_name(self, doc):
        if doc.class_id != 114:
            return None
        resolved = self.scripts.resolve(doc.fields.get('m_Script') or {}, doc.fields)
        return resolved[2] if resolved else None

    def component(self, go_id, class_id):
        for cid in self.comps_of_go.get(go_id, ()):
            d = self.by_id.get(cid)
            if d is not None and d.class_id == class_id:
                return d
        return None

    def active_in_hierarchy(self, go_id):
        cur_go = go_id
        for _ in range(256):
            go = self.by_id.get(cur_go)
            if go is None or str(go.fields.get('m_IsActive', '1')) == '0':
                return False
            tr_id = self.tr_of_go.get(cur_go, 0)
            father_tr = self.parent_of_tr.get(tr_id, 0)
            if not father_tr:
                return True
            father = self.by_id.get(father_tr)
            if father is None:
                return True
            cur_go = int(father.fields['m_GameObject']['fileID'])
        return True

    def root_transforms(self):
        return [d.file_id for d in self.sc.docs if d.class_id in (4, 224) and self.parent_of_tr.get(d.file_id, 0) == 0]

    def subtree_transforms(self, root_tr):
        out = []
        stack = [root_tr]
        while stack:
            tid = stack.pop()
            if tid not in self.by_id:
                continue
            out.append(tid)
            stack.extend(reversed(self.children_of_tr.get(tid, ())))
        return out

    def inside(self, tr_id, root_tr):
        cur = tr_id
        for _ in range(256):
            if cur == root_tr:
                return True
            cur = self.parent_of_tr.get(cur, 0)
            if not cur:
                return False
        return False

    def destroy_go(self, go_id, rebuild=True):
        tr_id = self.tr_of_go.get(go_id)
        if tr_id is None or tr_id not in self.by_id:
            return 0
        parent_tr = self.parent_of_tr.get(tr_id, 0)
        if parent_tr and parent_tr in self.by_id:
            ch = self.by_id[parent_tr].fields.get('m_Children') or []
            self.by_id[parent_tr].fields['m_Children'] = [c for c in ch if int(c['fileID']) != tr_id]
            if parent_tr in self.children_of_tr:
                self.children_of_tr[parent_tr] = [c for c in self.children_of_tr[parent_tr] if c != tr_id]
        trs = self.subtree_transforms(tr_id)
        drop = set()
        for tid in trs:
            t = self.by_id.get(tid)
            if t is None:
                continue
            gid = int(t.fields['m_GameObject']['fileID'])
            drop.add(gid)
            drop.add(tid)
            drop.update(self.comps_of_go.get(gid, ()))
            self.tr_of_go.pop(gid, None)
            self.parent_of_tr.pop(tid, None)
            self.children_of_tr.pop(tid, None)
            for cid in self.comps_of_go.pop(gid, ()):
                self.go_of_comp.pop(cid, None)
        for fid in drop:
            self.by_id.pop(fid, None)
        self._pending_drop.update(drop)
        if rebuild:
            self.flush_drops()
        return len(trs)

    def flush_drops(self):
        if not self._pending_drop:
            return
        self.sc.remove_ids(self._pending_drop)
        self._pending_drop.clear()
        self.rebuild()

    def destroy_component(self, comp_id, rebuild=False):
        go_id = self.go_of_comp.pop(comp_id, None)
        if go_id and go_id in self.by_id:
            go = self.by_id[go_id]
            go.fields['m_Component'] = [
                c for c in (go.fields.get('m_Component') or []) if int(next(iter(c.values()))['fileID']) != comp_id
            ]
            if go_id in self.comps_of_go:
                self.comps_of_go[go_id] = [c for c in self.comps_of_go[go_id] if c != comp_id]
        self.by_id.pop(comp_id, None)
        self._pending_drop.add(comp_id)
        if rebuild:
            self.flush_drops()

    def world_matrix(self, tr_id, cache):
        if tr_id in cache:
            return cache[tr_id]
        d = self.by_id[tr_id]
        f = d.fields
        lp = f.get('m_LocalPosition') or {}
        lr = f.get('m_LocalRotation') or {}
        ls = f.get('m_LocalScale') or {}
        local = compose_trs(
            (float(lp.get('x', 0)), float(lp.get('y', 0)), float(lp.get('z', 0))),
            (float(lr.get('x', 0)), float(lr.get('y', 0)), float(lr.get('z', 0)), float(lr.get('w', 1))),
            (float(ls.get('x', 1)), float(ls.get('y', 1)), float(ls.get('z', 1))),
        )
        parent = self.parent_of_tr.get(tr_id, 0)
        mat = self.world_matrix(parent, cache) @ local if parent and parent in self.by_id else local
        cache[tr_id] = mat
        return mat

    def script_ref(self, class_name: str, namespace: str = 'CrowCompat', assembly: str = 'CrowCompat.dll'):
        key = (assembly, namespace, class_name)
        if not hasattr(self, '_script_refs'):
            self._script_refs = {}
        if key not in self._script_refs:
            guid = next(
                (g for g, dll in self.scripts.assemblies.items() if dll.name == assembly),
                None,
            )
            if guid is None:
                raise KeyError(f'Assembly {assembly} not found in project')
            fid = scripts.file_id(namespace, class_name)
            self._script_refs[key] = {'fileID': str(fid), 'guid': guid, 'type': 3}
        return dict(self._script_refs[key])

    def tag_of(self, go_id: int) -> str:
        d = self.by_id.get(go_id)
        return str(d.fields.get('m_TagString', 'Untagged')) if d is not None else 'Untagged'

    def layer_of(self, go_id: int) -> int:
        d = self.by_id.get(go_id)
        return int(d.fields.get('m_Layer', 0)) if d is not None else 0

    def sibling_index(self, tr_id: int) -> int:
        parent = self.parent_of_tr.get(tr_id, 0)
        sibs = self.children_of_tr.get(parent, ()) if parent else self.root_transforms()
        try:
            return sibs.index(tr_id)
        except ValueError:
            return 0

    def hierarchy_path(self, tr_id: int, depth: int = 4) -> str:
        parts = []
        cur = tr_id
        for _ in range(depth):
            if not cur or cur not in self.by_id:
                break
            go_id = int(self.by_id[cur].fields['m_GameObject']['fileID'])
            parts.append(str(self.by_id[go_id].fields.get('m_Name', '')))
            cur = self.parent_of_tr.get(cur, 0)
        return '/'.join(reversed(parts))

    def add_component(self, go_id: int, class_id: int, class_name: str, fields: dict):
        fields = dict(fields)
        fields.setdefault('m_ObjectHideFlags', '0')
        fields['m_GameObject'] = {'fileID': str(go_id)}
        doc = self.sc.add_doc(class_id, class_name, fields)
        self.by_id[doc.file_id] = doc
        go = self.by_id[go_id]
        go.fields.setdefault('m_Component', []).append({'component': {'fileID': str(doc.file_id)}})
        self.comps_of_go.setdefault(go_id, []).append(doc.file_id)
        self.go_of_comp[doc.file_id] = go_id
        return doc

    def add_monobehaviour(self, go_id: int, script_ref: dict, extra_fields: dict, enabled: bool = True):
        fields = {
            'm_ObjectHideFlags': '0',
            'm_PrefabParentObject': {'fileID': '0'},
            'm_PrefabInternal': {'fileID': '0'},
            'm_GameObject': {'fileID': str(go_id)},
            'm_Enabled': '1' if enabled else '0',
            'm_EditorHideFlags': '0',
            'm_Script': dict(script_ref),
            'm_Name': '',
            'm_EditorClassIdentifier': '',
        }
        fields.update(extra_fields)
        return self.add_component(go_id, 114, 'MonoBehaviour', fields)

    def add_game_object(
        self,
        name: str,
        parent_tr: int = 0,
        layer: int = 0,
        tag: str = 'Untagged',
        active: bool = True,
        sibling_index: int | None = None,
        local_pos=(0.0, 0.0, 0.0),
        local_rot=(0.0, 0.0, 0.0, 1.0),
        local_scale=(1.0, 1.0, 1.0),
    ):
        go_fid = self.sc.alloc_id()
        tr_fid = self.sc.alloc_id()
        go_doc = self.sc.add_doc(
            1,
            'GameObject',
            {
                'm_ObjectHideFlags': '0',
                'm_PrefabParentObject': {'fileID': '0'},
                'm_PrefabInternal': {'fileID': '0'},
                'serializedVersion': '5',
                'm_Component': [{'component': {'fileID': str(tr_fid)}}],
                'm_Layer': str(int(layer)),
                'm_Name': name,
                'm_TagString': tag,
                'm_Icon': {'fileID': '0'},
                'm_NavMeshLayer': '0',
                'm_StaticEditorFlags': '0',
                'm_IsActive': '1' if active else '0',
            },
            file_id=go_fid,
        )
        tr_doc = self.sc.add_doc(
            4,
            'Transform',
            {
                'm_ObjectHideFlags': '0',
                'm_PrefabParentObject': {'fileID': '0'},
                'm_PrefabInternal': {'fileID': '0'},
                'm_GameObject': {'fileID': str(go_fid)},
                'm_LocalRotation': {
                    'x': repr(float(local_rot[0])),
                    'y': repr(float(local_rot[1])),
                    'z': repr(float(local_rot[2])),
                    'w': repr(float(local_rot[3])),
                },
                'm_LocalPosition': {
                    'x': repr(float(local_pos[0])),
                    'y': repr(float(local_pos[1])),
                    'z': repr(float(local_pos[2])),
                },
                'm_LocalScale': {
                    'x': repr(float(local_scale[0])),
                    'y': repr(float(local_scale[1])),
                    'z': repr(float(local_scale[2])),
                },
                'm_Children': [],
                'm_Father': {'fileID': str(parent_tr)},
                'm_RootOrder': '0',
                'm_LocalEulerAnglesHint': {'x': '0', 'y': '0', 'z': '0'},
            },
            file_id=tr_fid,
        )
        self.by_id[go_fid] = go_doc
        self.by_id[tr_fid] = tr_doc
        self.tr_of_go[go_fid] = tr_fid
        self.comps_of_go[go_fid] = [tr_fid]
        self.go_of_comp[tr_fid] = go_fid
        self.parent_of_tr[tr_fid] = parent_tr
        self.children_of_tr[tr_fid] = []
        if parent_tr and parent_tr in self.by_id:
            ch = self.by_id[parent_tr].fields.setdefault('m_Children', [])
            c_list = self.children_of_tr.setdefault(parent_tr, [])
            if sibling_index is None or sibling_index >= len(ch):
                ch.append({'fileID': str(tr_fid)})
                c_list.append(tr_fid)
            else:
                idx = max(0, int(sibling_index))
                ch.insert(idx, {'fileID': str(tr_fid)})
                c_list.insert(idx, tr_fid)
        return go_doc, tr_doc

    def set_parent(self, tr_id: int, new_parent_tr: int, world_position_stays: bool = True, sibling_index=None):
        """Reparent `tr_id` under `new_parent_tr` (0 = scene root). Returns True if world pose matches (no skew)."""
        tr = self.by_id[tr_id]
        old_parent = self.parent_of_tr.get(tr_id, 0)
        world_before = self.world_matrix(tr_id, {}) if world_position_stays else None
        if old_parent and old_parent in self.by_id:
            ch = self.by_id[old_parent].fields.get('m_Children') or []
            self.by_id[old_parent].fields['m_Children'] = [c for c in ch if int(c['fileID']) != tr_id]
            if old_parent in self.children_of_tr:
                self.children_of_tr[old_parent] = [c for c in self.children_of_tr[old_parent] if c != tr_id]
        self.parent_of_tr[tr_id] = new_parent_tr
        tr.fields['m_Father'] = {'fileID': str(new_parent_tr)}
        if new_parent_tr and new_parent_tr in self.by_id:
            ch = self.by_id[new_parent_tr].fields.setdefault('m_Children', [])
            c_list = self.children_of_tr.setdefault(new_parent_tr, [])
            if sibling_index is None or sibling_index >= len(ch):
                ch.append({'fileID': str(tr_id)})
                c_list.append(tr_id)
            else:
                idx = max(0, int(sibling_index))
                ch.insert(idx, {'fileID': str(tr_id)})
                c_list.insert(idx, tr_id)
        if not world_position_stays:
            return True
        parent_world = self.world_matrix(new_parent_tr, {}) if new_parent_tr else np.eye(4, dtype=np.float64)
        local_mat = np.linalg.inv(parent_world) @ world_before
        pos, rot, scl = decompose_trs(local_mat)
        tr.fields['m_LocalPosition'] = {'x': repr(float(pos[0])), 'y': repr(float(pos[1])), 'z': repr(float(pos[2]))}
        tr.fields['m_LocalRotation'] = {
            'x': repr(float(rot[0])),
            'y': repr(float(rot[1])),
            'z': repr(float(rot[2])),
            'w': repr(float(rot[3])),
        }
        tr.fields['m_LocalScale'] = {'x': repr(float(scl[0])), 'y': repr(float(scl[1])), 'z': repr(float(scl[2]))}
        world_after = parent_world @ compose_trs(pos, rot, scl)
        return _matrices_same(world_after, world_before)


def compose_trs(pos, rot, scl):
    tx, ty, tz = pos
    qx, qy, qz, qw = rot
    sx, sy, sz = scl
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
    return np.array(
        [
            [(1 - 2 * (yy + zz)) * sx, 2 * (xy - wz) * sy, 2 * (xz + wy) * sz, tx],
            [2 * (xy + wz) * sx, (1 - 2 * (xx + zz)) * sy, 2 * (yz - wx) * sz, ty],
            [2 * (xz - wy) * sx, 2 * (yz + wx) * sy, (1 - 2 * (xx + yy)) * sz, tz],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def _rot_mat_to_quat(r):
    trace = r[0, 0] + r[1, 1] + r[2, 2]
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        qw = 0.25 * s
        qx = (r[2, 1] - r[1, 2]) / s
        qy = (r[0, 2] - r[2, 0]) / s
        qz = (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2.0
        qw = (r[2, 1] - r[1, 2]) / s
        qx = 0.25 * s
        qy = (r[0, 1] + r[1, 0]) / s
        qz = (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2.0
        qw = (r[0, 2] - r[2, 0]) / s
        qx = (r[0, 1] + r[1, 0]) / s
        qy = 0.25 * s
        qz = (r[1, 2] + r[2, 1]) / s
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2.0
        qw = (r[1, 0] - r[0, 1]) / s
        qx = (r[0, 2] + r[2, 0]) / s
        qy = (r[1, 2] + r[2, 1]) / s
        qz = 0.25 * s
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if n > 0.0:
        qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n
    return (qx, qy, qz, qw)


def decompose_trs(mat):
    pos = (float(mat[0, 3]), float(mat[1, 3]), float(mat[2, 3]))
    m = mat[:3, :3]
    c0, c1, c2 = m[:, 0], m[:, 1], m[:, 2]
    sx = float(np.linalg.norm(c0))
    sy = float(np.linalg.norm(c1))
    sz = float(np.linalg.norm(c2))
    if float(np.linalg.det(m)) < 0.0:
        sx = -sx
    r = np.eye(3, dtype=np.float64)
    if abs(sx) > 1e-12:
        r[:, 0] = c0 / sx
    if abs(sy) > 1e-12:
        r[:, 1] = c1 / sy
    if abs(sz) > 1e-12:
        r[:, 2] = c2 / sz
    # Ensure orthonormal basis for quaternion extraction when scale has a zero axis
    if abs(sx) <= 1e-12 or abs(sy) <= 1e-12 or abs(sz) <= 1e-12:
        u, _, vt = np.linalg.svd(r)
        r = u @ vt
        if np.linalg.det(r) < 0.0:
            u[:, -1] *= -1.0
            r = u @ vt
    return pos, _rot_mat_to_quat(r), (sx, sy, sz)


def _matrices_same(a, b) -> bool:
    return bool(np.all(np.abs(a - b) <= 1e-4 * np.maximum(1.0, np.abs(b))))


def _walk_yaml_refs_and_strings(value, refs, names, last_part, db, walked_assets):
    """Offline equivalent of BuildUtil.Walk on a MonoBehaviour's YAML fields (following FsmTemplates)."""
    if isinstance(value, dict):
        if 'fileID' in value and len(value) <= 3 and set(value) <= {'fileID', 'guid', 'type'}:
            fid = int(value['fileID'])
            if fid:
                guid = value.get('guid')
                refs.add((guid if guid and guid != '0' * 32 else None, fid))
                if walked_assets is not None and guid and guid in db.by_guid and (guid, fid) not in walked_assets:
                    a = db.by_guid[guid]
                    if a.is_yaml and a.classes.get(fid) == 114:
                        doc = a.docs.get(fid)
                        if doc is not None and 'fsm' in doc.fields:  # FsmTemplate
                            walked_assets.add((guid, fid))
                            _walk_yaml_refs_and_strings(doc.fields, refs, names, last_part, db, walked_assets)
            return
        for k, v in value.items():
            if k in (
                'm_ObjectHideFlags',
                'm_CorrespondingSourceObject',
                'm_PrefabInternal',
                'm_GameObject',
                'm_Script',
            ):
                continue
            _walk_yaml_refs_and_strings(v, refs, names, last_part, db, walked_assets)
    elif isinstance(value, list):
        for item in value:
            _walk_yaml_refs_and_strings(item, refs, names, last_part, db, walked_assets)
    elif isinstance(value, str) and names is not None and value:
        names.add(value)
        if last_part and '/' in value:
            names.add(value.rsplit('/', 1)[1])


def _unity_random_range(seed: int, count: int) -> int:
    """UnityEngine.Random.InitState(seed) + Random.Range(0, count) (Xorshift128)."""
    s0 = seed & 0xFFFFFFFF
    s1 = (s0 * 1812433253 + 1) & 0xFFFFFFFF
    s2 = (s1 * 1812433253 + 1) & 0xFFFFFFFF
    s3 = (s2 * 1812433253 + 1) & 0xFFFFFFFF
    t = (s0 ^ ((s0 << 11) & 0xFFFFFFFF)) & 0xFFFFFFFF
    s3 = ((s3 ^ (s3 >> 19)) ^ (t ^ (t >> 8))) & 0xFFFFFFFF
    return s3 % count


def pick_seed(g: SceneGraph, comp_doc, type_name: str) -> int:
    """Exact offline equivalent of CrowCompat.Merge.PickSeed(Component)."""
    go_id = int(comp_doc.fields['m_GameObject']['fileID'])
    tr_id = g.tr_of_go[go_id]
    roots = g.root_transforms()
    parts = []
    cur = tr_id
    while cur:
        cur_go = int(g.by_id[cur].fields['m_GameObject']['fileID'])
        cur_name = g.by_id[cur_go].fields.get('m_Name', '')
        parent = g.parent_of_tr.get(cur, 0)
        siblings = g.children_of_tr.get(parent, ()) if parent else roots
        same = 0
        for sib in siblings:
            if sib == cur:
                break
            sib_go = int(g.by_id[sib].fields['m_GameObject']['fileID'])
            if g.by_id[sib_go].fields.get('m_Name', '') == cur_name:
                same += 1
        parts.append(f'{cur_name}#{same}')
        cur = parent
    same_kind = [
        cid for cid in g.comps_of_go.get(go_id, ()) if cid in g.by_id and g.script_name(g.by_id[cid]) == type_name
    ]
    idx = same_kind.index(comp_doc.file_id) if comp_doc.file_id in same_kind else 0
    key = g.info.path + '/' + '/'.join(reversed(parts)) + f'|{type_name}#{idx}'
    h = 2166136261
    for ch in key:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h - 0x100000000 if h >= 0x80000000 else h


# --------------------------------------------------------------------------- Pass -20: VariantBake


def variant_bake(g: SceneGraph):
    """Offline CrowVariantBake (tools/downgrade/unity/VariantBake.cs)."""
    enemies = []
    for d in g.sc.docs:
        if d.class_id != 1:
            continue
        if d.fields.get('m_Name', '').startswith('Enemy ') and g.component(d.file_id, 54) is not None:
            tr_id = g.tr_of_go.get(d.file_id)
            if tr_id:
                enemies.append(tr_id)
    enemies = [e for e in enemies if not any(q != e and g.inside(g.parent_of_tr.get(e, 0), q) for q in enemies)]
    enemies = [
        e
        for e in enemies
        if any(
            g.script_name(g.by_id[cid]) == 'RandomVariant'
            for tid in g.subtree_transforms(e)
            for cid in g.comps_of_go.get(int(g.by_id[tid].fields['m_GameObject']['fileID']), ())
            if cid in g.by_id
        )
    ]
    if not enemies:
        return
    names = set()
    walked_assets = set()
    referrers = {}  # target_tr -> [from_tr]

    def tr_of_local(fid):
        doc = g.by_id.get(fid)
        if doc is None:
            return None
        if doc.class_id == 1:
            return g.tr_of_go.get(fid)
        if doc.class_id in (4, 224):
            return fid
        go_ref = doc.fields.get('m_GameObject')
        return g.tr_of_go.get(int(go_ref['fileID'])) if isinstance(go_ref, dict) else None

    def note(from_tr, target_fid):
        t = tr_of_local(target_fid)
        if t is None or not any(g.inside(t, e) for e in enemies):
            return
        referrers.setdefault(t, []).append(from_tr)

    for d in g.sc.docs:
        if d.class_id == 114:
            sname = g.script_name(d)
            if sname == 'ManualRandomiser':
                continue
            from_tr = tr_of_local(d.file_id)
            local_refs = set()
            _walk_yaml_refs_and_strings(d.fields, local_refs, names, False, g.info.db, walked_assets)
            own = set()
            if sname == 'RandomVariant':
                for item in d.fields.get('variants') or []:
                    if isinstance(item, dict) and int(item.get('fileID', 0)):
                        own.add(int(item['fileID']))
            for guid, fid in local_refs:
                if guid is None and fid not in own:
                    note(from_tr, fid)
        elif d.class_id in (59, 138, 153):  # Joints
            cb = d.fields.get('m_ConnectedBody')
            if isinstance(cb, dict) and int(cb.get('fileID', 0)):
                note(tr_of_local(d.file_id), int(cb['fileID']))
        elif d.class_id == 205:  # LODGroup
            for lod in d.fields.get('m_LODs') or []:
                for r in lod.get('renderers') or []:
                    ref = r.get('renderer') or {}
                    if int(ref.get('fileID', 0)):
                        note(tr_of_local(d.file_id), int(ref['fileID']))
        elif d.class_id == 198:  # ParticleSystem
            mr = (d.fields.get('ShapeModule') or {}).get('m_MeshRenderer') or {}
            if int(mr.get('fileID', 0)):
                note(tr_of_local(d.file_id), int(mr['fileID']))

    seeds = {}
    for e in enemies:
        for tid in g.subtree_transforms(e):
            gid = int(g.by_id[tid].fields['m_GameObject']['fileID'])
            for cid in g.comps_of_go.get(gid, ()):
                if cid in g.by_id and g.script_name(g.by_id[cid]) == 'RandomVariant':
                    seeds[cid] = pick_seed(g, g.by_id[cid], 'RandomVariant')

    scripts_n = dropped = transforms = kept_v = kept_s = 0
    for e in enemies:
        for tid in list(g.subtree_transforms(e)):
            if tid not in g.by_id:
                continue
            gid = int(g.by_id[tid].fields['m_GameObject']['fileID'])
            for cid in list(g.comps_of_go.get(gid, ())):
                comp = g.by_id.get(cid)
                if comp is None or g.script_name(comp) != 'RandomVariant':
                    continue
                options = [
                    int(v['fileID'])
                    for v in (comp.fields.get('variants') or [])
                    if isinstance(v, dict) and int(v.get('fileID', 0)) in g.by_id
                ]
                if not options:
                    continue
                scripts_n += 1
                picked = options[_unity_random_range(seeds[cid], len(options))]
                g.by_id[picked].fields['m_IsActive'] = '1'
                picked_tr = g.tr_of_go.get(picked)
                left = [picked]
                for other in options:
                    if other == picked or other not in g.by_id:
                        continue
                    g.by_id[other].fields['m_IsActive'] = '0'
                    other_tr = g.tr_of_go.get(other)
                    other_name = g.by_id[other].fields.get('m_Name', '')
                    keep = (picked_tr and other_tr and g.inside(picked_tr, other_tr)) or other_name in names
                    if not keep and other_tr:
                        for tid_sub in g.subtree_transforms(other_tr):
                            from_list = referrers.get(tid_sub)
                            if from_list and any(f in g.by_id and not g.inside(f, other_tr) for f in from_list):
                                keep = True
                                break
                    if keep:
                        kept_v += 1
                        left.append(other)
                    else:
                        transforms += g.destroy_go(other, rebuild=False)
                        dropped += 1
                script_tr = g.tr_of_go.get(gid)
                script_used = any(f in g.by_id and f != script_tr for f in referrers.get(script_tr, ()))
                if len(left) == 1 and not script_used:
                    g.destroy_component(cid)
                else:
                    kept_s += 1
                    comp.fields['variants'] = [{'fileID': str(picked)}]
                    comp.fields['onAwake'] = '0'
                    comp.fields['onEnable'] = '0'
    g.flush_drops()
    log(
        f'BUILDER_VARIANT_BAKE {g.name} enemies={len(enemies)} scripts={scripts_n} '
        f'dropped={dropped} transforms={transforms} keptV={kept_v} keptS={kept_s}'
    )


# --------------------------------------------------------------------------- Pass -15: StackedLayers


def _mat_float(mat_fields, prop_name):
    for entry in (mat_fields.get('m_SavedProperties') or {}).get('m_Floats') or []:
        if isinstance(entry, dict) and prop_name in entry:
            return float(entry[prop_name])
    return None


def _mat_color(mat_fields, prop_name):
    for entry in (mat_fields.get('m_SavedProperties') or {}).get('m_Colors') or []:
        if isinstance(entry, dict) and prop_name in entry:
            return entry[prop_name]
    return None


def stacked_layers(g: SceneGraph):
    """Offline CrowStackedLayers (tools/downgrade/unity/StackedLayers.cs)."""
    if g.name in SKIPPED_SCENES:
        return
    db = g.info.db
    candidates = []
    for d in g.sc.docs:
        if d.class_id != 23 or str(d.fields.get('m_Enabled', '1')) == '0':
            continue
        mats = d.fields.get('m_Materials') or []
        if len(mats) != 1:
            continue
        mref = mats[0]
        mguid, mfid = mref.get('guid'), int(mref.get('fileID', 0))
        if not mguid or mguid not in db.by_guid:
            continue
        mat_doc = db.by_guid[mguid].docs.get(mfid)
        if mat_doc is None:
            continue
        if _mat_float(mat_doc.fields, '_SrcBlend') != 5.0 or _mat_float(mat_doc.fields, '_DstBlend') != 10.0:
            continue
        if _mat_color(mat_doc.fields, '_Color') is None:
            continue
        go_id = int(d.fields['m_GameObject']['fileID'])
        mf = g.component(go_id, 33)
        if mf is None or not int((mf.fields.get('m_Mesh') or {}).get('fileID', 0)):
            continue
        mesh_ref = mf.fields['m_Mesh']
        tr_id = g.tr_of_go.get(go_id)
        parent = g.parent_of_tr.get(tr_id, 0)
        key = ((mesh_ref.get('guid'), int(mesh_ref['fileID'])), (mguid, mfid), parent)
        candidates.append((key, d, mf, go_id, tr_id, mat_doc))
    groups = {}
    for item in candidates:
        groups.setdefault(item[0], []).append(item)
    groups = {k: v for k, v in groups.items() if len(v) > 1}
    if not groups:
        return
    refs, names, walked = set(), set(), set()
    for d in g.sc.docs:
        if d.class_id == 114:
            _walk_yaml_refs_and_strings(d.fields, refs, names, True, db, walked)
    local_refs = {fid for guid, fid in refs if guid is None}
    asset_refs = {(guid, fid) for guid, fid in refs if guid is not None}

    def animated(go_id):
        cur = go_id
        for _ in range(256):
            if g.component(cur, 95) is not None or g.component(cur, 111) is not None:
                return True
            parent = g.parent_of_tr.get(g.tr_of_go.get(cur, 0), 0)
            if not parent or parent not in g.by_id:
                return False
            cur = int(g.by_id[parent].fields['m_GameObject']['fileID'])
        return False

    folded = off = 0
    for (_mesh_key, mat_key, _parent), items in groups.items():
        if mat_key in asset_refs:
            continue
        kept = [
            it
            for it in items
            if g.active_in_hierarchy(it[3])
            and not animated(it[3])
            and not ({it[1].file_id, it[2].file_id, it[3], it[4]} & local_refs)
            and g.by_id[it[3]].fields.get('m_Name', '') not in names
        ]
        while len(kept) > 1:
            first = kept[0]
            f_tr = g.by_id[first[4]].fields
            fp = np.array([float(f_tr['m_LocalPosition'][c]) for c in 'xyz'])
            fq = np.array([float(f_tr['m_LocalRotation'][c]) for c in 'xyzw'])
            fs = np.array([float(f_tr['m_LocalScale'][c]) for c in 'xyz'])
            size = max(abs(fs[0]), abs(fs[1]), abs(fs[2]))
            stack = []
            rest = []
            for it in kept:
                tr = g.by_id[it[4]].fields
                p = np.array([float(tr['m_LocalPosition'][c]) for c in 'xyz'])
                q = np.array([float(tr['m_LocalRotation'][c]) for c in 'xyzw'])
                dot = min(1.0, abs(float(np.dot(q, fq))))
                angle = 2.0 * math.degrees(math.acos(dot))
                if float(np.linalg.norm(p - fp)) <= 0.01 * size and angle < 0.1:
                    stack.append(it)
                else:
                    rest.append(it)
            kept = rest
            largest = max(
                stack,
                key=lambda it: sum(float(g.by_id[it[4]].fields['m_LocalScale'][c]) ** 2 for c in 'xyz'),
            )
            ls = [float(g.by_id[largest[4]].fields['m_LocalScale'][c]) for c in 'xyz']

            def within(it, ls=ls):
                s = [float(g.by_id[it[4]].fields['m_LocalScale'][c]) for c in 'xyz']
                return all((a >= 0) == (b >= 0) and abs(a - b) <= 0.025 * abs(b) for a, b in zip(s, ls, strict=True))

            stack = [it for it in stack if within(it)]
            if len(stack) < 2:
                continue
            mat_doc = largest[5]

            class _PassCtx:
                def pptr(self, ref, _node):
                    return dict(ref)

            mat_release, _ = convert.convert(21, mat_doc.fields, _PassCtx())
            mat_release['m_Name'] = f'{mat_release["m_Name"]} x{len(stack)}'
            new_colors = []
            for cname, cval in mat_release['m_SavedProperties']['m_Colors']:
                color = dict(cval)
                if cname == '_Color':
                    color['a'] = float(np.float32(1.0 - (1.0 - float(color['a'])) ** len(stack)))
                new_colors.append((cname, color))
            mat_release['m_SavedProperties']['m_Colors'] = new_colors
            mat_fid = g.sc.add_synthetic(21, mat_release)
            largest[1].fields['m_Materials'] = [{'fileID': str(mat_fid)}]
            for other in stack:
                if other is not largest:
                    other[1].fields['m_Enabled'] = '0'
                    off += 1
            folded += 1
    if folded:
        log(f'BUILDER_STACK {g.name} folded={folded} off={off}')


# --------------------------------------------------------------------------- Pass -10: ProBuilderMeshes


def _make_mesh_release(name, positions, normals, uvs, submeshes, colors=None, readable=False):
    """Build a Unity 2018.2 release Mesh (class 43) dict from numpy arrays."""
    vcount = len(positions)
    index_format = 1 if vcount > 65535 else 0
    idx_dtype = '<u4' if index_format else '<u2'
    idx_bytes = bytearray()
    sub_dicts = []
    for tris in submeshes:
        arr = np.asarray(tris, dtype=idx_dtype)
        first_byte = len(idx_bytes)
        idx_bytes.extend(arr.tobytes())
        if len(tris):
            pts = positions[np.asarray(tris, dtype=np.int64)]
            lo, hi = pts.min(axis=0), pts.max(axis=0)
            center = ((lo + hi) * 0.5).astype(np.float32)
            extent = ((hi - lo) * 0.5).astype(np.float32)
            first_v = int(arr.min())
            vert_span = int(arr.max()) - first_v + 1
        else:
            center = extent = np.zeros(3, dtype=np.float32)
            first_v = vert_span = 0
        sub_dicts.append(
            {
                'firstByte': first_byte,
                'indexCount': len(tris),
                'topology': 0,
                'baseVertex': 0,
                'firstVertex': first_v,
                'vertexCount': vert_span,
                'localAABB': {
                    'm_Center': {'x': float(center[0]), 'y': float(center[1]), 'z': float(center[2])},
                    'm_Extent': {'x': float(extent[0]), 'y': float(extent[1]), 'z': float(extent[2])},
                },
            }
        )
    if vcount:
        lo, hi = positions.min(axis=0), positions.max(axis=0)
        center = ((lo + hi) * 0.5).astype(np.float32)
        extent = ((hi - lo) * 0.5).astype(np.float32)
    else:
        center = extent = np.zeros(3, dtype=np.float32)
    # Interleaved stream 0: pos(12) + normal(12) + [color(4)] + [uv0(8)]
    channels = [{'stream': 0, 'offset': 0, 'format': 0, 'dimension': 0} for _ in range(14)]
    offset = 0
    channels[0] = {'stream': 0, 'offset': offset, 'format': 0, 'dimension': 3}
    offset += 12
    channels[1] = {'stream': 0, 'offset': offset, 'format': 0, 'dimension': 3}
    offset += 12
    has_colors = colors is not None and len(colors) == vcount
    if has_colors:
        channels[3] = {'stream': 0, 'offset': offset, 'format': 2, 'dimension': 4}
        offset += 4
    has_uvs = uvs is not None and len(uvs) == vcount
    if has_uvs:
        channels[4] = {'stream': 0, 'offset': offset, 'format': 0, 'dimension': 2}
        offset += 8
    buf = np.zeros((vcount, offset), dtype=np.uint8)
    if vcount:
        buf[:, 0:12] = np.ascontiguousarray(positions, dtype='<f4').view(np.uint8).reshape(vcount, 12)
        buf[:, 12:24] = np.ascontiguousarray(normals, dtype='<f4').view(np.uint8).reshape(vcount, 12)
        o = 24
        if has_colors:
            buf[:, o : o + 4] = np.ascontiguousarray(colors, dtype=np.uint8).reshape(vcount, 4)
            o += 4
        if has_uvs:
            buf[:, o : o + 8] = np.ascontiguousarray(uvs, dtype='<f4').view(np.uint8).reshape(vcount, 8)
    zero_packed = {'m_NumItems': 0, 'm_Range': 0.0, 'm_Start': 0.0, 'm_Data': [], 'm_BitSize': 0}
    zero_int = {'m_NumItems': 0, 'm_Data': [], 'm_BitSize': 0}
    return {
        'm_Name': name,
        'm_SubMeshes': sub_dicts,
        'm_Shapes': {'vertices': [], 'shapes': [], 'channels': [], 'fullWeights': []},
        'm_BindPose': [],
        'm_BoneNameHashes': [],
        'm_RootBoneNameHash': 0,
        'm_MeshCompression': 0,
        'm_IsReadable': bool(readable),
        'm_KeepVertices': False,
        'm_KeepIndices': False,
        'm_IndexFormat': index_format,
        'm_IndexBuffer': list(idx_bytes),
        'm_VertexData': {'m_VertexCount': vcount, 'm_Channels': channels, 'm_DataSize': buf.tobytes()},
        'm_CompressedMesh': {
            'm_Vertices': dict(zero_packed),
            'm_UV': dict(zero_packed),
            'm_Normals': dict(zero_packed),
            'm_Tangents': dict(zero_packed),
            'm_Weights': dict(zero_int),
            'm_NormalSigns': dict(zero_int),
            'm_TangentSigns': dict(zero_int),
            'm_FloatColors': dict(zero_packed),
            'm_BoneIndices': dict(zero_int),
            'm_Triangles': dict(zero_int),
            'm_UVInfo': 0,
        },
        'm_LocalAABB': {
            'm_Center': {'x': float(center[0]), 'y': float(center[1]), 'z': float(center[2])},
            'm_Extent': {'x': float(extent[0]), 'y': float(extent[1]), 'z': float(extent[2])},
        },
        'm_MeshUsageFlags': 0,
        'm_BakedConvexCollisionMesh': b'',
        'm_BakedTriangleCollisionMesh': b'',
        'm_MeshMetrics[0]': 1.0,
        'm_MeshMetrics[1]': 1.0,
    }


def _hex_u32_list(val):
    if isinstance(val, str):
        raw = bytes.fromhex(val.strip())
        return list(struct.unpack(f'<{len(raw) // 4}I', raw))
    return [int(x) for x in (val or ())]


def probuilder_meshes(g: SceneGraph, mode: str):
    """Offline CrowProBuilderMeshes (tools/downgrade/unity/ProBuilderMeshes.cs)."""
    if mode == 'off':
        return
    pbs = [d for d in g.sc.docs if d.class_id == 114 and g.script_name(d) == 'ProBuilderMesh']
    if not pbs:
        return
    shared = {}  # sha256 -> mesh_fid
    collided = set()
    built = reused = vertices_total = 0
    for pb in pbs:
        go_id = int(pb.fields['m_GameObject']['fileID'])
        mf = g.component(go_id, 33)
        if mf is not None and int((mf.fields.get('m_Mesh') or {}).get('fileID', 0)):
            continue
        pos_list = pb.fields.get('m_Positions') or []
        faces = pb.fields.get('m_Faces') or []
        if not pos_list or not faces:
            continue
        positions = np.array(
            [
                [convert.number(p['x'], 'float'), convert.number(p['y'], 'float'), convert.number(p['z'], 'float')]
                for p in pos_list
            ],
            dtype=np.float32,
        )
        vcount = len(positions)
        normals = np.zeros((vcount, 3), dtype=np.float32)
        submesh_map = {}
        for face in faces:
            idxs = _hex_u32_list(face.get('m_Indexes', ''))
            sub = int(face.get('m_SubmeshIndex', 0))
            submesh_map.setdefault(sub, []).extend(idxs)
            for i in range(0, len(idxs) - 2, 3):
                a, b, c = idxs[i], idxs[i + 1], idxs[i + 2]
                if max(a, b, c) >= vcount:
                    continue
                n = np.cross(positions[b] - positions[a], positions[c] - positions[a])
                normals[a] += n
                normals[b] += n
                normals[c] += n
        # Smooth shared vertices in matching smoothing groups
        for grp in pb.fields.get('m_SharedVertices') or []:
            verts = [v for v in _hex_u32_list(grp.get('m_Vertices', '')) if v < vcount]
            if len(verts) > 1:
                avg = normals[verts].sum(axis=0)
                normals[verts] = avg
        lens = np.linalg.norm(normals, axis=1, keepdims=True)
        normals = np.where(
            lens > 1e-8, normals / np.where(lens > 1e-8, lens, 1.0), np.array([0.0, 1.0, 0.0], np.float32)
        )

        uv0_list = pb.fields.get('m_Textures0') or []
        if len(uv0_list) == vcount:
            uvs = np.array(
                [[convert.number(u['x'], 'float'), convert.number(u['y'], 'float')] for u in uv0_list],
                dtype=np.float32,
            )
            uvs = np.where(np.isfinite(uvs), uvs, 0.0)
        else:
            uvs = np.zeros((vcount, 2), dtype=np.float32)

        col_list = pb.fields.get('m_Colors') or []
        colors = None
        if len(col_list) == vcount:
            colors = np.clip(
                np.round(
                    np.array(
                        [[convert.number(c[k], 'float') for k in 'rgba'] for c in col_list],
                        dtype=np.float32,
                    )
                    * 255.0
                ),
                0,
                255,
            ).astype(np.uint8)

        max_sub = max(submesh_map) if submesh_map else 0
        submeshes = [submesh_map.get(i, []) for i in range(max_sub + 1)]
        key = hashlib.sha256(
            positions.tobytes()
            + normals.tobytes()
            + uvs.tobytes()
            + (colors.tobytes() if colors is not None else b'')
            + b'|'.join(np.asarray(s, dtype='<u4').tobytes() for s in submeshes)
        ).digest()
        mc = g.component(go_id, 64)
        if key in shared:
            mesh_fid = shared[key]
            reused += 1
        else:
            go_name = g.by_id[go_id].fields.get('m_Name', '')
            mesh_data = _make_mesh_release(go_name, positions, normals, uvs, submeshes, colors, readable=True)
            mesh_fid = g.sc.add_synthetic(43, mesh_data)
            shared[key] = mesh_fid
            built += 1
            vertices_total += vcount
        if mf is not None:
            mf.fields['m_Mesh'] = {'fileID': str(mesh_fid)}
        if mc is not None:
            mc.fields['m_Mesh'] = {'fileID': str(mesh_fid)}
            collided.add(mesh_fid)

    unreadable = dropped = 0
    if mode == 'on':
        for fid in shared.values():
            if fid not in collided:
                g.sc.synthetic[fid].data['m_IsReadable'] = False
                unreadable += 1
        for pb in pbs:
            g.destroy_component(pb.file_id)
            dropped += 1
        for sh in [d for d in g.sc.docs if d.class_id == 114 and g.script_name(d) == 'ProBuilderShape']:
            g.destroy_component(sh.file_id)
            dropped += 1
        g.flush_drops()
    log(
        f'BUILDER_PROBUILDER {g.name} mode={mode} components={len(pbs)} meshes={built} '
        f'shared={reused} vertices={vertices_total} unreadable={unreadable} collider={len(collided)} dropped={dropped}'
    )


# --------------------------------------------------------------------------- Pass 11: GarbageCollectMeshes


def garbage_collect_meshes(g: SceneGraph):
    """Offline CrowGarbageCollectMeshes: clear shared asset mesh references so scene unload won't destroy them."""
    cleared = kept = 0
    for d in g.sc.docs:
        if d.class_id == 114 and g.script_name(d) == 'GarbageCollectMesh':
            m = d.fields.get('mesh')
            if not isinstance(m, dict) or not int(m.get('fileID', 0)):
                continue
            if m.get('guid') and m['guid'] != '0' * 32:
                d.fields['mesh'] = {'fileID': '0'}
                cleared += 1
            else:
                kept += 1
    if cleared or kept:
        log(f'BUILDER_MCS {g.name} garbage meshes cleared={cleared} kept={kept}')


# --------------------------------------------------------------------------- Pass 20: StripScenes


def strip_scenes(g: SceneGraph):
    """Offline CrowStripScenes (tools/downgrade/unity/StripScenes.cs)."""
    if g.name in SKIPPED_SCENES:
        return
    candidates = {}
    others = []
    for d in g.sc.docs:
        if d.class_id != 114:
            continue
        name = g.script_name(d)
        if name in INERT_SCRIPTS or (
            name in BAKED_RANDOM_SCRIPTS
            and str(d.fields.get('onAwake', '1')) == '0'
            and str(d.fields.get('onEnable', '1')) == '0'
        ):
            candidates[d.file_id] = d
        else:
            others.append(d)
    if not candidates:
        return
    referenced = set()
    for d in others:
        refs = set()
        _walk_yaml_refs_and_strings(d.fields, refs, None, False, g.info.db, None)
        referenced |= {fid for guid, fid in refs if guid is None}
    kept = set()
    grew = True
    while grew:
        grew = False
        for fid, d in candidates.items():
            if fid not in kept and fid in referenced:
                kept.add(fid)
                refs = set()
                _walk_yaml_refs_and_strings(d.fields, refs, None, False, g.info.db, None)
                referenced |= {r for guid, r in refs if guid is None}
                grew = True
    removed = 0
    for fid in candidates:
        if fid not in kept:
            g.destroy_component(fid)
            removed += 1
    if removed:
        g.flush_drops()
    log(f'BUILDER_STRIP {g.name} removed={removed} kept={len(kept)} of={len(candidates)}')


# --------------------------------------------------------------------------- Pass 30: MeshCombineStrip


def mesh_combine_strip(g: SceneGraph):
    """Offline CrowMeshCombineStrip (tools/downgrade/unity/MeshCombineBake.cs)."""
    combiners = [d for d in g.sc.docs if d.class_id == 114 and g.script_name(d) == 'MeshCombiner']
    if not combiners:
        return
    done = []
    pending_gos = set()
    for c in combiners:
        if str(c.fields.get('combineInRuntime', '0')) != '0':
            opts = c.fields.get('searchOptions') or {}
            parents = []
            p = opts.get('parent')
            if isinstance(p, dict) and int(p.get('fileID', 0)):
                parents.append(int(p['fileID']))
            parents.extend(
                int(item['fileID'])
                for item in opts.get('parentGOs') or []
                if isinstance(item, dict) and int(item.get('fileID', 0))
            )
            for pgo in parents:
                ptr = g.tr_of_go.get(pgo)
                if ptr:
                    for tid in g.subtree_transforms(ptr):
                        pending_gos.add(int(g.by_id[tid].fields['m_GameObject']['fileID']))
        elif str(c.fields.get('combined', '0')) != '0':
            done.append(c)
    if not done:
        return
    refs, names, walked = set(), set(), set()
    for d in g.sc.docs:
        if d.class_id == 114:
            if g.script_name(d) in ('MeshCombiner', 'MeshCombinerData'):
                continue
            _walk_yaml_refs_and_strings(d.fields, refs, names, True, g.info.db, walked)
        elif d.class_id == 205:
            for lod in d.fields.get('m_LODs') or []:
                for r in lod.get('renderers') or []:
                    ref = r.get('renderer') or {}
                    if int(ref.get('fileID', 0)):
                        refs.add((None, int(ref['fileID'])))
        elif d.class_id == 198:
            mr = (d.fields.get('ShapeModule') or {}).get('m_MeshRenderer') or {}
            if int(mr.get('fileID', 0)):
                refs.add((None, int(mr['fileID'])))
    local_refs = {fid for guid, fid in refs if guid is None}
    seen = set()
    stripped = entries = 0
    for c in done:
        dref = c.fields.get('data')
        data_doc = g.by_id.get(int(dref['fileID'])) if isinstance(dref, dict) and int(dref.get('fileID', 0)) else None
        if data_doc is None:
            cgo = int(c.fields['m_GameObject']['fileID'])
            data_doc = next(
                (
                    g.by_id[cid]
                    for cid in g.comps_of_go.get(cgo, ())
                    if cid in g.by_id and g.script_name(g.by_id[cid]) == 'MeshCombinerData'
                ),
                None,
            )
        found = (data_doc.fields.get('foundObjects') or []) if data_doc is not None else []
        for cached in found:
            if not isinstance(cached, dict):
                continue
            mr_id = int((cached.get('mr') or {}).get('fileID', 0))
            mf_id = int((cached.get('mf') or {}).get('fileID', 0))
            mr = g.by_id.get(mr_id)
            mf = g.by_id.get(mf_id)
            if mr is None or mf is None:
                continue
            go_id = int(mr.fields['m_GameObject']['fileID'])
            if go_id != int(mf.fields['m_GameObject']['fileID']) or go_id in seen:
                continue
            seen.add(go_id)
            if str(mr.fields.get('m_Enabled', '1')) != '0':
                continue
            if len(g.comps_of_go.get(go_id, ())) != 3 or go_id in pending_gos:
                continue
            tr_id = g.tr_of_go.get(go_id, 0)
            go_name = g.by_id[go_id].fields.get('m_Name', '')
            if ({go_id, tr_id, mr_id, mf_id} & local_refs) or go_name in names:
                continue
            g.destroy_component(mr_id)
            g.destroy_component(mf_id)
            stripped += 1
        for holder in (data_doc, c):
            if holder is None:
                continue
            for lname in MCS_LISTS:
                lst = holder.fields.get(lname)
                if isinstance(lst, list):
                    entries += len(lst)
                    holder.fields[lname] = []
    if stripped:
        g.flush_drops()
    log(f'BUILDER_MCS {g.name} strip combiners={len(done)} stripped={stripped} entries={entries}')


# --------------------------------------------------------------------------- Mesh & Material helpers (Passes 10, 45)

_CHANNEL_FMT_SIZE = {0: 4, 1: 2, 2: 1, 3: 1, 4: 2, 5: 2, 6: 1, 7: 1, 8: 2, 9: 2, 10: 4, 11: 4}
_QUEUE_BASE = {'Background': 1000, 'Geometry': 2000, 'AlphaTest': 2450, 'Transparent': 3000, 'Overlay': 4000}


class _IdentityPptrCtx:
    def pptr(self, ref, _node):
        return dict(ref)


def mesh_key(ref):
    if not isinstance(ref, dict):
        return None
    fid = int(ref.get('fileID', 0))
    if not fid:
        return None
    guid = ref.get('guid')
    return (guid if guid and guid != '0' * 32 else None, fid)


def load_mesh_release(g: SceneGraph, key, cache):
    """Return a release-format Mesh dict (class 43) for a scene-local or project asset mesh."""
    if key in cache:
        return cache[key]
    guid, fid = key
    if guid is None:
        syn = g.sc.synthetic.get(fid)
        rel = syn.data if syn is not None and syn.class_id == 43 else None
    else:
        asset = g.info.db.by_guid.get(guid)
        if asset is None or not asset.is_yaml or asset.classes.get(fid) != 43:
            rel = None
        else:
            doc = asset.docs.get(fid)
            if doc is None:
                rel = None
            else:
                rel, _ = convert.convert(43, doc.fields, _IdentityPptrCtx())
                keep = bool(int(rel.get('m_MeshUsageFlags', 0)) & 0x20)
                rel['m_KeepVertices'] = keep
                rel['m_KeepIndices'] = keep
    cache[key] = rel
    return rel


def _mesh_streams(vd):
    """Split m_VertexData into per-stream (vcount, stride) uint8 arrays and position channel info."""
    vcount = int(vd['m_VertexCount'])
    channels = vd['m_Channels']
    raw = bytes(vd['m_DataSize'])
    strides = {}
    pos_ch = None
    for idx, ch in enumerate(channels):
        dim = int(ch['dimension']) & 0xF
        if dim == 0:
            continue
        stream = int(ch['stream'])
        off = int(ch['offset'])
        fmt = int(ch['format'])
        size = dim * _CHANNEL_FMT_SIZE.get(fmt, 4)
        strides[stream] = max(strides.get(stream, 0), off + size)
        if idx == 0:
            pos_ch = (stream, off, fmt, dim)
    if not strides or pos_ch is None:
        return [], None
    streams = []
    pos = 0
    for s in sorted(strides):
        stride = strides[s]
        if len(strides) == 1 and vcount and len(raw) == vcount * stride:
            chunk = raw
        else:
            if pos % 16:
                pos += 16 - (pos % 16)
            chunk = raw[pos : pos + vcount * stride]
            pos += vcount * stride
        arr = (
            np.frombuffer(chunk, dtype=np.uint8).reshape(vcount, stride).copy()
            if vcount
            else np.zeros((0, stride), dtype=np.uint8)
        )
        streams.append((s, stride, arr))
    return streams, pos_ch


def _pack_streams(streams):
    out = bytearray()
    for i, (_s, _stride, arr) in enumerate(streams):
        if i and len(out) % 16:
            out.extend(b'\x00' * (16 - (len(out) % 16)))
        out.extend(np.ascontiguousarray(arr, dtype=np.uint8).tobytes())
    return bytes(out)


def _mesh_positions(streams, pos_ch):
    stream_id, off, fmt, dim = pos_ch
    arr = next(a for s, _st, a in streams if s == stream_id)
    if len(arr) == 0:
        return np.zeros((0, 3), dtype=np.float32)
    if fmt == 0 and dim >= 3:
        return np.frombuffer(np.ascontiguousarray(arr[:, off : off + 12]).tobytes(), dtype='<f4').reshape(-1, 3).copy()
    if fmt == 1 and dim >= 3:
        return (
            np.frombuffer(np.ascontiguousarray(arr[:, off : off + 6]).tobytes(), dtype='<f2')
            .reshape(-1, 3)
            .astype(np.float32)
        )
    return None


def _mesh_submesh_triangles(rel):
    """Return list of (N,) int32 triangle index arrays, one per submesh (empty for non-triangle topology)."""
    idx_raw = bytes(rel['m_IndexBuffer'])
    fmt = int(rel.get('m_IndexFormat', 0))
    elem = 4 if fmt else 2
    dtype = '<u4' if fmt else '<u2'
    out = []
    for sub in rel['m_SubMeshes']:
        if int(sub.get('topology', 0)) != 0:
            out.append(np.zeros(0, dtype=np.int32))
            continue
        fb = int(sub['firstByte'])
        cnt = int(sub['indexCount'])
        base_v = int(sub.get('baseVertex', 0))
        arr = np.frombuffer(idx_raw[fb : fb + cnt * elem], dtype=dtype).astype(np.int32)
        if base_v:
            arr = arr + base_v
        out.append(arr)
    return out


def _rebuild_mesh_release(base_rel, streams, pos_ch, positions, submesh_tris):
    """Clone base_rel with updated stream arrays, positions and submesh triangle index arrays."""
    vcount = len(positions)
    stream_id, off, fmt, _dim = pos_ch
    for s, _st, arr in streams:
        if s == stream_id and vcount:
            if fmt == 0:
                arr[:, off : off + 12] = np.ascontiguousarray(positions, dtype='<f4').view(np.uint8).reshape(vcount, 12)
            elif fmt == 1:
                arr[:, off : off + 6] = np.ascontiguousarray(positions, dtype='<f2').view(np.uint8).reshape(vcount, 6)
    index_format = 1 if vcount > 65535 else 0
    idx_dtype = '<u4' if index_format else '<u2'
    idx_bytes = bytearray()
    sub_dicts = []
    for sub_orig, tris in zip(base_rel['m_SubMeshes'], submesh_tris, strict=True):
        arr = np.asarray(tris, dtype=idx_dtype)
        first_byte = len(idx_bytes)
        idx_bytes.extend(arr.tobytes())
        if len(tris):
            pts = positions[np.asarray(tris, dtype=np.int64)]
            lo, hi = pts.min(axis=0), pts.max(axis=0)
            center = ((lo + hi) * 0.5).astype(np.float32)
            extent = ((hi - lo) * 0.5).astype(np.float32)
            first_v = int(arr.min())
            vert_span = int(arr.max()) - first_v + 1
        else:
            center = extent = np.zeros(3, dtype=np.float32)
            first_v = vert_span = 0
        sub_dicts.append(
            {
                'firstByte': first_byte,
                'indexCount': len(tris),
                'topology': int(sub_orig.get('topology', 0)),
                'baseVertex': 0,
                'firstVertex': first_v,
                'vertexCount': vert_span,
                'localAABB': {
                    'm_Center': {'x': float(center[0]), 'y': float(center[1]), 'z': float(center[2])},
                    'm_Extent': {'x': float(extent[0]), 'y': float(extent[1]), 'z': float(extent[2])},
                },
            }
        )
    if vcount:
        lo, hi = positions.min(axis=0), positions.max(axis=0)
        center = ((lo + hi) * 0.5).astype(np.float32)
        extent = ((hi - lo) * 0.5).astype(np.float32)
    else:
        center = extent = np.zeros(3, dtype=np.float32)
    out = dict(base_rel)
    out['m_SubMeshes'] = sub_dicts
    out['m_IndexFormat'] = index_format
    out['m_IndexBuffer'] = list(idx_bytes)
    out['m_VertexData'] = {
        'm_VertexCount': vcount,
        'm_Channels': [dict(c) for c in base_rel['m_VertexData']['m_Channels']],
        'm_DataSize': _pack_streams(streams),
    }
    out['m_LocalAABB'] = {
        'm_Center': {'x': float(center[0]), 'y': float(center[1]), 'z': float(center[2])},
        'm_Extent': {'x': float(extent[0]), 'y': float(extent[1]), 'z': float(extent[2])},
    }
    return out


def _parse_shader_queue(text: str) -> int:
    m = re.search(r'"Queue"\s*=\s*"([A-Za-z]+)([+-]\d+)?"', text)
    if not m:
        return 2000
    base = _QUEUE_BASE.get(m[1], 2000)
    return base + (int(m[2]) if m[2] else 0)


def _decode_channel(streams, ch, dim_wanted):
    dim = int(ch['dimension']) & 0xF
    if dim == 0:
        return None
    stream_id = int(ch['stream'])
    off = int(ch['offset'])
    fmt = int(ch['format'])
    arr = next((a for s, _st, a in streams if s == stream_id), None)
    if arr is None:
        return None
    n = len(arr)
    if n == 0:
        return np.zeros((0, dim_wanted), dtype=np.uint8 if fmt == 2 else np.float32)
    fsize = _CHANNEL_FMT_SIZE.get(fmt, 4)
    raw = np.ascontiguousarray(arr[:, off : off + dim * fsize]).tobytes()
    if fmt == 0:
        vals = np.frombuffer(raw, dtype='<f4').reshape(n, dim)
        return vals[:, :dim_wanted].copy()
    if fmt == 1:
        vals = np.frombuffer(raw, dtype='<f2').reshape(n, dim).astype(np.float32)
        return vals[:, :dim_wanted].copy()
    if fmt == 2:
        vals = np.frombuffer(raw, dtype=np.uint8).reshape(n, dim)
        return vals[:, :dim_wanted].copy()
    return None


def mesh_channels_str(rel) -> str:
    chs = rel['m_VertexData']['m_Channels']

    def has(idx):
        return idx < len(chs) and (int(chs[idx]['dimension']) & 0xF) > 0

    return (
        ('n' if has(1) else '')
        + ('t' if has(2) else '')
        + ('c' if has(3) else '')
        + ('0' if has(4) else '')
        + ('1' if has(5) else '')
        + ('2' if has(6) else '')
        + ('3' if has(7) else '')
    )


def mesh_extract_attrs(rel):
    """Extract (positions, normals, tangents, colors_u8, uv0, uv1, submesh_tris, submesh_topos, channels_str)."""
    vd = rel['m_VertexData']
    streams, _pos_ch = _mesh_streams(vd)
    chs = vd['m_Channels']
    pos = _decode_channel(streams, chs[0], 3) if len(chs) > 0 else None
    nrm = _decode_channel(streams, chs[1], 3) if len(chs) > 1 else None
    tan = _decode_channel(streams, chs[2], 4) if len(chs) > 2 else None
    col_raw = _decode_channel(streams, chs[3], 4) if len(chs) > 3 else None
    if col_raw is not None and col_raw.dtype != np.uint8:
        col = np.clip(np.round(col_raw * 255.0), 0, 255).astype(np.uint8)
    else:
        col = col_raw
    uv0 = _decode_channel(streams, chs[4], 2) if len(chs) > 4 else None
    uv1 = _decode_channel(streams, chs[5], 2) if len(chs) > 5 else None
    subs = _mesh_submesh_triangles(rel)
    topos = [int(sub.get('topology', 0)) for sub in rel['m_SubMeshes']]
    return pos, nrm, tan, col, uv0, uv1, subs, topos, mesh_channels_str(rel)


def make_mesh_release_full(
    name: str,
    positions: np.ndarray,
    submeshes: list,
    normals=None,
    tangents=None,
    colors=None,
    uv0=None,
    uv1=None,
    readable: bool = False,
):
    """Build a Unity 2018.2 release Mesh (class 43) with arbitrary channels (pos, nrm, tan, col, uv0, uv1)."""
    vcount = len(positions)
    index_format = 1 if vcount > 65535 else 0
    idx_dtype = '<u4' if index_format else '<u2'
    idx_bytes = bytearray()
    sub_dicts = []
    for tris in submeshes:
        arr = np.asarray(tris, dtype=idx_dtype)
        first_byte = len(idx_bytes)
        idx_bytes.extend(arr.tobytes())
        if len(tris):
            pts = positions[np.asarray(tris, dtype=np.int64)]
            lo, hi = pts.min(axis=0), pts.max(axis=0)
            center = ((lo + hi) * 0.5).astype(np.float32)
            extent = ((hi - lo) * 0.5).astype(np.float32)
            first_v = int(arr.min())
            vert_span = int(arr.max()) - first_v + 1
        else:
            center = extent = np.zeros(3, dtype=np.float32)
            first_v = vert_span = 0
        sub_dicts.append(
            {
                'firstByte': first_byte,
                'indexCount': len(tris),
                'topology': 0,
                'baseVertex': 0,
                'firstVertex': first_v,
                'vertexCount': vert_span,
                'localAABB': {
                    'm_Center': {'x': float(center[0]), 'y': float(center[1]), 'z': float(center[2])},
                    'm_Extent': {'x': float(extent[0]), 'y': float(extent[1]), 'z': float(extent[2])},
                },
            }
        )
    if vcount:
        lo, hi = positions.min(axis=0), positions.max(axis=0)
        center = ((lo + hi) * 0.5).astype(np.float32)
        extent = ((hi - lo) * 0.5).astype(np.float32)
    else:
        center = extent = np.zeros(3, dtype=np.float32)
    channels = [{'stream': 0, 'offset': 0, 'format': 0, 'dimension': 0} for _ in range(14)]
    offset = 0
    channels[0] = {'stream': 0, 'offset': offset, 'format': 0, 'dimension': 3}
    offset += 12
    has_n = normals is not None and len(normals) == vcount
    if has_n:
        channels[1] = {'stream': 0, 'offset': offset, 'format': 0, 'dimension': 3}
        offset += 12
    has_t = tangents is not None and len(tangents) == vcount
    if has_t:
        channels[2] = {'stream': 0, 'offset': offset, 'format': 0, 'dimension': 4}
        offset += 16
    has_c = colors is not None and len(colors) == vcount
    if has_c:
        channels[3] = {'stream': 0, 'offset': offset, 'format': 2, 'dimension': 4}
        offset += 4
    has_0 = uv0 is not None and len(uv0) == vcount
    if has_0:
        channels[4] = {'stream': 0, 'offset': offset, 'format': 0, 'dimension': 2}
        offset += 8
    has_1 = uv1 is not None and len(uv1) == vcount
    if has_1:
        channels[5] = {'stream': 0, 'offset': offset, 'format': 0, 'dimension': 2}
        offset += 8
    buf = np.zeros((vcount, offset), dtype=np.uint8)
    if vcount:
        o = 0
        buf[:, o : o + 12] = np.ascontiguousarray(positions, dtype='<f4').view(np.uint8).reshape(vcount, 12)
        o += 12
        if has_n:
            buf[:, o : o + 12] = np.ascontiguousarray(normals, dtype='<f4').view(np.uint8).reshape(vcount, 12)
            o += 12
        if has_t:
            buf[:, o : o + 16] = np.ascontiguousarray(tangents, dtype='<f4').view(np.uint8).reshape(vcount, 16)
            o += 16
        if has_c:
            buf[:, o : o + 4] = np.ascontiguousarray(colors, dtype=np.uint8).reshape(vcount, 4)
            o += 4
        if has_0:
            buf[:, o : o + 8] = np.ascontiguousarray(uv0, dtype='<f4').view(np.uint8).reshape(vcount, 8)
            o += 8
        if has_1:
            buf[:, o : o + 8] = np.ascontiguousarray(uv1, dtype='<f4').view(np.uint8).reshape(vcount, 8)
            o += 8
    zero_packed = {'m_NumItems': 0, 'm_Range': 0.0, 'm_Start': 0.0, 'm_Data': [], 'm_BitSize': 0}
    zero_int = {'m_NumItems': 0, 'm_Data': [], 'm_BitSize': 0}
    return {
        'm_Name': name,
        'm_SubMeshes': sub_dicts,
        'm_Shapes': {'vertices': [], 'shapes': [], 'channels': [], 'fullWeights': []},
        'm_BindPose': [],
        'm_BoneNameHashes': [],
        'm_RootBoneNameHash': 0,
        'm_MeshCompression': 0,
        'm_IsReadable': bool(readable),
        'm_KeepVertices': False,
        'm_KeepIndices': False,
        'm_IndexFormat': index_format,
        'm_IndexBuffer': list(idx_bytes),
        'm_VertexData': {'m_VertexCount': vcount, 'm_Channels': channels, 'm_DataSize': buf.tobytes()},
        'm_CompressedMesh': {
            'm_Vertices': dict(zero_packed),
            'm_UV': dict(zero_packed),
            'm_Normals': dict(zero_packed),
            'm_Tangents': dict(zero_packed),
            'm_Weights': dict(zero_int),
            'm_NormalSigns': dict(zero_int),
            'm_TangentSigns': dict(zero_int),
            'm_FloatColors': dict(zero_packed),
            'm_BoneIndices': dict(zero_int),
            'm_Triangles': dict(zero_int),
            'm_UVInfo': 0,
        },
        'm_LocalAABB': {
            'm_Center': {'x': float(center[0]), 'y': float(center[1]), 'z': float(center[2])},
            'm_Extent': {'x': float(extent[0]), 'y': float(extent[1]), 'z': float(extent[2])},
        },
        'm_MeshUsageFlags': 0,
        'm_BakedConvexCollisionMesh': b'',
        'm_BakedTriangleCollisionMesh': b'',
        'm_MeshMetrics[0]': 1.0,
        'm_MeshMetrics[1]': 1.0,
    }


def make_atlas_texture_release(name: str, rgba: np.ndarray, alpha: bool, filter_mode: int):
    """Encode bottom-row-first RGBA uint8 array as DXT1/DXT5 Texture2D release dict + stream_data bytes."""
    h, w = rgba.shape[:2]
    fmt = textures.DXT5 if alpha else textures.DXT1
    stream_data = textures.encode_level(np.ascontiguousarray(rgba, dtype=np.uint8), fmt)
    tex_dict = {
        'm_Name': name,
        'm_ForcedFallbackFormat': textures.RGBA32,
        'm_DownscaleFallback': False,
        'm_Width': int(w),
        'm_Height': int(h),
        'm_CompleteImageSize': len(stream_data),
        'm_TextureFormat': fmt,
        'm_MipCount': 1,
        'm_IsReadable': False,
        'm_StreamingMipmaps': False,
        'm_StreamingMipmapsPriority': 0,
        'm_ImageCount': 1,
        'm_TextureDimension': 2,
        'm_TextureSettings': {
            'm_FilterMode': int(filter_mode),
            'm_Aniso': 1,
            'm_MipBias': 0.0,
            'm_WrapU': 1,  # Clamp
            'm_WrapV': 1,
            'm_WrapW': 1,
        },
        'm_LightmapFormat': 0,
        'm_ColorSpace': 1,
        'image data': b'',
        'm_StreamData': {'offset': 0, 'size': 0, 'path': ''},
    }
    return tex_dict, stream_data


def matrix_to_yaml(mat) -> dict:
    return {f'e{r}{c}': repr(float(mat[r, c])) for r in range(4) for c in range(4)}


def clone_material_release(g: SceneGraph, ref):
    """Clone a Material (project .mat or SyntheticObject) into a mutable release Material dict."""
    key = mesh_key(ref)
    if key is None:
        return None
    guid, fid = key
    if guid is None:
        syn = g.sc.synthetic.get(fid)
        if syn is None or syn.class_id != 21:
            return None
        d = syn.data
        sp = d['m_SavedProperties']
        return {
            **d,
            'm_SavedProperties': {
                'm_TexEnvs': [(k, dict(v)) for k, v in sp['m_TexEnvs']],
                'm_Floats': list(sp['m_Floats']),
                'm_Colors': [(k, dict(v)) for k, v in sp['m_Colors']],
            },
        }
    asset = g.info.db.by_guid.get(guid)
    if asset is None or not asset.is_yaml or asset.classes.get(fid) != 21:
        return None
    doc = asset.docs.get(fid)
    if doc is None:
        return None
    rel, _ = convert.convert(21, doc.fields, _IdentityPptrCtx())
    return rel


def shader_disable_batching(g: SceneGraph, ref, cache) -> bool:
    key = mesh_key(ref)
    if key is None:
        return False
    if key in cache:
        return cache[key]
    guid, _fid = key
    res = False
    if guid is not None:
        asset = g.info.db.by_guid.get(guid)
        spath = (g.info.project / asset.path) if asset is not None else None
        if spath is not None and spath.is_file():
            text = spath.read_text(encoding='utf-8', errors='replace')
            res = bool(re.search(r'"DisableBatching"\s*=\s*"True"', text))
    cache[key] = res
    return res


def shader_info(g: SceneGraph, ref, cache):
    """Return (shader_name, default_render_queue) for a m_Shader reference."""
    key = mesh_key(ref)
    if key is None:
        return None, 2000
    if key in cache:
        return cache[key]
    guid, fid = key
    if guid is None:
        ed = shader_object.editor_builtin_shaders().get(fid)
        if ed is None:
            info = (None, 2000)
        else:
            pf = ed['m_ParsedForm']
            subs = pf.get('m_SubShaders') or ()
            q = int(subs[0].get('m_RenderQueue', 2000)) if subs else 2000
            info = (pf['m_Name'], q)
    else:
        asset = g.info.db.by_guid.get(guid)
        spath = (g.info.project / asset.path) if asset is not None else None
        if spath is None or not spath.is_file():
            info = (None, 2000)
        else:
            text = spath.read_text(encoding='utf-8', errors='replace')
            m = re.search(r'Shader\s+"([^"]+)"', text)
            info = (m[1] if m else None, _parse_shader_queue(text))
    cache[key] = info
    return info


def material_info(g: SceneGraph, ref, mat_cache, shader_cache):
    """Return (mat_name, shader_name, render_queue, depth_layer) for a material reference."""
    key = mesh_key(ref)
    if key is None:
        return None
    if key in mat_cache:
        return mat_cache[key]
    guid, fid = key
    if guid is None:
        syn = g.sc.synthetic.get(fid)
        if syn is None or syn.class_id != 21:
            mat_cache[key] = None
            return None
        d = syn.data
        mat_name = d.get('m_Name', '')
        s_name, s_q = shader_info(g, d.get('m_Shader'), shader_cache)
        custom_q = int(d.get('m_CustomRenderQueue', -1))
        floats = dict(d.get('m_SavedProperties', {}).get('m_Floats', ()))
        depth_layer = floats.get('_CrowDepthLayer')
    else:
        asset = g.info.db.by_guid.get(guid)
        if asset is None or not asset.is_yaml or asset.classes.get(fid) != 21:
            mat_cache[key] = None
            return None
        doc = asset.docs.get(fid)
        if doc is None:
            mat_cache[key] = None
            return None
        f = doc.fields
        mat_name = f.get('m_Name', '')
        s_name, s_q = shader_info(g, f.get('m_Shader'), shader_cache)
        custom_q = int(f.get('m_CustomRenderQueue', -1))
        depth_layer = None
        floats = (f.get('m_SavedProperties') or {}).get('m_Floats')
        if isinstance(floats, dict):
            if '_CrowDepthLayer' in floats:
                depth_layer = float(floats['_CrowDepthLayer'])
        elif isinstance(floats, list):
            for entry in floats:
                if isinstance(entry, dict) and '_CrowDepthLayer' in entry:
                    depth_layer = float(entry['_CrowDepthLayer'])
                    break
    rq = custom_q if custom_q != -1 else s_q
    res = (mat_name, s_name, rq, depth_layer)
    mat_cache[key] = res
    return res


# --------------------------------------------------------------------------- Pass 10a: CullHidden (Pool rocks)

HIDDEN_AREAS = {'Pool'}
HIDDEN_MIN_USES = 1000
HIDDEN_CELL = 2.0
HIDDEN_INSIDE = 0.01


def _is_closed_mesh(vertices: np.ndarray, triangles: np.ndarray) -> bool:
    pos_map = {}
    vid = np.empty(len(vertices), dtype=np.int32)
    for i, v in enumerate(vertices):
        key = (float(v[0]), float(v[1]), float(v[2]))
        if key not in pos_map:
            pos_map[key] = len(pos_map)
        vid[i] = pos_map[key]
    edges = {}
    tris = triangles.reshape(-1, 3)
    for a, b, c in tris:
        ia, ib, ic = int(vid[a]), int(vid[b]), int(vid[c])
        for u, w in ((ia, ib), (ib, ic), (ic, ia)):
            ek = (u, w) if u < w else (w, u)
            edges[ek] = edges.get(ek, 0) + 1
    return bool(edges) and all(n == 2 for n in edges.values())


def cull_hidden(g: SceneGraph):
    """Offline CrowMeshCombineBake.CullHidden (tools/downgrade/unity/MeshCombineBake.cs)."""
    if g.name not in HIDDEN_AREAS:
        return
    filters = [d for d in g.sc.docs if d.class_id == 33]
    uses = {}
    for mf in filters:
        key = mesh_key(mf.fields.get('m_Mesh'))
        if key is not None:
            uses[key] = uses.get(key, 0) + 1
    placings = []
    for mf in filters:
        key = mesh_key(mf.fields.get('m_Mesh'))
        if key is None or uses.get(key, 0) < HIDDEN_MIN_USES:
            continue
        go_id = int(mf.fields['m_GameObject']['fileID'])
        mr = g.component(go_id, 23)
        if mr is None or str(mr.fields.get('m_Enabled', '1')) == '0' or not g.active_in_hierarchy(go_id):
            continue
        tr_id = g.tr_of_go.get(go_id)
        if tr_id is None:
            continue
        placings.append((mf, mr, tr_id, key))
    if not placings:
        return

    mesh_cache = {}
    geom = {}
    planes = {}
    for _, _, _, key in placings:
        if key in geom:
            continue
        rel = load_mesh_release(g, key, mesh_cache)
        if rel is None or len(rel['m_SubMeshes']) != 1:
            geom[key] = None
            continue
        streams, pos_ch = _mesh_streams(rel['m_VertexData'])
        pos = _mesh_positions(streams, pos_ch) if pos_ch is not None else None
        tris = _mesh_submesh_triangles(rel)[0]
        if pos is None or len(tris) < 3:
            geom[key] = None
            continue
        geom[key] = (rel, streams, pos_ch, pos, tris)
        t3 = tris[: (len(tris) // 3) * 3].reshape(-1, 3)
        pa = pos[t3[:, 0]]
        normals = np.cross(pos[t3[:, 1]] - pa, pos[t3[:, 2]] - pa)
        sq = (normals * normals).sum(axis=1)
        valid = sq > 1e-12
        if np.any(valid):
            pa = pa[valid]
            nrm = normals[valid] / np.sqrt(sq[valid])[:, None]
            # Check convex: every vertex on or behind every face plane
            dots = (pos[:, None, :] - pa[None, :, :]) * nrm[None, :, :]
            if float(dots.sum(axis=2).max()) <= 1e-4 and _is_closed_mesh(pos, t3.ravel()):
                planes[key] = (pa.astype(np.float64), nrm.astype(np.float64))

    wcache = {}
    world_mats = {}
    inv_mats = {}
    bounds = {}
    near = {}
    for idx, (_mf, _mr, tr_id, key) in enumerate(placings):
        if geom.get(key) is None:
            continue
        mat = g.world_matrix(tr_id, wcache)
        world_mats[idx] = mat
        inv_mats[idx] = np.linalg.inv(mat)
        pos = geom[key][3]
        wpts = pos @ mat[:3, :3].T + mat[:3, 3]
        bmin, bmax = wpts.min(axis=0), wpts.max(axis=0)
        bounds[idx] = (bmin, bmax)
        if key in planes:
            for cx in range(math.floor(bmin[0] / HIDDEN_CELL), math.floor(bmax[0] / HIDDEN_CELL) + 1):
                for cz in range(math.floor(bmin[2] / HIDDEN_CELL), math.floor(bmax[2] / HIDDEN_CELL) + 1):
                    near.setdefault((cx, cz), []).append(idx)

    cut = off = before = after = verts_before = verts_after = 0
    for idx, (mf, mr, _tr_id, key) in enumerate(placings):
        gdata = geom.get(key)
        if gdata is None:
            continue
        rel, streams, pos_ch, pos, tris = gdata
        bmin, bmax = bounds[idx]
        others = set()
        for cx in range(math.floor(bmin[0] / HIDDEN_CELL), math.floor(bmax[0] / HIDDEN_CELL) + 1):
            for cz in range(math.floor(bmin[2] / HIDDEN_CELL), math.floor(bmax[2] / HIDDEN_CELL) + 1):
                for o in near.get((cx, cz), ()):
                    if o != idx:
                        omin, omax = bounds[o]
                        if np.all(omin <= bmax) and np.all(bmin <= omax):
                            others.add(o)
        t3 = tris[: (len(tris) // 3) * 3].reshape(-1, 3)
        ntris = len(t3)
        before += ntris
        verts_before += len(pos)
        if not others:
            after += ntris
            verts_after += len(pos)
            continue
        mat = world_mats[idx]
        wpts = pos.astype(np.float64) @ mat[:3, :3].T + mat[:3, 3]
        hidden_tri = np.zeros(ntris, dtype=bool)
        for o in others:
            omat = inv_mats[o]
            local = wpts @ omat[:3, :3].T + omat[:3, 3]
            pa, nrm = planes[placings[o][3]]
            # inside[v] = all planes have dot(nrm, local[v] - pa) < -HIDDEN_INSIDE
            d = np.einsum('ij,vj->vi', nrm, local) - np.einsum('ij,ij->i', nrm, pa)[None, :]
            inside_v = np.all(d < -HIDDEN_INSIDE, axis=1)
            if np.any(inside_v):
                hidden_tri |= inside_v[t3[:, 0]] & inside_v[t3[:, 1]] & inside_v[t3[:, 2]]
        keep_t3 = t3[~hidden_tri]
        after += len(keep_t3)
        if len(keep_t3) == ntris:
            verts_after += len(pos)
            continue
        cut += 1
        if len(keep_t3) == 0:
            mr.fields['m_Enabled'] = '0'
            off += 1
            continue
        used = np.zeros(len(pos), dtype=bool)
        used[keep_t3.ravel()] = True
        verts_after += int(used.sum())
        remap = np.full(len(pos), -1, dtype=np.int32)
        remap[used] = np.arange(int(used.sum()), dtype=np.int32)
        new_streams = [(s, st, arr[used].copy()) for s, st, arr in streams]
        new_pos = pos[used].copy()
        new_tris = remap[keep_t3.ravel()]
        new_rel = _rebuild_mesh_release(rel, new_streams, pos_ch, new_pos, [new_tris])
        new_fid = g.sc.add_synthetic(43, new_rel)
        mf.fields['m_Mesh'] = {'fileID': str(new_fid)}
    log(
        f'BUILDER_MCS {g.name} hidden: placings={len(placings)} hulls={len(planes)} cut={cut} off={off} '
        f'triangles={before}->{after} vertices={verts_before}->{verts_after}'
    )


# --------------------------------------------------------------------------- Pass 45: BackingFaces

BACKING_NEAR = 0.02
BACKING_BACK = 0.03
BACKING_CELL = 1.0
BACKING_FACING = 0.9


def backing_faces(g: SceneGraph):
    """Offline CrowBackingFaces (tools/downgrade/unity/BackingFaces.cs)."""
    renderers = []
    for d in g.sc.docs:
        if d.class_id != 23:
            continue
        go_id = int(d.fields['m_GameObject']['fileID'])
        mf = g.component(go_id, 33)
        if mf is None or mesh_key(mf.fields.get('m_Mesh')) is None:
            continue
        tr_id = g.tr_of_go.get(go_id)
        if tr_id is None:
            continue
        renderers.append((d, mf, tr_id))
    if not renderers:
        return

    mesh_cache = {}
    geom_cache = {}
    mat_cache = {}
    shader_cache = {}
    wcache = {}

    def get_geom(key):
        if key not in geom_cache:
            rel = load_mesh_release(g, key, mesh_cache)
            if rel is None:
                geom_cache[key] = None
            else:
                streams, pos_ch = _mesh_streams(rel['m_VertexData'])
                pos = _mesh_positions(streams, pos_ch) if pos_ch is not None else None
                subs = _mesh_submesh_triangles(rel)
                geom_cache[key] = (rel, streams, pos_ch, pos, subs) if pos is not None else None
        return geom_cache[key]

    def is_layered(mref):
        info = material_info(g, mref, mat_cache, shader_cache)
        return (
            info is not None and info[1] == 'CrowVita/Lit' and info[2] <= 2450 and info[3] is not None and info[3] < 0.0
        )

    def is_plain(mref):
        info = material_info(g, mref, mat_cache, shader_cache)
        return info is not None and info[1] is not None and info[2] <= 2450 and 'unlit' in info[1].lower()

    # Collect depth-layered lit faces into spatial cells
    lit = {}  # (cx, cy, cz) -> list of (a, b, c, n)
    for mr, mf, tr_id in renderers:
        mats = mr.fields.get('m_Materials') or []
        layered_subs = [s for s, mref in enumerate(mats) if is_layered(mref)]
        if not layered_subs:
            continue
        gdata = get_geom(mesh_key(mf.fields.get('m_Mesh')))
        if gdata is None:
            continue
        _rel, _streams, _pos_ch, pos, subs = gdata
        mat = g.world_matrix(tr_id, wcache)
        wpts = pos.astype(np.float64) @ mat[:3, :3].T + mat[:3, 3]
        for s in layered_subs:
            if s >= len(subs) or len(subs[s]) < 3:
                continue
            t3 = subs[s][: (len(subs[s]) // 3) * 3].reshape(-1, 3)
            pa, pb, pc = wpts[t3[:, 0]], wpts[t3[:, 1]], wpts[t3[:, 2]]
            nrm = np.cross(pb - pa, pc - pa)
            sq = (nrm * nrm).sum(axis=1)
            valid = sq >= 1e-12
            if not np.any(valid):
                continue
            pa, pb, pc = pa[valid], pb[valid], pc[valid]
            nrm = nrm[valid] / np.sqrt(sq[valid])[:, None]
            mins = np.floor(np.minimum(np.minimum(pa, pb), pc) / BACKING_CELL).astype(np.int32)
            maxs = np.floor(np.maximum(np.maximum(pa, pb), pc) / BACKING_CELL).astype(np.int32)
            for i in range(len(pa)):
                face = (pa[i], pb[i], pc[i], nrm[i])
                x0, y0, z0 = int(mins[i, 0]), int(mins[i, 1]), int(mins[i, 2])
                x1, y1, z1 = int(maxs[i, 0]), int(maxs[i, 1]), int(maxs[i, 2])
                for cx in range(x0, x1 + 1):
                    for cy in range(y0, y1 + 1):
                        for cz in range(z0, z1 + 1):
                            lit.setdefault((cx, cy, cz), []).append(face)
    if not lit:
        return

    # Pack each spatial cell into contiguous numpy arrays for fast vectorized tests
    lit_cells = {
        cell: (
            np.array([f[0] for f in faces], dtype=np.float64),
            np.array([f[1] for f in faces], dtype=np.float64),
            np.array([f[2] for f in faces], dtype=np.float64),
            np.array([f[3] for f in faces], dtype=np.float64),
        )
        for cell, faces in lit.items()
    }

    meshes_moved = moved = 0
    for mr, mf, tr_id in renderers:
        mats = mr.fields.get('m_Materials') or []
        plain_subs = [s for s, mref in enumerate(mats) if is_plain(mref)]
        if not plain_subs:
            continue
        mkey = mesh_key(mf.fields.get('m_Mesh'))
        gdata = get_geom(mkey)
        if gdata is None:
            continue
        rel, streams, pos_ch, pos, subs = gdata
        mat = g.world_matrix(tr_id, wcache)
        wpts = pos.astype(np.float64) @ mat[:3, :3].T + mat[:3, 3]
        behind = {}  # sub_idx -> list of (tri_offset, face_normal)
        for s in plain_subs:
            if s >= len(subs) or len(subs[s]) < 3:
                continue
            t3 = subs[s][: (len(subs[s]) // 3) * 3].reshape(-1, 3)
            pa, pb, pc = wpts[t3[:, 0]], wpts[t3[:, 1]], wpts[t3[:, 2]]
            nrm = np.cross(pb - pa, pc - pa)
            sq = (nrm * nrm).sum(axis=1)
            mids = (pa + pb + pc) / 3.0
            cells = np.floor(mids / BACKING_CELL).astype(np.int32)
            for i in range(len(t3)):
                if sq[i] < 1e-12:
                    continue
                cell = (int(cells[i, 0]), int(cells[i, 1]), int(cells[i, 2]))
                bucket = lit_cells.get(cell)
                if bucket is None:
                    continue
                oa, ob, oc, on = bucket
                fn = nrm[i] / math.sqrt(float(sq[i]))
                dots = on @ fn
                cand = np.flatnonzero(dots >= BACKING_FACING)
                if len(cand) == 0:
                    continue
                oa_c, ob_c, oc_c, on_c = oa[cand], ob[cand], oc[cand], on[cand]
                da = np.einsum('ij,ij->i', on_c, pa[i] - oa_c)
                db = np.einsum('ij,ij->i', on_c, pb[i] - oa_c)
                dc = np.einsum('ij,ij->i', on_c, pc[i] - oa_c)
                ok = (
                    (da <= 0.0)
                    & (db <= 0.0)
                    & (dc <= 0.0)
                    & (da >= -BACKING_NEAR)
                    & (db >= -BACKING_NEAR)
                    & (dc >= -BACKING_NEAR)
                )
                if not np.any(ok):
                    continue
                mid = mids[i]
                for k in np.flatnonzero(ok):
                    ab = float(np.dot(np.cross(ob_c[k] - oa_c[k], mid - oa_c[k]), on_c[k]))
                    bc = float(np.dot(np.cross(oc_c[k] - ob_c[k], mid - ob_c[k]), on_c[k]))
                    ca = float(np.dot(np.cross(oa_c[k] - oc_c[k], mid - oc_c[k]), on_c[k]))
                    if (ab >= 0.0 and bc >= 0.0 and ca >= 0.0) or (ab <= 0.0 and bc <= 0.0 and ca <= 0.0):
                        behind.setdefault(s, []).append((i * 3, fn))
                        break
        if not behind:
            continue
        inv_lin = np.linalg.inv(mat[:3, :3])
        copies = []
        extra_pos = []
        new_subs = [arr.copy() for arr in subs]
        next_v = len(pos)
        for s, items in behind.items():
            tarr = new_subs[s]
            for t, fn in items:
                offset = (inv_lin @ (-fn * BACKING_BACK)).astype(np.float32)
                for k in range(3):
                    src_v = int(tarr[t + k])
                    copies.append(src_v)
                    extra_pos.append(pos[src_v] + offset)
                    tarr[t + k] = next_v
                    next_v += 1
                moved += 1
        copies_arr = np.asarray(copies, dtype=np.int64)
        new_streams = [(s, st, np.concatenate([arr, arr[copies_arr]], axis=0)) for s, st, arr in streams]
        new_pos = np.concatenate([pos, np.asarray(extra_pos, dtype=np.float32)], axis=0)
        new_rel = _rebuild_mesh_release(rel, new_streams, pos_ch, new_pos, new_subs)
        new_fid = g.sc.add_synthetic(43, new_rel)
        mf.fields['m_Mesh'] = {'fileID': str(new_fid)}
        meshes_moved += 1
    if moved:
        log(f'BUILDER_BACKING {g.name} meshes={meshes_moved} triangles={moved}')


# --------------------------------------------------------------------------- Entry point


_scripts_cache = {}


def process_scene(sc, info):
    """vitakit.builder process_scene hook: run all Crow Country offline scene passes in callbackOrder."""
    import mcs_bake
    import merge_passes

    switches = build_switches('vita', ('build',))
    proj = info.project
    if proj not in _scripts_cache:
        _scripts_cache[proj] = scripts.Scripts(proj)
    g = SceneGraph(sc, info, _scripts_cache[proj])
    mesh_cache = {}

    if switches['CROW_VARIANT_BAKE'] == 'on':
        variant_bake(g)
    if switches['CROW_STACK_FOLD'] == 'on':
        stacked_layers(g)
    if switches['CROW_PROBUILDER'] != 'off':
        probuilder_meshes(g, switches['CROW_PROBUILDER'])
    if switches['CROW_MERGE'] != 'off':
        merge_passes.merge_scene(g, switches['CROW_MERGE'], switches, mesh_cache)
    if switches['CROW_SPLIT'] != 'off':
        merge_passes.split_scene(g, switches['CROW_SPLIT'], mesh_cache)
    if switches['CROW_PLAYER_MERGE'] != 'off':
        merge_passes.player_merge_pass(g, switches['CROW_PLAYER_MERGE'], switches, mesh_cache)
    if switches['CROW_MCS_BAKE'] != 'off':
        mcs_bake.mesh_combine_bake(g, mesh_cache)
    garbage_collect_meshes(g)
    if switches['CROW_STRIP'] == 'on':
        strip_scenes(g)
    if switches['CROW_MCS_STRIP'] == 'on':
        mesh_combine_strip(g)
    if switches['CROW_BACKING'] == 'on':
        backing_faces(g)
