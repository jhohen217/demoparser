"""Compare lighting from the same roaming camera in two owned demo sessions."""

from decimal import Decimal
import re

import numpy as np

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .owned_frame_time_2000943_v1 import exchange
from .owned_window_pixels_v1 import HEIGHT, WIDTH, read_window
from .readonly_indirect_window_2000948_v1 import THRESHOLD, regional_change
from .readonly_viewmodel_window_2000948_v1 import difference, rgb


CAMERA_PATTERN = re.compile(r'(?m)^\s*spec_goto((?:\s+-?\d+\.\d+){5})\s*$')


def camera(send, read):
    reply = exchange(send, read, ['spec_pos'])
    matches = CAMERA_PATTERN.findall(reply)
    io.require(len(matches) == 1, 'One owned spectator camera readback required: ' + reply[-240:])
    return matches[0].strip().split()


def boolean(send, read, name):
    reply = exchange(send, read, [name])
    matches = re.findall(r'(?m)^\s*' + name + r'\s*=\s*(true|false|[01])\s*$', reply)
    io.require(len(matches) == 1, 'One boolean console value required for ' + name + ': ' + reply[-160:])
    return matches[0] in ('1', 'true')


def camera_delta(target, actual):
    return tuple(Decimal(t) - Decimal(a) for t, a in zip(target, actual, strict=True))


def matched_pose(target, actual):
    return all(abs(delta) <= Decimal('0.1') for delta in camera_delta(target, actual))


def place_camera(send, read, player, position):
    def move(command):
        exchange(send, read, ['spec_goto ' + ' '.join(command)])
        read(.6)
        return camera(send, read)

    yaw = Decimal(position[4])
    alternate = [*position[:4], format(yaw-20 if yaw>=0 else yaw+20, '.1f')]
    # Initialize demo camera state while in-eye, then re-enter chase. The first
    # command can apply the angles but leave position at the followed pawn.
    displaced = move(alternate)
    io.require(abs(camera_delta(alternate, displaced)[4]) <= Decimal('0.1'),
               f'Camera move witness failed: {displaced} versus {alternate}')
    exchange(send, read, [f'spec_player "{player}"', 'spec_mode 2', 'spec_mode 3'])
    read(.5)
    actual = move(position)
    io.require(matched_pose(position, actual),
               f'Requested spectator camera did not settle: {actual} versus {position}')
    return dict(target=position, actual=actual, yaw_witness=displaced)


def sample_window(process, send, read, player, restore_observer, position=None):
    """Switch camera just for the measurement and restore the followed actor."""
    names = ('spec_autodirector', 'cl_drawhud', 'r_drawviewmodel', 'r_indirectlighting')
    original = {name: boolean(send, read, name) for name in names}
    io.require(original['r_indirectlighting'], 'Normal indirect lighting required')
    position = camera(send, read) if position is None else position

    def switch(name, value):
        exchange(send, read, [name + ' ' + str(int(value))])
        io.require(boolean(send, read, name) == value, 'Owned console refused ' + name)

    def snap():
        frame = rgb(read_window(process))
        io.require(int(frame.max()) >= 32, 'Owned camera read is blank')
        return frame

    try:
        for name in names[:3]:
            switch(name, False)
        placement = place_camera(send, read, player, position)
        first, repeat = snap(), snap()
        switch('r_indirectlighting', False)
        read(.6)
        off, off_repeat = snap(), snap()
        switch('r_indirectlighting', True)
        read(.6)
        restored = snap()
        io.require(camera(send, read) == placement['actual'], 'Camera drifted during lighting reads')
    finally:
        try:
            for name, value in reversed(list(original.items())):
                if boolean(send, read, name) != value:
                    switch(name, value)
        finally:
            restored_observer = restore_observer()
    return placement, (first, repeat, off, off_repeat, restored), restored_observer


def stable_pixels(images):
    first, repeat, off, off_repeat, restored = images
    io.require(first.shape == (HEIGHT, WIDTH, 3), 'Expected a full-size RGB sample')
    mask = ((difference(first, repeat) <= THRESHOLD) & (difference(first, restored) <= THRESHOLD)
            & (difference(off, off_repeat) <= THRESHOLD))
    mask[:70] = False
    mask[-50:] = False
    mask[:, :60] = False
    mask[:, -60:] = False
    return mask


def shared_edges(a, b, mask):
    """Report pixel registration evidence from high contrast grayscale edges."""
    def edges(image):
        gray = image.astype(np.int16).sum(axis=2)
        horizontal = np.abs(gray[:, 1:] - gray[:, :-1]) >= 96
        vertical = np.abs(gray[1:] - gray[:-1]) >= 96
        return (horizontal & mask[:, 1:] & mask[:, :-1],
                vertical & mask[1:] & mask[:-1])

    left, right = edges(a), edges(b)
    overlap = sum(int((x & y).sum()) for x, y in zip(left, right, strict=True))
    combined = sum(int((x | y).sum()) for x, y in zip(left, right, strict=True))
    return dict(shared=overlap, union=combined, overlap=overlap/combined if combined else None)


def compare(candidate, genuine):
    mask = stable_pixels(candidate) & stable_pixels(genuine)
    a, b = candidate[0], genuine[0]
    dark_a, dark_b = candidate[2], genuine[2]
    delta = difference(a, b)
    near_black_a = a.max(axis=2) < THRESHOLD
    near_black_b = b.max(axis=2) < THRESHOLD
    strongly_visible_a = a.max(axis=2) >= 32
    strongly_visible_b = b.max(axis=2) >= 32
    a_black_only = mask & near_black_a & strongly_visible_b
    b_black_only = mask & near_black_b & strongly_visible_a
    a_response = difference(a, dark_a) > THRESHOLD
    b_response = difference(b, dark_b) > THRESHOLD
    tiles = []
    for top in range(80, HEIGHT-80, 80):
        for left in range(80, WIDTH-80, 80):
            tile = np.s_[top:top+80, left:left+80]
            tiles.append(dict(x=left, y=top, stable=int(mask[tile].sum()),
                              candidate_only_black=int(a_black_only[tile].sum()),
                              genuine_only_black=int(b_black_only[tile].sum())))
    return dict(stable_pixels=int(mask.sum()), enabled_equal_within_8=int((mask & (delta <= THRESHOLD)).sum()),
                structural_edges=shared_edges(a, b, mask),
                enabled_pair=regional_change(a, b, mask),
                candidate_indirect=regional_change(a, dark_a, mask),
                genuine_indirect=regional_change(b, dark_b, mask),
                both_respond_to_indirect=int((mask & a_response & b_response).sum()),
                candidate_only_black=int(a_black_only.sum()), genuine_only_black=int(b_black_only.sum()),
                darkest_candidate_tiles=sorted(tiles, key=lambda row: -row['candidate_only_black'])[:8],
                darkest_genuine_tiles=sorted(tiles, key=lambda row: -row['genuine_only_black'])[:8])
