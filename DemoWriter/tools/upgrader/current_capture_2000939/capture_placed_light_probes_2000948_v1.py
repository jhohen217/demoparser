"""Capture placed Nuke light-probe volumes at the localized dark-region camera."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..numeric_evidence_destination_2000947_v1 import pin as pin_map
from ..numeric_report_io_v1 import document
from ..port.port_client_static import Image, schema_named
from ..readonly_scene_metadata_v1 import number, pointer, read
from .capture_fixed_camera_source_plan_2000948_v1 import DEPENDENCIES
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .follow_observer_target_v1 import follow
from .owned_demo_prediction_2000947_v1 import Control
from .owned_frame_time_2000943_v1 import exchange
from .readonly_fixed_camera_lighting_2000948_v2 import boolean, camera, place_camera
from .readonly_light_probe_bindings_2000948_v1 import BY_RTTI, LightProbeReader, PROFILE
from .readonly_observer_modes_2000948_v1 import IN_EYE, validate_observer_modes
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader
from .readonly_weapon_identity_2000948_v1 import weapon_identity


HERE = Path(__file__).parent
PROBE_DEPENDENCIES = [*DEPENDENCIES, PROFILE, *[HERE/name for name in (
    'readonly_light_probe_bindings_2000948_v1.py', 'readonly_scene_binding_census_2000948_v1.py',
    'readonly_scene_binding_census_2000947_v1.py', 'readonly_scene_binding_census_2000947_v2.py',
    'readonly_task_resources_2000947_v1.py',
)], *[HERE.parent/name for name in (
    'port/prove_light_probe_bindings_2000948_v1.py', 'readonly_scene_metadata_v1.py',
    'port/port_client_static.py', 'profiles/scene_resource_bindings_2000948.json',
)]]

COMMON_SELECTION = dict(m_Entity_bMoveable='B', m_Entity_nPriority='i', m_Entity_bStartDisabled='B')
COMBINED_SELECTION = dict(COMMON_SELECTION, m_Entity_Color='4B', m_Entity_flBrightness='f',
                          m_Entity_bCustomCubemapTexture='B', m_Entity_nEnvCubeMapArrayIndex='i',
                          m_Entity_flEdgeFadeDist='f', m_Entity_vEdgeFadeDists='3f')

class PlacedProbeReader(LightProbeReader):
    def scene_census(self):
        census = super().scene_census()
        self._volume_roots = {row['index']: row for row in census['base_entity_roots']
                              if census['class_profiles'][row['class_vtable']]['type_name'] in BY_RTTI}
        return census

    def selection_layout(self):
        if not hasattr(self, '_selection_layout'):
            image = Image(self.modules['client.dll']['path'], CLIENT_SHA)
            formats = dict(C_EnvLightProbeVolume=COMMON_SELECTION,
                           C_EnvCombinedLightProbeVolume=COMBINED_SELECTION)
            self.schemas.update({name: schema_named(image, name) for name in formats})
            self._selection_layout = {
                name: {key: (self.field(name, key), '<'+fmt) for key, fmt in fields.items()}
                for name, fields in formats.items()
            }
        return self._selection_layout

    def placed_volumes(self, actors):
        inventory = self.owned_model_inventory(actors)['light_probe_census']
        selection = self.selection_layout()
        owner, origin, angles, scale = (self.field('CGameSceneNode', name) for name in (
            'm_pOwner', 'm_vecAbsOrigin', 'm_angAbsRotation', 'm_flAbsScale'))
        scene_member = self.field('C_BaseEntity', 'm_pGameSceneNode')
        for volume in inventory['volumes']:
            root = self._volume_roots[volume['index']]
            scene = pointer(self, root['entity']+scene_member)
            io.require(scene == root['scene'] and pointer(self, scene+owner) == root['entity'],
                       'Probe placement refers to the same scene owner')
            pos = list(struct.unpack('<3f', read(self, scene+origin, 12)))
            rotation = list(struct.unpack('<3f', read(self, scene+angles, 12)))
            factor = number(self, scene+scale, 'f')
            io.require(all(math.isfinite(x) for x in [*pos, *rotation, factor]) and factor > 0,
                       'Valid finite probe placement required')
            volume['placement'] = dict(origin=pos, angles=rotation, scale=factor)
            volume['selection'] = {}
            for field, (offset, fmt) in selection[volume['class_name']].items():
                values = struct.unpack(fmt, read(self, root['entity']+offset, struct.calcsize(fmt)))
                io.require(all(math.isfinite(x) for x in values), 'Finite probe selection values required')
                volume['selection'][field] = values[0] if len(values) == 1 else list(values)
        return inventory


def local_point(point, placement):
    """Inverse Z-Y-X rotation of Source QAngles in pitch, yaw, roll order."""
    pitch, yaw, roll = map(math.radians, placement['angles'])
    factor = placement['scale']
    x, y, z = ((p-center)/factor for p, center in zip(point, placement['origin'], strict=True))
    x, y = math.cos(yaw)*x+math.sin(yaw)*y, -math.sin(yaw)*x+math.cos(yaw)*y
    x, z = math.cos(pitch)*x-math.sin(pitch)*z, math.sin(pitch)*x+math.cos(pitch)*z
    y, z = math.cos(roll)*y+math.sin(roll)*z, -math.sin(roll)*y+math.cos(roll)*z
    return x, y, z


def distance_to_volume(volume, point):
    local = local_point(point, volume['placement'])
    bounds = volume['geometry']
    lo, hi = bounds['m_Entity_vBoxMins'], bounds['m_Entity_vBoxMaxs']
    distance = math.sqrt(sum(max(a-x, x-b, 0)**2 for x,a,b in zip(local,lo,hi,strict=True)))
    return distance * volume['placement']['scale']


def volume_signatures(inventory):
    """Match physical volumes and bindings independently of local entity indices."""
    return Counter(json.dumps({k: v for k, v in row.items() if k != 'index'},
                              sort_keys=True, separators=(',', ':'), allow_nan=False)
                   for row in inventory['volumes'])


def capture_at_camera(out, options, actor, label, position, slow_seek):
    player, entity_index, wire = actor

    def probe(process, send, receive, tick):
        io.require(tick == label, 'Exact localized label required')
        reader = PlacedProbeReader(process)
        try:
            starting = reader.observer_target()
            io.require(starting['mode'] == IN_EYE and starting['target_wire_handle'] == wire,
                       'Exact starting spectator target required')
            director = boolean(send, receive, 'spec_autodirector')
            try:
                if slow_seek:
                    exchange(send, receive, ['demo_timescale 1'])
                exchange(send, receive, ['spec_autodirector 0'])
                io.require(not boolean(send, receive, 'spec_autodirector'), 'Manual camera mode required')
                placed = place_camera(send, receive, player, position)
                io.require(placed['actual'] == position, 'Exact localized camera position required')
                actors = {entity_index: wire}
                first = reader.placed_volumes(actors)
                second = reader.placed_volumes(actors)
                io.require(first == second and camera(send, receive) == position,
                           'Paired volume fields and camera must match')
            finally:
                try:
                    exchange(send, receive, [f'spec_autodirector {int(director)}'])
                    io.require(boolean(send, receive, 'spec_autodirector') == director,
                               'Spectator control must restore')
                finally:
                    try:
                        restored = follow(send, receive, reader.observer_target,
                                          player=player, mode=IN_EYE, wire=wire)
                        io.require(restored['witness']['target_full_handle'] == starting['target_full_handle'],
                                   'Followed actor generation must restore')
                    finally:
                        if slow_seek:
                            exchange(send, receive, ['demo_timescale .01'])
        finally:
            reader.close()
        return dict(placement=placed, light_probes=first, paired_equal=True,
                    frames_saved=0, controls_restored=True)

    code = capture(['--out', str(out), '--exact-seek', '--fast', '--fps-limit', '60',
                    '--observer-modes', str(IN_EYE), *options],
                   reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__),
                   adapter_dependencies=PROBE_DEPENDENCIES, task_readers={'identity': weapon_identity},
                   console_control=Control(1), exact_seek_waiter=wait_exact_seek, paused_render_probe=probe)
    io.require(code == 0, f'Probe observation failed. See {out / "result.json"}')
    ref, native = document(out/'result.json')
    sample, = native['samples']
    io.require(native['state'] == 'observations_collected' and not native['failures']
               and native['modules']['client.dll']['sha256'] == CLIENT_SHA
               and native['demo_prediction_control']['actual'] == 1
               and native['frames_saved'] == native['process_exit_code'] == 0
               and all(native[key] for key in ('owned_process_closed', 'alias_removed',
                   'runtime_unchanged', 'source_unchanged', 'demo_prediction_control_restored',
                   'fps_limit_controls_restored', 'adapter_sources_unchanged'))
               and sample['actual_paused_console_label'] == label and sample['console_label_stable']
               and sample['observer_target_bracketed'] and sample['render_probe']['paired_equal'],
               'Exact camera, tick and restored owned session required')
    return ref, native, sample['render_probe']['light_probes']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--reference', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    reference_ref, reference = document(args.reference)
    io.require(reference['schema'] == 'independent-nuke-scene-lighting-verification.2000948.v1'
               and reference['client_sha256'] == CLIENT_SHA, 'Exact localization report required')
    match_ref, match = document(reference['matched_comparison']['path'])
    plan_ref, plan = document(reference['source_plan']['path'])
    control_ref, control = document(match['control']['path'])
    playback_ref, playback = document(match['control_playback']['path'])
    case = reference['largest_dark_region']
    a, b, position = case['candidate_tick'], case['genuine_tick'], case['camera']
    point, = [row for row in plan['points'] if row['tick'] == a]
    local = control['local_player']
    player = playback['follow_player']
    io.require(match_ref == reference['matched_comparison'] and plan_ref == reference['source_plan']
               and control_ref == match['control'] and playback_ref == match['control_playback']
               and plan['candidate'] == reference['demo'] and (a,b) == (151457,1519)
               and pin_map(reference['map']['path']) == reference['map'], 'Exact input witnesses required')
    args.out.mkdir()
    c_ref, candidate, left = capture_at_camera(
        args.out/'candidate',
        ['--source-weapon-plan', plan_ref['path'], '--opening-tick', '0', '--seek-timescale', '.01',
         '--paired-owner-inventory', '--weapon-identity', '--probe-ticks', str(a)],
        (point['player'], point['pawn'], point['pawn_wire_handle']), a, position, True,
    )
    g_ref, genuine, right = capture_at_camera(
        args.out/'genuine',
        ['--control-recording', control_ref['path'], '--follow-player', player,
         '--only-pawn', str(local['pawn_index']), '--ticks', str(b)],
        (player, local['pawn_index'], local['pawn_wire_handle']), b, position, False,
    )
    io.require(candidate['demo'] == reference['demo'] and candidate['original_source_unchanged']
               and candidate['source_plan_unchanged'] and genuine['demo'] == control['recorded_demo']
               and pin_map(reference['map']['path']) == reference['map'], 'Exact demo lineage required')
    world_point = tuple(map(float, position[:3]))
    samples = {}
    for role, ref, inventory in [('candidate', c_ref, left), ('genuine', g_ref, right)]:
        nearest = sorted((dict(index=v['index'], class_name=v['class_name'],
                               handshake=v['geometry']['m_Entity_nHandshake'],
                               distance=distance_to_volume(v, world_point))
                          for v in inventory['volumes'] if v['enabled']),
                         key=lambda row:(row['distance'], row['handshake']))
        samples[role] = dict(native=ref, total=len(inventory['volumes']),
                             containing=[row for row in nearest if row['distance'] <= .001],
                             closest=nearest[:8])
    converted, genuine_signatures = map(volume_signatures, (left, right))
    unique = {'candidate': converted-genuine_signatures, 'genuine': genuine_signatures-converted}
    result = dict(schema='nuke-placed-light-probe-capture.2000948.v1', producer=io.pin(__file__),
                  reference=reference_ref, map=reference['map'], camera=position,
                  candidate_tick=a, genuine_tick=b, samples=samples, frames_saved=0,
                  complete_volumes_match=converted == genuine_signatures,
                  differing_volumes={role: [dict(count=count, volume=json.loads(value))
                                            for value, count in rows.items()]
                                     for role, rows in unique.items()})
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(path), flush=True)


if __name__ == '__main__':
    main()
