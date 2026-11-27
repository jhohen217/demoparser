"""Demo upgrader entry point; incomplete and diagnostic paths refuse qualification.

    python tools/upgrader/upgrade_demo.py <old.dem> --out <fresh dir> [--through STAGE]

Airtight contract (UPGRADER_DESIGN.md, goal U):
* the source is checked against SUPPORTED before anything is written; anything else is refused with the reason;
* every stage is a subprocess of a pinned tool; its argv, exit code, input/output sha256 and derived values go into
  one receipt (<out>/upgrade-receipt.json), rewritten after every stage;
* a stage that is not built yet, or that needs a native CS2 run this invocation is not authorized to make, stops the
  run with status 'stopped' and the exact stage name - never a partial file presented as a result;
* the legacy default route uses Dockcase scratch and retains its original target contract;
* --v1 runs the standalone one-command v1 upgrader (14055/10231 -> native 2000950+) with zero per-demo plans.
* --weapon-timing composes the checked conversion base and source weapon timing on Dockcase.
* --current-body-chain PLAN rebuilds the native-tested body publication from checked timing.
* --r22-weapon-presentation PLAN rebuilds r22 through first-person weapon presentation and verifies native evidence.
* --restore-movement-render-gate applies the recorded movement render gate to a converted receiver.
* --restore-settled-draw-carry rebuilds a supported stock knife to AK third-person handoff.
* --restore-weapon-bodygroups publishes calibrated choices for existing weapon creates, including legacy guns and economy knives.
* --restore-legacy-agent-models binds converted pawns to their shipped agent models.
* --audit-weapon-hud checks native first-person weapon meshes against a fixed sample plan.
* --audit-plant-attachments checks repeated native C4 holds for attachment regressions.
* --weapon-presentation PLAN rebuilds the checked draw and complete weapon mesh inventory and verifies native evidence.
* --dockcase-source-preflight writes source-preparation scratch on D: and does not promote a demo.
* --dockcase-source-movement-edges reports recorded movement-edge evidence without synthesizing input.
* --dockcase-known-usercmd-window extracts known source command fields for investigation, not native execution.
* --dockcase-source-motion-gate checks an independently audited window without declaring conversion complete.
* --dockcase-damage-event-gate-generation checks source event projections and lifecycle without qualification.
* --dockcase-source-motion-composite extracts original motion from contiguous prepared runtimes without a donor.
* --dockcase-source-motion-overlap extracts source motion from checked nested overlapping windows.
* --dockcase-source-preflight-2000942 and --dockcase-current-base-2000942 expose the installed-build
  diagnostic stages; neither is a completed or qualified demo conversion.
"""
from __future__ import annotations

# Current route is independent of the historical script-only import namespace.
# Dispatch before importing legacy survey/executor modules, including for --help.
if __name__ == '__main__':
    import sys as _current_sys
    _public_routes = ('--v1', '--external-upgrader', '--weapon-timing', '--current-body-chain',
                      '--restore-movement-render-gate', '--restore-settled-draw-carry',
                      '--restore-weapon-bodygroups', '--restore-legacy-agent-models', '--audit-weapon-hud',
                      '--audit-plant-attachments',
                      '--weapon-presentation', '--r22-weapon-presentation')
    _chosen = [arg for arg in _current_sys.argv[1:] if arg in _public_routes]
    if _chosen:
        from pathlib import Path as _external_path
        if len(_chosen) != 1 or any(
                x.startswith('--dockcase-') or x == '--current-closed-products' for x in _current_sys.argv[1:]):
            raise SystemExit('Choose exactly one conversion route')
        _external_root = _external_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_external_root))
        _current_sys.path.insert(0, str(_external_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            for _deps_root in (_external_root.parent, _external_root):
                _external_deps = _deps_root / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
                if _external_deps.is_dir():
                    _current_sys.path.insert(0, str(_external_deps))
        if _chosen[0] == '--v1':
            from tools.upgrader.upgrade_v1 import main as _public_main
        elif _chosen[0] == '--weapon-timing':
            from tools.upgrader.upgrade_weapon_timing_v1 import main as _public_main
        elif _chosen[0] == '--current-body-chain':
            from tools.upgrader.replay_current_body_chain_v1 import main as _public_main
        elif _chosen[0] == '--r22-weapon-presentation':
            from tools.upgrader.replay_r22_weapon_presentation_v1 import main as _public_main
        elif _chosen[0] == '--restore-movement-render-gate':
            from tools.upgrader.restore_movement_render_gate_v1 import main as _public_main
        elif _chosen[0] == '--restore-settled-draw-carry':
            from tools.upgrader.restore_settled_draw_carry_v1 import main as _public_main
        elif _chosen[0] == '--restore-weapon-bodygroups':
            from tools.upgrader.restore_weapon_bodygroups_v1 import main as _public_main
        elif _chosen[0] == '--restore-legacy-agent-models':
            from tools.upgrader.repair_legacy_agent_creates_v1 import main as _public_main
        elif _chosen[0] == '--audit-weapon-hud':
            from tools.upgrader.audit_weapon_hud_regression_v1 import main as _public_main
        elif _chosen[0] == '--audit-plant-attachments':
            from tools.upgrader.audit_plant_attachments_v1 import main as _public_main
        elif _chosen[0] == '--weapon-presentation':
            from tools.upgrader.replay_weapon_presentation_v1 import main as _public_main
        else:
            from tools.upgrader.external_cs2_upgrader_v1 import main as _public_main
        _external_args = _current_sys.argv[1:]
        if _chosen[0] not in ('--current-body-chain', '--weapon-presentation', '--r22-weapon-presentation'):
            _external_args.remove(_chosen[0])
        raise SystemExit(_public_main(_external_args))
    _motion_routes = ('--dockcase-source-motion-composite', '--dockcase-source-motion-overlap')
    if sum(_current_sys.argv[1:].count(route) for route in _motion_routes) > 1:
        raise SystemExit('Choose exactly one source motion route')
    if '--dockcase-source-motion-overlap' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        _current_sys.argv.remove('--dockcase-source-motion-overlap')
        from tools.upgrader.build_source_motion_reference_direct_v7 import main as _source_motion_overlap_main
        raise SystemExit(_source_motion_overlap_main())
    if '--dockcase-source-motion-composite' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        if _current_sys.argv[1:].count('--dockcase-source-motion-composite') != 1:
            raise SystemExit('Choose the source motion composite route only once')
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        _current_sys.argv.remove('--dockcase-source-motion-composite')
        from tools.upgrader.build_source_motion_reference_direct_v3 import main as _source_motion_composite_main
        raise SystemExit(_source_motion_composite_main())
    if '--dockcase-source-motion-gate' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        if _current_sys.argv[1:].count('--dockcase-source-motion-gate') != 1:
            raise SystemExit('Choose the source motion gate route only once')
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        _current_sys.argv.remove('--dockcase-source-motion-gate')
        from tools.upgrader.qualify_source_motion_window_v1 import main as _source_motion_gate_main
        raise SystemExit(_source_motion_gate_main())
    if '--dockcase-known-usercmd-window' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        if _current_sys.argv[1:].count('--dockcase-known-usercmd-window') != 1:
            raise SystemExit('Choose the known usercmd window route only once')
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        _current_sys.argv.remove('--dockcase-known-usercmd-window')
        from tools.upgrader.build_source_known_usercmd_window_v1 import main as _known_usercmd_main
        raise SystemExit(_known_usercmd_main())
    if '--dockcase-source-movement-edges' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        if _current_sys.argv[1:].count('--dockcase-source-movement-edges') != 1:
            raise SystemExit('Choose the source movement edge route only once')
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        _current_sys.argv.remove('--dockcase-source-movement-edges')
        from tools.upgrader.source_movement_edge_census_v1 import main as _source_movement_edges_main
        raise SystemExit(_source_movement_edges_main())
    if '--dockcase-hazard-boundary' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        if _current_sys.argv[1:].count('--dockcase-hazard-boundary') != 1:
            raise SystemExit('Choose the hazard boundary route only once')
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-hazard-boundary')
        from tools.upgrader.recorded_hazard_boundary_v1 import main as _hazard_boundary_main
        raise SystemExit(_hazard_boundary_main())
    _damage_routes = ('--dockcase-damage-event-gate-strict-owned', '--dockcase-damage-event-gate', '--dockcase-damage-event-gate-generation')
    if sum(_current_sys.argv[1:].count(route) for route in _damage_routes) > 1:
        raise SystemExit('Choose exactly one damage event gate route')
    if '--dockcase-damage-event-gate-generation' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        _current_sys.argv.remove('--dockcase-damage-event-gate-generation')
        from tools.upgrader.replay_damage_event_gate_v4 import main as _generation_damage_event_gate_main
        raise SystemExit(_generation_damage_event_gate_main())
    if '--dockcase-damage-event-gate-strict-owned' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        if sum(_current_sys.argv[1:].count(route) for route in _damage_routes) != 1:
            raise SystemExit('Choose exactly one damage event gate route')
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-damage-event-gate-strict-owned')
        from tools.upgrader.replay_damage_event_strict_v2 import main as _strict_damage_event_gate_main
        raise SystemExit(_strict_damage_event_gate_main())
    if '--dockcase-damage-event-gate' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        if _current_sys.argv[1:].count('--dockcase-damage-event-gate') != 1:
            raise SystemExit('Choose the damage event gate route only once')
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-damage-event-gate')
        from tools.upgrader.replay_damage_event_gate_v1 import main as _damage_event_gate_main
        raise SystemExit(_damage_event_gate_main())
    if '--dockcase-source-command-intents' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        if _current_sys.argv[1:].count('--dockcase-source-command-intents') != 1:
            raise SystemExit('Choose the source command intents route only once')
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        _current_sys.argv.remove('--dockcase-source-command-intents')
        from tools.upgrader.extract_dockcase_source_command_intents_v1 import main as _source_command_intents_main
        raise SystemExit(_source_command_intents_main())
    if '--dockcase-additive-exact-exit-graft' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        _current_sys.argv.remove('--dockcase-additive-exact-exit-graft')
        from tools.upgrader.current_capture_2000938.apply_consecutive_additive_exact_exit_graft_v1 import main as _additive_exact_graft_main
        raise SystemExit(_additive_exact_graft_main())
    if '--dockcase-additive-slot-plan' in _current_sys.argv[1:] or '--dockcase-additive-slot-audit' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _routes = ('--dockcase-additive-slot-plan', '--dockcase-additive-slot-audit')
        if sum(_current_sys.argv[1:].count(route) for route in _routes) != 1:
            raise SystemExit('Choose exactly one additive slot plan or audit route')
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        if _routes[0] in _current_sys.argv[1:]:
            _current_sys.argv.remove(_routes[0])
            from tools.upgrader.current_capture_2000939.plan_consecutive_additive_roster_slots_v1 import main as _additive_slot_plan_main
            raise SystemExit(_additive_slot_plan_main())
        _current_sys.argv.remove(_routes[1])
        from tools.upgrader.current_capture_2000939.audit_consecutive_additive_roster_slots_v1 import main as _additive_slot_audit_main
        raise SystemExit(_additive_slot_audit_main())
    if '--dockcase-consecutive-slot-audit' in _current_sys.argv[1:] or '--dockcase-consecutive-window-graft' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _routes = ('--dockcase-consecutive-slot-audit', '--dockcase-consecutive-window-graft')
        if sum(_current_sys.argv[1:].count(route) for route in _routes) != 1:
            raise SystemExit('Choose exactly one consecutive-window audit or graft route')
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        if _routes[0] in _current_sys.argv[1:]:
            _current_sys.argv.remove(_routes[0])
            from tools.upgrader.current_capture_2000939.audit_consecutive_fixed_roster_slots_v1 import main as _consecutive_slot_audit_main
            raise SystemExit(_consecutive_slot_audit_main())
        _current_sys.argv.remove(_routes[1])
        from tools.upgrader.current_capture_2000938.apply_consecutive_fixed_roster_graft_v2 import main as _consecutive_graft_main
        raise SystemExit(_consecutive_graft_main())
    if '--dockcase-consecutive-slot-plan' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        _current_sys.argv.remove('--dockcase-consecutive-slot-plan')
        from tools.upgrader.current_capture_2000939.plan_consecutive_fixed_roster_slots_v3 import main as _consecutive_slot_plan_main
        raise SystemExit(_consecutive_slot_plan_main())
    if '--dockcase-source-motion-master' in _current_sys.argv[1:] or '--dockcase-feedback-roster' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _routes = ('--dockcase-source-motion-master', '--dockcase-feedback-roster')
        if sum(_current_sys.argv[1:].count(route) for route in _routes) != 1:
            raise SystemExit('Choose exactly one source-motion or feedback-roster route')
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        if _routes[0] in _current_sys.argv[1:]:
            _current_sys.argv.remove(_routes[0])
            from tools.upgrader.build_source_motion_command_master_v1 import main as _source_motion_master_main
            raise SystemExit(_source_motion_master_main())
        _current_sys.argv.remove(_routes[1])
        from tools.upgrader.build_feedback_roster_source_only_v4 import main as _feedback_roster_main
        raise SystemExit(_feedback_roster_main())
    if '--dockcase-motion-reference' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        _current_sys.argv.remove('--dockcase-motion-reference')
        from tools.upgrader.build_source_motion_reference_v1 import main as _dockcase_motion_reference_main
        raise SystemExit(_dockcase_motion_reference_main())
    if '--dockcase-motion-grid' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _root = _current_path(__file__).resolve().parents[2]
        _current_sys.path.insert(0, str(_root))
        _current_sys.path.insert(0, str(_root / 'tools'))
        if _current_sys.version_info[:2] == (3, 12):
            _deps = _root.parent / '.scratch' / 'demo-upgrader' / 'python-deps-py312-v1'
            if _deps.is_dir():
                _current_sys.path.insert(0, str(_deps))
        _current_sys.argv.remove('--dockcase-motion-grid')
        from tools.upgrader.build_recorded_motion_grid_v1 import main as _dockcase_motion_grid_main
        raise SystemExit(_dockcase_motion_grid_main())
    if '--dockcase-motion-gate' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-motion-gate')
        from tools.upgrader.assess_recorded_motion_v1 import main as _dockcase_motion_main
        raise SystemExit(_dockcase_motion_main())
    if '--dockcase-exact-window-graft' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-exact-window-graft')
        from tools.upgrader.dockcase_exact_window_graft_v1 import main as _dockcase_exact_graft_main
        raise SystemExit(_dockcase_exact_graft_main())
    if '--dockcase-window-pipeline' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-window-pipeline')
        from tools.upgrader.dockcase_window_pipeline_v1 import main as _dockcase_pipeline_main
        raise SystemExit(_dockcase_pipeline_main())
    _base_routes = ('--dockcase-source-preflight', '--dockcase-current-base',
                    '--dockcase-source-preflight-2000942', '--dockcase-current-base-2000942')
    if any(route in _current_sys.argv[1:] for route in _base_routes):
        if sum(_current_sys.argv[1:].count(route) for route in _base_routes) != 1:
            raise SystemExit('Choose exactly one source preflight or partial-base route')
    if '--dockcase-source-preflight-2000942' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-source-preflight-2000942')
        from tools.upgrader.dockcase_source_preflight_2000942_v1 import main as _dockcase_current_preflight_main
        raise SystemExit(_dockcase_current_preflight_main())
    if '--dockcase-current-base-2000942' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-current-base-2000942')
        from tools.upgrader.dockcase_current_base_2000942_v3 import main as _dockcase_current_base_main
        raise SystemExit(_dockcase_current_base_main())
    if '--dockcase-source-preflight' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-source-preflight')
        from tools.upgrader.dockcase_source_preflight_v1 import main as _dockcase_main
        raise SystemExit(_dockcase_main())
    if '--dockcase-current-base' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-current-base')
        from tools.upgrader.dockcase_current_base_v1 import main as _dockcase_base_main
        raise SystemExit(_dockcase_base_main())
    if '--dockcase-window-preparation' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-window-preparation')
        from tools.upgrader.dockcase_window_preparation_v1 import main as _dockcase_window_main
        raise SystemExit(_dockcase_window_main())
    if '--dockcase-window-graft' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-window-graft')
        from tools.upgrader.dockcase_window_graft_v1 import main as _dockcase_graft_main
        raise SystemExit(_dockcase_graft_main())
    if '--dockcase-weapon-state-window' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-weapon-state-window')
        from tools.upgrader.dockcase_weapon_state_window_v1 import main as _dockcase_weapon_main
        raise SystemExit(_dockcase_weapon_main())
    if '--dockcase-follower-window' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--dockcase-follower-window')
        from tools.upgrader.dockcase_follower_window_v1 import main as _dockcase_follower_main
        raise SystemExit(_dockcase_follower_main())
    if '--portable-window-pipeline' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--portable-window-pipeline')
        from tools.upgrader.portable_window_pipeline_v1 import main as _portable_pipeline_main
        raise SystemExit(_portable_pipeline_main())
    if '--portable-follower-window' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--portable-follower-window')
        from tools.upgrader.portable_follower_window_v1 import main as _portable_follower_main
        raise SystemExit(_portable_follower_main())
    if '--portable-weapon-state-window' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--portable-weapon-state-window')
        from tools.upgrader.portable_weapon_state_window_v1 import main as _portable_weapon_main
        raise SystemExit(_portable_weapon_main())
    if '--portable-window-graft' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--portable-window-graft')
        from tools.upgrader.portable_window_graft_v1 import main as _portable_graft_main
        raise SystemExit(_portable_graft_main())
    if '--portable-window-preparation' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--portable-window-preparation')
        from tools.upgrader.portable_window_preparation_v1 import main as _portable_window_main
        raise SystemExit(_portable_window_main())
    if '--portable-current-base' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--portable-current-base')
        from tools.upgrader.portable_current_base_v1 import main as _portable_base_main
        raise SystemExit(_portable_base_main())
    if '--portable-source-preflight' in _current_sys.argv[1:]:
        from pathlib import Path as _current_path
        _current_sys.path.insert(0, str(_current_path(__file__).resolve().parents[2]))
        _current_sys.argv.remove('--portable-source-preflight')
        from tools.upgrader.portable_source_preflight_v1 import main as _portable_main
        raise SystemExit(_portable_main())
    if '--current-closed-products' in _current_sys.argv[1:]:
        from tools.upgrader.upgrade_demo_current_v11 import main as _current_main
        _current_args=_current_sys.argv[1:]
        _current_args.remove('--current-closed-products')
        raise SystemExit(_current_main(_current_args))

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path
from survey_migrated_v1 import serverinfo, WRITER as SURVEY_WRITER, EVENTS as SURVEY_EVENTS
from stage_receipts_v1 import ReceiptConflict, StageReceiptLedger

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
PY = sys.executable

# Proven source scope. Extend only with an end-to-end proof (offline gates + native validation) for the new entry.
SUPPORTED = {
    # (network protocol, map, source header build): admitted conversion family
    (14055, 'de_nuke', 10231): 'shared r19/r22 source tuple; r19 is the native reference, while r22 remains partial and unqualified (UPGRADER_DESIGN.md)',
}
TARGET_PROTOCOL_NOTE = 'installed CS2 1.41.8.8 / 2000924, network protocol 14188'

STAGES = ['survey', 'scope', 'source_packet_index', 'shared_inputs', 'stage0', 'base_chain', 'window_plan', 'detach_plan',
          'native_captures', 'grafts', 'presentation', 'map_model_rules', 'detach_apply',
          'offline_validation', 'native_validation']


def sha(path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest().upper()


def preflight_capture_request(request_path: Path, request_sha256: str, demo: Path,
                              source_sha256: str) -> dict:
    """Validate the complete closed-capture manifest before creating output."""
    # v4 keeps v3's legacy path and adds independently rederived v6
    # source-neutral gap qualification for the typed downstream chain.
    from tools.upgrader.capture_stage_integration_v4 import preflight_capture_stage_request

    source_ref = {'path': str(Path(demo).resolve()), 'sha256': source_sha256.upper()}
    return preflight_capture_stage_request(request_path, request_sha256, source_ref)


def run_capture_stage(receipt, request_path: Path, request_sha256: str, output_path: Path):
    consumer = HERE / 'capture_stage_integration_v4.py'
    argv = [PY, '-X', 'utf8', '-m', 'tools.upgrader.capture_stage_integration_v4',
            '--request', request_path, '--request-sha256', request_sha256,
            '--expected-source', receipt.doc['source']['path'],
            '--expected-source-sha256', receipt.doc['source']['sha256'],
            '--out', output_path, '--reuse']
    return receipt.stage('native_captures', argv, [output_path], derived={
        'capture_receipts_consumed': True, 'native_launch_performed': False,
        'capture_consumer': str(consumer.resolve()),
        'capture_consumer_sha256': sha(consumer),
        'global_admission': False, 'acceptance': False}, cwd=ROOT,
        extra_inputs=[consumer])


def require_recipe_scratch(out: Path) -> None:
    """Enforce the physical Dockcase scratch root before output creation."""
    from tools.upgrader.recipe_scratch_path_dockcase_v1 import root as scratch_root
    scratch_path = Path(os.path.abspath(scratch_root()))
    absolute = Path(os.path.abspath(out))
    try:
        relative = absolute.relative_to(scratch_path)
    except ValueError as exc:
        raise SystemExit('--out must be inside D:/demoparser/.scratch/demo-upgrader') from exc
    if not relative.parts:
        raise SystemExit('--out must be a directory below the Dockcase scratch root')
    for ancestor in (absolute, *absolute.parents):
        if ancestor.exists():
            info = ancestor.lstat()
            attrs = getattr(info, 'st_file_attributes', 0)
            if stat.S_ISLNK(info.st_mode) or attrs & 0x400:
                raise SystemExit(f'refusing graft output through symlink/junction: {ancestor}')
    scratch = scratch_path.resolve(strict=True)
    candidate = absolute.resolve()
    try:
        candidate.relative_to(scratch)
    except ValueError as exc:
        raise SystemExit('--out must be inside D:/demoparser/.scratch/demo-upgrader') from exc
    if candidate.drive.upper() != 'D:' or scratch.drive.upper() != 'D:':
        raise SystemExit('--out requires a D: output directory')


def run_recipe_chain(receipt, survey: Path, window_plan: Path, base_manifest: Path,
                     capture_request: Path, capture_request_sha: str,
                     capture_stage_receipt: Path, output_dir: Path):
    planner = HERE / 'plan_capture_recipe_chain_dockcase_v1.py'
    planner_report = output_dir / 'recipe-chain-plan' / 'plan-report.json'
    chain_request = output_dir / 'recipe-chain-plan' / 'capture-recipe-chain-request.json'
    planner_argv = [PY, '-X', 'utf8', '-m', 'tools.upgrader.plan_capture_recipe_chain_dockcase_v1',
                    '--survey', survey, '--window-plan', window_plan,
                    '--base-manifest', base_manifest,
                    '--capture-request', capture_request,
                    '--capture-request-sha256', capture_request_sha,
                    '--capture-receipt', capture_stage_receipt,
                    '--capture-receipt-sha256', sha(capture_stage_receipt),
                    '--out-dir', chain_request.parent]
    receipt.stage('recipe_chain_plan', planner_argv, [chain_request, planner_report], cwd=ROOT,
                  extra_inputs=[planner])
    planner_doc = json.loads(planner_report.read_text(encoding='utf-8-sig'))
    if planner_doc.get('recipe_executor_v6_compatible') is not True:
        receipt.stop('stopped', 'grafts',
                     'the source-derived plan assigns a disjoint application boundary that executor v6 cannot express; '
                     'no recipe transform was run')
    executor = HERE / 'execute_capture_recipe_chain_dockcase_v1.py'
    chain_receipt = output_dir / 'recipe-chain-execution' / 'chain-receipt.json'
    run_argv = [PY, '-X', 'utf8', '-m', 'tools.upgrader.execute_capture_recipe_chain_dockcase_v1',
                '--request', chain_request, '--request-sha256', sha(chain_request),
                '--out-dir', chain_receipt.parent]
    graft_entry = receipt.stage('grafts', run_argv, [chain_receipt], cwd=ROOT,
                                extra_inputs=[executor])
    try:
        candidate = json.loads(chain_receipt.read_text(encoding='utf-8-sig'))['candidate_output']
        candidate_path = Path(candidate['path'])
        candidate_hash = candidate['sha256']
        if (not isinstance(candidate_hash, str) or len(candidate_hash) != 64 or
                any(c not in '0123456789abcdefABCDEF' for c in candidate_hash) or
                not candidate_path.is_absolute() or not candidate_path.is_file() or
                sha(candidate_path) != candidate_hash.upper()):
            raise ValueError('recipe candidate hash does not match its receipt')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        receipt.stop('failed', 'graft_probe_binding', f'invalid graft candidate: {exc}')
    probe_tool = HERE / 'validate_light_probe_binding_v1.py'
    probe_report = chain_receipt.parent / 'probe-binding-report.json'
    receipt.stage('graft_probe_binding', [PY, '-X', 'utf8', probe_tool, candidate_path,
                                         '--sha256', candidate_hash, '--out', probe_report],
                  [probe_report], cwd=ROOT, extra_inputs=[probe_tool],
                  derived={'structural_only': True, 'renderer_lighting_qualified': False})
    return graft_entry


def missing_stage0_inputs(argv):
    """Report missing historical stage-zero references before launching tools."""
    if len(argv) < 6:
        raise ValueError('Malformed stage-zero recipe')
    inputs = [argv[0], argv[1], argv[2], argv[3], argv[4]]
    for flag in ('--vrf-cli', '--restore-baseline', '--restore-models', '--restore-pose'):
        if argv.count(flag) != 1 or argv.index(flag) + 1 >= len(argv):
            raise ValueError('Malformed stage-zero tool argument: ' + flag)
        inputs.append(argv[argv.index(flag) + 1])
    return [str(path) for path in inputs if not Path(path).is_file()]


class Receipt:
    def __init__(self, out: Path, demo: Path, *, resume: bool = False):
        self.path = out / 'upgrade-receipt.json'
        source = {'path': str(demo), 'sha256': sha(demo)}
        self.ledger = StageReceiptLedger(self.path, resume=resume)
        if resume:
            self.doc = self.ledger.doc
            if self.doc.get('source') != source or self.doc.get('target') != TARGET_PROTOCOL_NOTE:
                raise ReceiptConflict('resume source or target identity differs from the existing receipt')
        else:
            self.doc = {'schema': 'demo-upgrade-receipt.v2', 'resume_format': 'stage-chain-v1',
                        'source': source, 'target': TARGET_PROTOCOL_NOTE, 'status': 'running',
                        'stages': [], 'acceptance': False}
            self.ledger.doc = self.doc
            self.save()

    def save(self):
        self.path.write_text(json.dumps(self.doc, indent=1) + '\n', encoding='utf-8')

    def stage(self, name, argv=None, outputs=(), derived=None, cwd=None, extra_inputs=()):
        entry = {'stage': name, 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
        outputs = [Path(o) for o in outputs]
        output_paths = {path.resolve() for path in outputs}
        base = Path(cwd) if cwd else Path.cwd()
        argv_values = None if argv is None else [str(a) for a in argv]
        inputs = {}
        if argv is not None:
            for value in argv_values:
                candidate = Path(value)
                if not candidate.is_absolute():
                    candidate = base / candidate
                if candidate.resolve() in output_paths:
                    continue
                try:
                    is_file = candidate.is_file()
                except OSError:
                    is_file = False  # an argv value may be code or a long non-path token
                if is_file:
                    inputs[candidate.resolve()] = sha(candidate)
            for value in extra_inputs:
                candidate = Path(value).resolve(strict=True)
                inputs[candidate] = sha(candidate)
            entry['inputs_before'] = inputs
        if self.ledger.resume:
            try:
                reused = self.ledger.reuse(name, argv_values, base if argv is not None else None,
                                           outputs, inputs)
            except ReceiptConflict as exc:
                self.stop('failed', name, str(exc))
            if reused is not None:
                print(f'[reused] {name}', flush=True)
                return reused
        if argv is not None:
            p = subprocess.run(argv_values, capture_output=True, text=True, cwd=cwd)
            entry.update(argv=argv_values, returncode=p.returncode, stdout_tail=p.stdout[-800:], stderr_tail=p.stderr[-800:])
            changed = [str(path) for path, digest in inputs.items() if not path.is_file() or sha(path) != digest]
            if changed:
                self.ledger.commit(entry, argv_values, base, outputs, inputs)
                self.stop('failed', name, f'pinned invocation input changed during stage: {changed}')
            if p.returncode:
                self.ledger.commit(entry, argv_values, base, outputs, inputs)
                self.stop('failed', name, (p.stderr or p.stdout)[-400:])
        missing = [str(o) for o in outputs if not Path(o).exists()]
        if missing:
            self.ledger.commit(entry, argv_values, base if argv is not None else None, outputs, inputs)
            self.stop('failed', name, f'missing outputs {missing}')
        if derived:
            entry['derived'] = derived
        self.ledger.commit(entry, argv_values, base if argv is not None else None, outputs, inputs)
        print(f'[ok] {name}', flush=True)
        return entry

    def stop(self, status, stage, reason):
        self.doc.update(status=status, stopped_at=stage, reason=reason)
        self.save()
        print(json.dumps({'status': status, 'stage': stage, 'reason': reason}))
        sys.exit(0 if status == 'stopped' else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('demo', type=Path)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--through', choices=STAGES, default=STAGES[-1], help='stop cleanly after this stage')
    ap.add_argument('--resume', action='store_true', help='resume an existing output only when its receipt chain and files still match')
    ap.add_argument('--capture-stage-request', type=Path,
                    help='hash-pinned manifest of already-closed native capture windows to consume')
    ap.add_argument('--capture-stage-request-sha256',
                    help='required SHA256 for --capture-stage-request')
    a = ap.parse_args()
    if (a.capture_stage_request is None) != (a.capture_stage_request_sha256 is None):
        ap.error('--capture-stage-request and --capture-stage-request-sha256 must be supplied together')
    demo, out = a.demo.resolve(), Path(os.path.abspath(a.out))
    require_recipe_scratch(out)
    # Version/scope admission is read-only. Refused inputs never create an output
    # directory or receipt, and therefore cannot look like partially converted demos.
    info = serverinfo(demo)
    key = (info['protocol'], info['map_name'], info['source_build_num'])
    if key not in SUPPORTED or info['header_patch_version'] != info['protocol']:
        print(json.dumps({'status': 'refused', 'stage': 'scope', 'source': info,
                          'reason': f'source {key} is outside the proven scope {sorted(SUPPORTED)}'}))
        raise SystemExit(1)
    if a.capture_stage_request is not None:
        try:
            capture_preflight = preflight_capture_request(
                a.capture_stage_request, a.capture_stage_request_sha256, demo, sha(demo))
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            raise SystemExit(f'refusing capture-stage request: {exc}')
    else:
        capture_preflight = None
    if a.resume:
        if not out.is_dir():
            raise SystemExit(f'refusing --resume: output directory does not exist: {out}')
    else:
        out.mkdir(parents=True, exist_ok=False)
    try:
        r = Receipt(out, demo, resume=a.resume)
    except (ReceiptConflict, OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f'refusing resume: {exc}')
    preflight = {'values': info, 'reader': str(SURVEY_WRITER),
                 'reader_sha256': sha(SURVEY_WRITER),
                 'event_reader': str(SURVEY_EVENTS), 'event_reader_sha256': sha(SURVEY_EVENTS),
                 'survey_source_sha256': sha(HERE / 'survey.py'),
                 'survey_adapter_sha256': sha(HERE / 'survey_migrated_v1.py')}
    if a.resume:
        if r.doc.get('source_preflight') != preflight:
            raise SystemExit('refusing resume: source preflight or survey tool pins changed')
        r.doc['status'] = 'running'
        r.doc.pop('stopped_at', None)
        r.doc.pop('reason', None)
        r.save()
    else:
        r.doc['source_preflight'] = preflight
        r.save()

    survey = out / 'survey.json'
    r.stage('survey', [PY, '-X', 'utf8', HERE / 'survey_migrated_v1.py', demo, '--out', survey], [survey],
            extra_inputs=[HERE / 'survey.py', SURVEY_WRITER, SURVEY_EVENTS])
    s = json.loads(survey.read_text(encoding='utf-8'))
    if any(s.get(field) != value for field, value in info.items()):
        r.stop('failed', 'scope', 'survey differs from the read-only source preflight')
    r.stage('scope', derived={'source': list(key), 'supported_because': SUPPORTED[key]})
    if a.through in ('survey', 'scope'):
        r.stop('stopped', a.through, f'requested --through {a.through}')

    packet_index = out / 'source-outer-packet-index.json'
    r.stage('source_packet_index', [PY, '-X', 'utf8', HERE / 'source_outer_packet_index_v1.py',
                                  demo, '--source-sha256', r.doc['source']['sha256'],
                                  '--out', packet_index], [packet_index])
    if a.through == 'source_packet_index':
        r.stop('stopped', a.through, 'requested --through source_packet_index')

    shared = out / 'shared'
    r.stage('shared_inputs', [PY, '-X', 'utf8', HERE / 'shared_inputs_migrated_v1.py', demo, '--out', shared],
            [shared / 'manifest.json', shared / 'positions.ag2q', shared / 'director-plan-freeze.json'])
    if a.through == 'shared_inputs':
        r.stop('stopped', 'shared_inputs', 'requested --through shared_inputs')

    recipe = json.loads((ROOT / 'tools/rebuild_december24_source.recipe.json').read_text(encoding='utf-8'))
    stage0 = recipe['stages'][0]
    work = out / 'stage0'
    argv = [x.replace('$WORK', str(work)) for x in stage0['argv']]
    argv[2] = str(demo)  # the source demo; every other stage-0 input is a per-build reference (pinned in the recipe)
    missing = missing_stage0_inputs(argv)
    if missing:
        r.stop('stopped', 'stage0', 'Historical stage-zero references are unavailable: ' + ', '.join(missing))
    r.stage('stage0', argv, [work / '00-pipeline' / 'ag2-pose-render.dem'])
    if a.through == 'stage0':
        r.stop('stopped', 'stage0', 'requested --through stage0')

    windows = out / 'windows'
    r.stage('window_plan', [PY, '-X', 'utf8', HERE / 'plan_windows.py', '--survey', survey,
                            '--timeline', shared / 'weapon-timeline.csv',
                            '--terminal-pack', shared / 'terminal' / 'old-r19-all-players-terminal-actions.ag2p',
                            '--intents', shared / 'intents.ndjson', '--freeze-plan', shared / 'director-plan-freeze.json',
                            '--positions', shared / 'positions.ag2q', '--out', windows], [windows / 'plan.json'])
    plan = json.loads((windows / 'plan.json').read_text(encoding='utf-8'))
    if any(w['last'] is None for w in plan['windows']):
        r.stop('failed', 'window_plan', 'a freeze window was rejected by the builders even at its smallest extent')
    if a.through == 'window_plan':
        r.stop('stopped', 'window_plan', 'requested --through window_plan')

    stale = out / 'stale-weapons.json'
    detach = out / 'detach-writes.json'
    r.stage('detach_plan', [PY, '-X', 'utf8', HERE / 'stale_weapons_v2.py', demo, '--out', stale], [stale])
    r.stage('detach_plan_writes', [PY, '-X', 'utf8', HERE / 'detach_stale_weapons.py', demo, stale, '--out', detach], [detach])
    if a.through == 'detach_plan':
        r.stop('stopped', 'detach_plan', 'requested --through detach_plan')

    base = out / 'base'
    r.stage('base_chain', [PY, '-X', 'utf8', HERE / 'base_chain.py', demo, '--stage0',
                           work / '00-pipeline' / 'ag2-pose-render.dem', '--shared', shared, '--out', base],
            [base / 'manifest.json', base / 'f-hud-schema' / 'base.dem'])
    if a.through == 'base_chain':
        r.stop('stopped', 'base_chain', 'requested --through base_chain')

    if a.capture_stage_request is None:
        r.stop('stopped', 'native_captures', 'native capture receipts were not supplied; pass a hash-pinned '
                                             '--capture-stage-request to consume already-closed source windows')
    capture_receipt = out / 'native-captures' / 'stage-receipt.json'
    run_capture_stage(r, a.capture_stage_request, a.capture_stage_request_sha256, capture_receipt)
    if a.through == 'native_captures':
        r.stop('stopped', 'native_captures', 'requested --through native_captures; no recipe transformation was run')
    run_recipe_chain(r, survey, windows / 'plan.json', base / 'manifest.json',
                     a.capture_stage_request, a.capture_stage_request_sha256,
                     capture_receipt, out)
    if a.through == 'grafts':
        r.stop('stopped', 'grafts', 'ordered recipe windows completed; presentation/body/map-model stages remain pending')
    r.stop('stopped', 'presentation', 'recipe windows completed; presentation and later validation stages remain unwired')


if __name__ == '__main__':
    main()
