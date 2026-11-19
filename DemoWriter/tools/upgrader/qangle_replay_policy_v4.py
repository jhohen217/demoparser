"""Replay only current native branches whose runtime switches are observed."""
import struct
from .interpolate_qangle_history_2000947_v1 import prediction as interpolate
from .native_qangle_blend_2000947_v1 import f32


def prediction(eye, constants):
    h = eye['history']
    if 'edge_profile' not in h:
        return dict(classification='edge_controls_not_observed')
    raw = bytes.fromhex(eye['raw_network_hex'])
    if struct.unpack_from('<I', raw, 0x40)[0] & 1:
        return dict(classification='special_rotation_branch_unmodelled')
    if h.get('qangle_branch_profile', {}).get('sha256') != '909D0BF7E80F87FDD71B1A8D756AC85365B5CA5CE49F55385381EC22759EBAD0':
        return dict(classification='concrete_qangle_branch_not_bound')
    result = interpolate(eye, constants)
    if result['classification'] != 'outside_bracketed_history':
        return result
    target = result['effective_time']
    points = h['entries']
    if points and target > points[0]['seconds'] and not h['extrapolation_enabled_raw']:
        expected = points[0]['angles']
        errors = [abs((a-b+180) % 360-180) for a, b in zip(expected, eye['selected_angles'])]
        return dict(classification='native_after_newest_hold', effective_time=target,
                    newest_tick=points[0]['tick'], predicted_angles=expected,
                    observed_angles=eye['selected_angles'], maximum_angle_error=max(errors),
                    observed_extrapolation_disabled=True)
    return dict(result, classification='outside_history_branch_unmodelled')
