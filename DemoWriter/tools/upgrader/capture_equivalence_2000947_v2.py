"""Compare unchanged measurements while preserving both real reader identities.

V5 extends genuine recording admission only. Each comparison verifies that AST
claim against the actual pinned source bytes and checks the original controls
directly; it does not relabel or modify either native report.
"""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .capture_equivalence_2000947_v1 import check_paused_start_barriers
from .port.prove_source_admission_equivalence_2000947_v1 import same_original_shape


ROOT = Path(__file__).parent / 'current_capture_2000939'
WRAPPERS = ('capture_readonly_pose_2000947_v4.py', 'capture_readonly_pose_2000947_v5.py')


def admission_only_sources():
    pairs = [WRAPPERS, ('validate_recorded_reference_2000946_v2.py', 'validate_recorded_reference_2000947_v1.py')]
    for old, new in pairs:
        io.require(same_original_shape((ROOT/old).read_text(encoding='utf8'),
                                       (ROOT/new).read_text(encoding='utf8')),
                   'Reader measurements or original source guards changed beyond explicit admission')


def check_capture(native, expected_wrappers):
    admission_only_sources()
    allowed = [io.pin(ROOT/name) for name in WRAPPERS]
    wrapper = native['reader']
    io.require(wrapper in allowed and wrapper in expected_wrappers and
        native['adapter_sources'].count(wrapper) == 1 and
        native['producer'] == io.pin(ROOT/'capture_readonly_pose_step_2000946_v4.py') and
        native['adapter_sources'].count(io.pin(ROOT/'readonly_combined_pose_phase_2000947_v6.py')) == 1 and
        all(io.pin(ref['path']) == ref for ref in native['adapter_sources']),
        'Exact source-admission-only current both-history collector required')
    added = io.pin(ROOT/'validate_recorded_reference_2000947_v1.py')
    io.require(native['adapter_sources'].count(added) == int(wrapper == allowed[1]),
               'Actual current source validator dependency must match the actual reader')
    io.require(native['exact_seek'] and native['label_boundaries'] and native['fast_mode'] and
        native['observer_preroll_ticks'] == 2 and native['seek_timescale'] == .125 and
        native['fps_limit'] == 30 and native['run_sample_limit'] == 1500 and
        native['demo_prediction_control']['actual'] == 0 and native['demo_prediction_control_restored'] and
        all(w['timescale'] == .125 and w['wall_seconds'] == 4 for w in native['running_windows']),
        'Unchanged preroll, FPS, prediction and observation budgets required')
    check_paused_start_barriers(native)


def measurement_dependencies(native):
    admission = [io.pin(ROOT/name) for name in (*WRAPPERS, 'validate_recorded_reference_2000947_v1.py')]
    return [ref for ref in native['adapter_sources'] if ref not in admission]


def same_capture(reference, observation):
    expected = [io.pin(ROOT/name) for name in WRAPPERS]
    check_capture(reference, expected)
    check_capture(observation, expected)
    io.require(measurement_dependencies(reference) == measurement_dependencies(observation),
               'All actual native measurement dependencies must match')
    io.require(reference.get('run_sample_limit',1000)==observation.get('run_sample_limit',1000),
               'Same running observation budget required')
    io.require(all(reference[k]==observation[k] for k in
                   ('producer','runtime','running_metrics','requested_observer_modes','fast_mode')),
               'Same capture program, metrics, camera, read mode and runtime required')
    io.require(reference.get('observer_preroll_ticks',0)==observation.get('observer_preroll_ticks',0),
               'Same observer preroll required')
    io.require(reference.get('fixed_frame_time')==observation.get('fixed_frame_time'),
               'Same fixed frame-time setting required')
    io.require(reference.get('fps_limit')==observation.get('fps_limit')and
               reference.get('fps_limit_control_source')==observation.get('fps_limit_control_source'),
               'Same owned FPS limit and control producer required')
    io.require(reference.get('shutdown_control_source')==observation.get('shutdown_control_source'),
               'Same owned shutdown control required')
    io.require(all(reference.get(k)==observation.get(k)for k in('observer_preroll_source','frame_time_control_source')),
               'Same observation-control producers required')
