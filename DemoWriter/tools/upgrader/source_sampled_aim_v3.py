"""Evaluate original source angles at the separately observed scene sampler.

Conditioning uses original DEM angle values. Native scene angles and bone
measurements are checks, never the input values used to choose a seam group.
"""
from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_qangle_blend_2000947_v1 import quaternion, f32
from .replay_scene_rotation_history_v3 import angles, quaternion_blend
from .source_sampled_aim_2000947_v1 import angular_error, source_relative, step


def scene_angles(prediction, clock, catalog, constants):
    allowed = ('native_scene_rotation_blend', 'exact_scene_rotation_endpoint',
               'native_secondary_newest_reset_candidate')
    io.require(prediction['classification'] in allowed, 'Supported original-source scene sampling branch required')
    ticks = prediction['endpoints']
    labels = [clock[str(tick)] for tick in ticks]
    samples = [[f32(v) for v in catalog[str(label)]] for label in labels]
    if prediction['classification'] == 'native_scene_rotation_blend':
        io.require(len(samples) == 2 and 0 < prediction['alpha'] < 1,
                   'Two actual source endpoints and the native bounded fraction required')
        sampled = angles(quaternion_blend(quaternion(samples[0]), quaternion(samples[1]),
                                          prediction['alpha'], constants))
    else:
        io.require(len(samples) == 1, 'One exact original-source snapshot required')
        sampled = samples[0]
    return dict(angles=sampled, original_source_ticks=ticks, original_source_labels=labels,
        original_source_angles=samples, source_clock_added_offset=0,
        branch=prediction['branch'], native_scene_angles_used_as_input=False,
        measured_bones_used_as_input=False, native_sampler_selection_used=True)
