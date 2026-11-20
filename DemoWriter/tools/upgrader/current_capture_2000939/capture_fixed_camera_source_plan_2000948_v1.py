"""Compare converted and genuine Nuke lighting from original-demo probe points."""

import argparse
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..demo_file_io_v1 import pin_demo
from ..dockcase_output_path_v1 import fresh_directory
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..numeric_evidence_destination_2000947_v1 import pin as pin_map
from ..numeric_report_io_v1 import document
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .follow_observer_target_v1 import follow
from .owned_demo_prediction_2000947_v1 import Control
from .owned_frame_time_2000943_v1 import exchange
from .owned_window_pixels_v1 import read_window
from .readonly_fixed_camera_lighting_2000948_v2 import boolean, camera, compare, sample_window
from .readonly_observer_modes_2000948_v1 import IN_EYE, validate_observer_modes
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader
from .readonly_viewmodel_window_2000948_v1 import rgb
from .readonly_weapon_identity_2000948_v1 import weapon_identity


MAP_SHA = 'AB56860B13C86EAD3F0F17F1488E4CEC44AC0208DBFDDA9F1FECB5D5E769D4A7'
HERE = Path(__file__).parent
DEPENDENCIES = [HERE/name for name in (
    'capture_readonly_pose_step_2000946_v4.py', 'owned_demo_prediction_2000947_v1.py',
    'readonly_fixed_camera_lighting_2000948_v2.py', 'readonly_indirect_window_2000948_v1.py',
    'readonly_observer_modes_2000948_v1.py', 'readonly_pose_2000947_v1.py',
    'readonly_pose_2000948_v1.py', 'readonly_scene_owner_2000948_v1.py',
    'readonly_weapon_identity_2000948_v1.py', 'follow_observer_target_v1.py',
    'readonly_viewmodel_window_2000948_v1.py', 'owned_window_pixels_v1.py',
    'owned_frame_time_2000943_v1.py', 'weapon_probe_schedule_2000943_v1.py',
)] + [HERE.parent/name for name in (
    'exact_seek_console_barrier_v1.py', 'profiles/observer_modes_2000948.json',
    'profiles/weapon_identity_2000948.json',
)]


def sample_followed_window(process, send, read):
    """Measure the native in-eye camera with the HUD and viewmodel hidden."""
    names = ('spec_autodirector', 'cl_drawhud', 'r_drawviewmodel', 'r_indirectlighting')
    original = {name: boolean(send, read, name) for name in names}
    io.require(original['r_indirectlighting'], 'Normal indirect lighting required')

    def switch(name, value):
        exchange(send, read, [f'{name} {int(value)}'])
        io.require(boolean(send, read, name) == value, f'Owned console refused {name}')

    def snap(position):
        io.require(camera(send, read) == position, 'Followed camera drifted')
        frame = rgb(read_window(process))
        io.require(int(frame.max()) >= 32, 'Owned camera read is blank')
        return frame

    try:
        for name in names[:3]:
            switch(name, False)
        position = camera(send, read)
        first, repeat = snap(position), snap(position)
        switch('r_indirectlighting', False)
        read(.6)
        off, off_repeat = snap(position), snap(position)
        switch('r_indirectlighting', True)
        read(.6)
        restored = snap(position)
        io.require(camera(send, read) == position, 'Followed camera drifted after measurements')
    finally:
        for name, value in reversed(list(original.items())):
            if boolean(send, read, name) != value:
                switch(name, value)
    return dict(target=position, actual=position, route='verified_native_in_eye'), (
        first, repeat, off, off_repeat, restored)


def capture_views(out, options, targets, camera_targets, *, slow_seek=False):
    images = {}

    def probe(process, send, read, label):
        player, wire = targets[label]
        observer = OwnedReader(process)
        try:
            before = observer.observer_target()
            io.require(before['mode'] == IN_EYE and before['target_wire_handle'] == wire,
                       'Exact followed actor required before camera placement')

            def restore():
                selection = follow(send, read, observer.observer_target,
                                   player=player, mode=IN_EYE, wire=wire)
                witness = selection['witness']
                io.require(witness['target_full_handle'] == before['target_full_handle'],
                           'Restored observer target generation differs')
                return dict(mode=witness['mode'], target=wire, cycle_steps=selection['cycle_steps'])

            if label in camera_targets:
                try:
                    if slow_seek:
                        exchange(send, read, ['demo_timescale 1'])
                    placement, frames, restored = sample_window(
                        process, send, read, player, restore, camera_targets[label])
                finally:
                    if slow_seek:
                        exchange(send, read, ['demo_timescale .01'])
            else:
                placement, frames = sample_followed_window(process, send, read)
                after = observer.observer_target()
                io.require(after['mode'] == IN_EYE
                           and after['target_full_handle'] == before['target_full_handle'],
                           'Followed actor changed during lighting capture')
                restored = dict(mode=IN_EYE, target=wire, cycle_steps=0)
        finally:
            observer.close()
        images[label] = (placement, frames)
        return dict(label=label, placement=placement, restored_target=restored,
                    memory_reads=5, frames_saved=0, controls_restored=True)

    code = capture(['--out', str(out), '--exact-seek', '--fast', '--fps-limit', '60',
                    '--observer-modes', str(IN_EYE), *options],
                   reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__),
                   adapter_dependencies=DEPENDENCIES, task_readers={'identity': weapon_identity},
                   console_control=Control(1), exact_seek_waiter=wait_exact_seek,
                   paused_render_probe=probe)
    io.require(code == 0, f'Native lighting observation failed. See {out / "result.json"}')
    ref, native = document(out/'result.json')
    io.require(native['state'] == 'observations_collected' and not native['failures']
               and native['modules']['client.dll']['sha256'] == CLIENT_SHA
               and native['demo_prediction_control']['actual'] == 1
               and native['process_exit_code'] == native['frames_saved'] == 0
               and all(native[key] for key in (
                   'alias_removed', 'owned_process_closed', 'fps_limit_controls_restored',
                   'demo_prediction_control_restored', 'runtime_unchanged', 'source_unchanged',
                   'adapter_sources_unchanged')),
               'Owned session closure and restoration required')
    labels = [row['actual_paused_console_label'] for row in native['samples']]
    io.require(labels == list(targets) and all(
        row['console_label_stable'] and row['observer_target_bracketed'] and not row['errors']
        and row['render_probe']['placement'] == images[label][0]
        for row, label in zip(native['samples'], labels, strict=True)),
        'All requested labels and restored actors must match')
    return ref, native, images


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('plan', 'control', 'control-playback', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    for name in ('ticks', 'control-ticks'):
        parser.add_argument('--'+name, type=int, nargs='+', required=True)
    parser.add_argument('--candidate-camera', choices=('free', 'in-eye'), default='free')
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    io.require(1 <= len(args.ticks) == len(args.control_ticks) <= 5
               and args.ticks == sorted(set(args.ticks))
               and args.control_ticks == sorted(set(args.control_ticks)),
               'One to five ascending unique labels per input required')
    plan_ref, plan = document(args.plan)
    exact = {}
    for tick in args.ticks:
        point, = [row for row in plan['points'] if row['tick'] == tick]
        exact[tick] = point
    control_ref, control = document(args.control)
    playback_ref, playback = document(args.control_playback)
    local = control['local_player']
    player, wire = playback['follow_player'], local['pawn_wire_handle']
    io.require(control['schema'] == 'native-weapon-idle-control.2000948.v1'
               and control['recording_kind'] == 'sourcetv' and control['owned_process_closed']
               and playback['demo'] == pin_demo(control['recorded_demo']['path']) == control['recorded_demo']
               and playback['state'] == 'observations_collected' and playback['owned_process_closed']
               and playback['modules']['client.dll']['sha256'] == CLIENT_SHA,
               'Previously checked genuine SourceTV recording required')
    verified = {row['actual_paused_console_label'] for row in playback['samples']
                if row['console_label_stable'] and row['observer_target_bracketed']
                and len(row['actors']) == 1 and row['actors'][0]['source_wire_handle'] == wire}
    io.require(set(args.control_ticks) <= verified, 'Control labels must have verified live actor states')
    map_file = pin_map(io.GAME/'csgo/maps/de_nuke.vpk')
    io.require(map_file['sha256'] == MAP_SHA, 'Exact installed Nuke archive required')
    args.out.mkdir()
    use_free_camera = args.candidate_camera == 'free'
    candidate_ref, candidate, candidate_views = capture_views(
        args.out/'candidate',
        ['--source-weapon-plan', str(args.plan), '--opening-tick', '0', '--seek-timescale', '.01',
         '--weapon-identity', '--paired-owner-inventory', '--probe-ticks', *map(str, args.ticks)],
        {tick: (p['player'], p['pawn_wire_handle']) for tick, p in exact.items()},
        dict.fromkeys(args.ticks) if use_free_camera else {},
        slow_seek=True,
    )
    io.require(candidate['demo'] == plan['candidate'] and candidate['original_source_unchanged']
               and candidate['source_plan_unchanged'],
               'Source-verified conversion identity required')
    pairs = list(zip(args.ticks, args.control_ticks, strict=True))
    control_native_ref, genuine, genuine_views = capture_views(
        args.out/'genuine',
        ['--control-recording', str(args.control), '--follow-player', player,
         '--only-pawn', str(local['pawn_index']), '--ticks', *map(str, args.control_ticks)],
        dict.fromkeys(args.control_ticks, (player, wire)),
        {b: candidate_views[a][0]['actual'] for a, b in pairs},
    )
    io.require(genuine['demo'] == control['recorded_demo'] and pin_map(map_file['path']) == map_file
               and io.pin(args.plan) == plan_ref and io.pin(args.control) == control_ref
               and io.pin(args.control_playback) == playback_ref, 'Lighting comparison inputs changed')
    measurements = []
    for pair_index, (a, b) in enumerate(pairs):
        a_pose, a_frames = candidate_views[a]
        b_pose, b_frames = genuine_views[b]
        actor, = candidate['samples'][pair_index]['actors']
        identity = actor['native_weapon_identity']['values']
        io.require(actor['active_weapon_wire_handle'] == exact[a]['handle']
                   and identity['m_nSubclassID'] == exact[a]['subclass'], 'Original held identity differs')
        placement_matches = a_pose['actual'] == b_pose['actual']
        measurements.append(dict(
            candidate_tick=a, genuine_tick=b, candidate_camera=a_pose, genuine_camera=b_pose,
            placement_matches=placement_matches, held_item=identity['m_iItemDefinitionIndex'],
            held_class=exact[a]['weapon_class'], held_handle=exact[a]['handle'],
            measurement=compare(a_frames,b_frames) if placement_matches else None,
        ))
    report = dict(schema='source-plan-fixed-camera-lighting.2000948.v1', producer=io.pin(__file__),
                  map=map_file, client_sha256=CLIENT_SHA, source_plan=plan_ref,
                  candidate=candidate_ref, genuine=control_native_ref,
                  control=control_ref, control_playback=playback_ref, candidate_camera=args.candidate_camera,
                  samples=measurements, frames_saved=0,
                  limitations=['Stable pixels can include dynamic objects from distinct matches.',
                               'Matching console poses and edge overlap are measured for each pair.',
                               'Mesh visibility and object-specific lighting are separate checks.'])
    path = args.out/'comparison.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(path), flush=True)
    return 0 if all(row['placement_matches'] for row in measurements) else 1


if __name__ == '__main__':
    raise SystemExit(main())
