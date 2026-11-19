"""Require the exact both-history collector and unchanged observation controls.

There is no normalization to older collectors with different measurements.
Original source and typed epoch proofs are checked by the dataset loader.
"""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_label_seam_screen_v1 import same_capture as original_same_capture


def check_capture(native, expected_wrappers):
    capture = Path(__file__).parent/'current_capture_2000939'
    wrapper = io.pin(capture/'capture_readonly_pose_2000946_v33.py')
    io.require(native['reader'] == wrapper and wrapper in expected_wrappers and
        native['adapter_sources'].count(wrapper) == 1 and
        native['producer'] == io.pin(capture/'capture_readonly_pose_step_2000946_v4.py') and
        native['adapter_sources'].count(io.pin(capture/'readonly_combined_pose_phase_2000946_v6.py')) == 1 and
        all(io.pin(ref['path']) == ref for ref in native['adapter_sources']), 'Exact current both-history collector required')
    io.require(native['exact_seek'] and native['label_boundaries'] and native['fast_mode'] and
        native['observer_preroll_ticks'] == 2 and native['seek_timescale'] == .125 and
        native['fps_limit'] == 30 and native['run_sample_limit'] == 1500 and
        native['demo_prediction_control']['actual'] == 0 and native['demo_prediction_control_restored'] and
        all(w['timescale'] == .125 and w['wall_seconds'] == 4 for w in native['running_windows']),
        'Unchanged preroll, FPS, prediction and observation budgets required')


def same_capture(reference, observation):
    capture = Path(__file__).parent/'current_capture_2000939'
    expected = [io.pin(capture/'capture_readonly_pose_2000946_v33.py')]
    check_capture(reference, expected)
    check_capture(observation, expected)
    original_same_capture(reference, observation)
