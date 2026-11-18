"""Prove the long-control collector changes only its input label bound.

The named observation routines remain literally identical. Admission still
requires each process's original recipe/component/prediction/type proofs.
"""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_label_seam_screen_v1 import same_capture as original_same_capture


OLD_BOUND = "io.require(1 <= len(args.ticks) <= 64 and all(2 <= t <= 6500 for t in args.ticks), 'Bounded r22 labels required')"
NEW_BOUND = "io.require(1 <= len(args.ticks) <= 64 and all(2 <= t <= (8192 if args.control_recording else 6500) for t in args.ticks), 'Bounded r22/control labels required')"
FAMILIES = (('capture_readonly_pose_2000946_v10.py', 'capture_readonly_pose_step_2000946_v3.py'),
            ('capture_readonly_pose_2000946_v11.py', 'capture_readonly_pose_step_2000946_v4.py'))


def verify_sources(old_host, new_host, old_wrapper, new_wrapper):
    before, after = OLD_BOUND.encode(), NEW_BOUND.encode()
    io.require(old_host.count(before) == 1 and new_host == old_host.replace(before, after),
               'Only the explicit control-recording tick bound may differ')
    io.require(new_wrapper == old_wrapper.replace(b'capture_readonly_pose_step_2000946_v3',
                                                  b'capture_readonly_pose_step_2000946_v4'),
               'Only the exact verified capture-host import and dependency may differ')


def sources():
    root = Path(__file__).parent/'current_capture_2000939'
    old_wrapper, old_host = (root/n for n in FAMILIES[0])
    new_wrapper, new_host = (root/n for n in FAMILIES[1])
    refs = [io.pin(p) for p in (old_host, new_host, old_wrapper, new_wrapper)]
    verify_sources(old_host.read_bytes(), new_host.read_bytes(), old_wrapper.read_bytes(), new_wrapper.read_bytes())
    io.require(refs == [io.pin(p) for p in (old_host, new_host, old_wrapper, new_wrapper)],
               'Capture source changed during equivalence proof')
    return refs


def check_capture(native, expected_wrappers):
    sources()
    root = Path(__file__).parent/'current_capture_2000939'
    selected = [(wrapper, host) for wrapper, host in FAMILIES
                if native['reader'] == io.pin(root/wrapper)]
    io.require(len(selected) == 1 and native['reader'] in expected_wrappers
               and native['adapter_sources'].count(native['reader']) == 1,
               'Planned exact collector family required')
    wrapper, host = selected[0]
    io.require(native['producer'] == io.pin(root/host), 'Exact paired capture host required')


def same_capture(reference, observation):
    sources()
    root = Path(__file__).parent/'current_capture_2000939'
    wrappers = [io.pin(root/w) for w, _ in FAMILIES]
    normalized = []
    for native in (reference, observation):
        check_capture(native, wrappers)
        value = dict(native)
        value['reader'] = wrappers[0]
        value['producer'] = io.pin(root/FAMILIES[0][1])
        normalized.append(value)
    original_same_capture(*normalized)
