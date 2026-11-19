"""Separate primary interpolation from the native secondary newest reset.

The last selector has two writers. A reset applies a history snapshot directly
without rewriting the interpolation cache. It is not an extra history index.
The actual reset call is not observed by this read-only model.
"""
import struct

from .replay_scene_rotation_history_v1 import replay as interpolate, angles
from .current_capture_2000938 import destination_dockcase_v1 as io


def replay(scene, argument, constants):
    raw = bytes.fromhex(scene['header_hex'])
    selector = raw[0x12] & 7
    if selector & 4:
        selector -= 8
    io.require(scene['selector_raw'] == raw[0x12] and scene['selector_signed'] == selector and
               scene['selector_from_original_paired_header'] and
               scene['reset_profile']['sha256'] == '8DABB7E7154E65417F4CF866C872A724E41D8539B25F06E6011B0E133BE9F5F3',
               'Original paired selector and bound native reset path required')
    histories = scene['histories']
    io.require([h['mode'] for h in histories] == list(range(2 if raw[0x10] & 0x20 else 1)),
               'Every actual allocated scene history required')
    if selector == -1:
        io.require(argument['phase'] == 0, 'Primary interpolation must have its actual phase0 time')
        result = interpolate(histories[0], argument, constants)
        return dict(result, branch='primary_interpolation', interpolator_cache_should_match=True,
                    selector_source='actual_paired_header', reset_call_observed=False)
    if selector == 1:
        if len(histories) != 2 or not histories[1]['entries']:
            return dict(classification='secondary_reset_without_history_unmodelled', selector_signed=selector)
        newest = histories[1]['entries'][0]
        value = bytes.fromhex(newest['value_hex'])
        io.require(len(value) == 96, 'Whole actual newest secondary snapshot required')
        if value[0x54] != 0 or struct.unpack_from('<I', value, 0x48)[0] != 0xffffffff:
            return dict(classification='secondary_parent_or_epoch_unmodelled', selector_signed=selector)
        q = list(struct.unpack_from('<4f', value, 0x10))
        return dict(classification='native_secondary_newest_reset_candidate', branch='secondary_newest_reset',
            selector_signed=selector, source_context=1, endpoints=[newest['tick']],
            predicted_hex=value[0x10:0x20].hex(), predicted_quaternion=q, predicted_angles=angles(q),
            source_snapshot_tick=newest['tick'], requested_time_not_used_for_reset=True,
            interpolator_cache_should_match=False, selector_source='actual_paired_header',
            reset_call_observed=False, setter_hysteresis_replayed=False, full_transform_replayed=False)
    return dict(classification='scene_selector_ambiguous_or_unmodelled', selector_signed=selector,
                all_original_histories_retained=True)
