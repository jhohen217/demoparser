"""Compare two closed diagnostic capture receipts at named body/weapon roots.

This reports measurements only. It deliberately does not infer visibility,
attachment correctness, full skeleton parity, or physical acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

ROOT = Path("C:/demoparser/DemoWriter")
MODEL_BODY = "agents/models/ctm_sas/ctm_sas.vmdl"
MODEL_KNIFE = "weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl"
MODEL_AWP = "weapons/models/awp/weapon_snip_awp.vmdl"
KNIFE_SUBCLASS = 294910436
AWP_SUBCLASS = 2473296462


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def read(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    require(type(data) is dict, f"Expected JSON object: {path}")
    return data


def pin_receipt(receipt: dict) -> list[dict]:
    checked = []
    pins = receipt.get("pins")
    require(type(pins) is dict and pins, "Receipt source pins missing")
    for raw_path, expected in pins.items():
        path = Path(raw_path)
        require(path.is_file(), f"Pinned source missing: {path}")
        observed = sha(path)
        require(observed == expected, f"Pinned source changed: {path}")
        checked.append({"path": str(path), "sha256": observed})
    return checked


def census_clear(report: dict) -> bool:
    return (
        report.get("apps") == []
        and report.get("ports") == []
        and report.get("occupancy_and_known_baselines_clear") is True
        and all(x.get("matches") is True for x in report.get("baselines", []))
        and report.get("latest_all_nvidia_provider_event", {}).get("record_id") == 76277
    )


def validate_reference(directory: Path, receipt_sha: str, closure_path: Path,
                       closure_sha: str, census_path: Path, census_sha: str,
                       plan_path: Path) -> tuple[dict, list[dict]]:
    receipt_path = directory / "attachment-validation-receipt.json"
    require(sha(receipt_path) == receipt_sha, "Reference receipt hash differs")
    receipt = read(receipt_path)
    require(receipt.get("schema") == "named-weapon-attachment-run.14188.v19", "Reference receipt schema differs")
    require(receipt.get("kind") == "diagnostic" and receipt.get("acceptance") is False, "Reference scope is not diagnostic")
    # The original receipt stays false. Its additive closure record recovers only cleanup.
    require(receipt.get("closed") is False and receipt.get("cleanup_failure") is not None,
            "Reference original cleanup history unexpectedly changed")
    require(sha(closure_path) == closure_sha, "Reference closure addendum hash differs")
    closure = read(closure_path)
    require(closure.get("schema") == "attachment-owned-closure-addendum.v1", "Wrong reference closure schema")
    require(closure.get("original_receipt_sha256") == receipt_sha and closure.get("original_receipt_preserved") is True,
            "Closure addendum is not bound to the immutable original receipt")
    require(closure.get("recovered_closed") is True and closure.get("configuration_restored") is True,
            "Reference cleanup recovery is incomplete")
    require(sha(census_path) == census_sha == closure.get("post_host_census_sha256"),
            "Reference post-host census hash differs")
    census = read(census_path)
    require(census_clear(census), "Reference post-host census is not clear")
    require(sha(plan_path) == receipt.get("plan_sha256"), "Reference plan hash differs")
    plan = read(plan_path)
    require(plan.get("kind") == "diagnostic" and plan.get("acceptance") is False,
            "Reference plan is not diagnostic-only")
    checked = pin_receipt(receipt)
    return receipt, checked


def validate_candidate(directory: Path, receipt_sha: str, plan_path: Path) -> tuple[dict, list[dict]]:
    receipt_path = directory / "attachment-validation-receipt.json"
    require(sha(receipt_path) == receipt_sha, "Candidate receipt hash differs")
    receipt = read(receipt_path)
    require(receipt.get("schema") == "named-weapon-attachment-run.14188.v20", "Candidate receipt schema differs")
    require(receipt.get("kind") == "diagnostic" and receipt.get("acceptance") is False, "Candidate scope is not diagnostic")
    require(receipt.get("closed") is True and receipt.get("owned_exit_code") == 0,
            "Candidate run is not normally closed")
    require(receipt.get("cleanup_failure") is None and receipt.get("failure") is None,
            "Candidate run has a failure receipt")
    require(sha(plan_path) == receipt.get("plan_sha256"), "Candidate plan hash differs")
    plan = read(plan_path)
    require(plan.get("kind") == "diagnostic" and plan.get("acceptance") is False,
            "Candidate plan is not diagnostic-only")
    samples = receipt.get("post_host_census_samples")
    require(type(samples) is list and len(samples) >= 1, "Candidate post-host census missing")
    last = samples[-1]
    census_path = Path(last["path"])
    require(sha(census_path) == last["sha256"], "Candidate final census changed")
    require(census_clear(read(census_path)), "Candidate final host census is not clear")
    checked = pin_receipt(receipt)
    return receipt, checked


def mat_delta(a, b):
    if type(a) is list and len(a) == 12 and type(b) is list and len(b) == 12:
        a = [a[i:i + 4] for i in range(0, 12, 4)]
        b = [b[i:i + 4] for i in range(0, 12, 4)]
    require(type(a) is list and type(b) is list and len(a) == len(b) == 3, "Transform rows malformed")
    require(all(type(x) is list and len(x) == 4 for x in a + b), "Transform matrix malformed")
    vals = [float(x) for row in a + b for x in row]
    require(all(math.isfinite(x) for x in vals), "Nonfinite transform")
    t = math.sqrt(sum((a[r][3] - b[r][3]) ** 2 for r in range(3)))
    f = math.sqrt(sum((a[r][c] - b[r][c]) ** 2 for r in range(3) for c in range(3)))
    return {"translation_distance": t, "linear3x3_frobenius": f}


def weapon(group: dict, item: int, subclass: int, model: str, active: bool):
    rows = [w for w in group.get("weapons", [])
            if w.get("econ_identity", {}).get("item_definition_index") == item
            and w.get("econ_identity", {}).get("subclass_id") == subclass
            and w.get("model") == model and w.get("active") is active]
    require(len(rows) == 1, f"Expected one weapon item={item} active={active}, found {len(rows)}")
    return rows[0]


def validate_group(group: dict, tick: int, actor_index: int):
    require(group.get("public_tick") == tick and group.get("target_index") == actor_index,
            "Measurement tick/actor differs from expected plan")
    require(group.get("body_model") == MODEL_BODY, "SAS body model differs")
    require(group.get("acceptance") is not True and group.get("physical_attachment_acceptance") is False,
            "Diagnostic measurement claims physical acceptance")
    require(group.get("whole_weapon_skeleton_qualified") is False and group.get("GPU_visibility") == "unproven",
            "Measurement scope unexpectedly broadened")
    pause = group.get("engine_pause_matrix_group", {})
    require(pause.get("engine_pause_qualified") is True and pause.get("full_sampled_state_equal") is True,
            "Engine pause/entity-state brackets are not qualified")
    knife = weapon(group, 42, KNIFE_SUBCLASS, MODEL_KNIFE, True)
    awp = weapon(group, 9, AWP_SUBCLASS, MODEL_AWP, False)
    require(knife.get("identity", {}).get("rtti", {}).get("name") == ".?AVC_Knife@@",
            "Active knife native RTTI differs")
    require(awp.get("identity", {}).get("rtti", {}).get("name") == ".?AVC_WeaponAWP@@",
            "AWP native RTTI differs")
    require(knife.get("all_bones_valid_original") is False and awp.get("all_bones_valid_original") is False,
            "Expected root-only incomplete weapon captures to remain marked incomplete")
    for row in (knife, awp):
        require(row.get("named_root") == "weapon" and row.get("invalid_bone_indices"),
                "Named root or invalid-bone retention missing")
    return knife, awp


def target_anim_state(directory: Path, label: str, repeat: int, target_index: int,
                      run_pid: int, process_birth: int) -> dict:
    tag = f"{label}-r{repeat}"
    invocation = read(directory / f"{tag}-before-invocation.json")
    require(invocation.get("returncode") == 0, f"{tag} before census failed")
    stdout = json.loads(invocation.get("stdout", ""))
    snapshot = Path(stdout["path"])
    require(snapshot.parent.resolve() == directory.resolve(), "Snapshot escaped private run directory")
    require(sha(snapshot) == stdout.get("sha256"), "Snapshot hash differs from invocation receipt")
    world = read(snapshot)
    process = world.get("process", {})
    require(process.get("pid") == run_pid and process.get("created_utc_ticks") == process_birth,
            "Snapshot process identity differs from run owner")
    # The selected target's active weapon row is in `target`; actor_summaries
    # describe the other census actors and are not a substitute for it.
    target = world.get("target", {})
    require(target.get("active", {}).get("presentation", {}).get("owner_handle") == target.get("pawn_full_handle"),
            "Selected active weapon owner does not join target pawn full handle")
    actor_rows = [x for x in world.get("after", {}).get("player_pawns", [])
                  if x.get("pawn", {}).get("index") == target_index]
    require(len(actor_rows) == 1 and actor_rows[0].get("pawn", {}).get("handle") == target.get("pawn_full_handle"),
            "Selected target pawn row does not join full handle")
    active = target["active"]
    return {"snapshot_path": str(snapshot), "snapshot_sha256": stdout["sha256"],
            "gameplay_anim_state": active.get("weapon_fields", {}).get("m_iWeaponGameplayAnimState"),
            "active_item": active.get("econ_identity", {}).get("item_definition_index"),
            "active_subclass": active.get("econ_identity", {}).get("subclass_id"),
            "active_rtti": active.get("identity", {}).get("rtti", {}).get("name"),
            "active_full_handle": active.get("identity", {}).get("handle"),
            "target_pawn_full_handle": target.get("pawn_full_handle")}


def analyze(receipt, directory: Path, tick: int, actor_index: int):
    groups = receipt.get("measurements")
    require(type(groups) is list and len(groups) == 2, "Expected exactly two completed repeat groups")
    groups = sorted(groups, key=lambda x: x.get("repeat", -1))
    require([g.get("repeat") for g in groups] == [0, 1], "Repeat identifiers are incomplete")
    output = []
    for g in groups:
        knife, awp = validate_group(g, tick, actor_index)
        state = target_anim_state(directory, g["label"], g["repeat"], actor_index,
                                 receipt["owner"]["cs2_pid"], receipt["owner"]["expected_process_start_utc_ticks"])
        clock_group = receipt.get("pose_clock_observations", [])[
            g["repeat"] * len(g.get("callback_frames", [])):(g["repeat"] + 1) * len(g.get("callback_frames", []))]
        require(len(clock_group) == len(g.get("callback_frames", [])), "Per-group callback clock rows missing")
        output.append({"repeat": g["repeat"], "callback_native_tick": g["callback_native_tick"],
                       "callback_time_f32_bits": g["engine_pause_matrix_group"].get("callback_time_f32_bits"),
                       "callback_frames": g.get("callback_frames"),
                       "per_capture_callback_clock": [{"full_handle": x.get("full_handle"),
                           "external_time_f32_bits": x.get("external_time_f32_bits"),
                           "callback_time_f32_bits": x.get("callback_time_f32_bits"),
                           "strict_external_tick_match": x.get("strict_external_tick_match"),
                           "original_strict_admission": x.get("original_strict_admission"),
                           "original_strict_rejection": x.get("original_strict_rejection")}
                           for x in clock_group],
                       "body_bracket_deltas": g.get("body_bracket_deltas"),
                       "body_wpn_world_before": g.get("named_body_bone_world_before", {}).get("wpn"),
                       "body_wpn_world_after": g.get("named_body_bone_world_after", {}).get("wpn"),
                       "body_root_motion_world_before": g.get("named_body_bone_world_before", {}).get("root_motion"),
                       "body_root_motion_world_after": g.get("named_body_bone_world_after", {}).get("root_motion"),
                       "body_jiggle_world_before": g.get("named_body_bone_world_before", {}).get("jiggle_primary"),
                       "body_jiggle_world_after": g.get("named_body_bone_world_after", {}).get("jiggle_primary"),
                       "knife": {"full_handle": knife["full_handle"], "root_world_3x4": knife.get("root_world_3x4"),
                                 "relative_before": knife.get("relative_to_named_body_bone_before"),
                                 "relative_after": knife.get("relative_to_named_body_bone_after"),
                                 "world_distance_to_body_anchors": knife.get("world_distance_to_named_body_bone"),
                                 "invalid_bones": knife.get("invalid_bone_names")},
                       "awp": {"full_handle": awp["full_handle"], "root_world_3x4": awp.get("root_world_3x4"),
                               "relative_before": awp.get("relative_to_named_body_bone_before"),
                               "relative_after": awp.get("relative_to_named_body_bone_after"),
                               "world_distance_to_body_anchors": awp.get("world_distance_to_named_body_bone"),
                               "invalid_bones": awp.get("invalid_bone_names")},
                       "active_knife_gameplay_anim_state": state})
    require(all(x["active_knife_gameplay_anim_state"]["active_item"] == 42 and
                x["active_knife_gameplay_anim_state"]["active_subclass"] == KNIFE_SUBCLASS for x in output),
            "Snapshot knife item identity differs")
    return output


def pair_delta(left, right):
    return mat_delta(left, right)


def cross_run_deltas(reference_groups, candidate_groups):
    """Pair by repeat and semantic item; handles are intentionally not joined."""
    out = []
    for r, c in zip(reference_groups, candidate_groups):
        row = {"repeat_pair": [r["repeat"], c["repeat"]], "items": {}}
        for key in ("knife", "awp"):
            a, b = r[key], c[key]
            anchors = {}
            for anchor in ("wpn", "jiggle_primary", "root_motion"):
                anchors[anchor] = {
                    "before_relative_matrix_delta": pair_delta(a["relative_before"][anchor], b["relative_before"][anchor]),
                    "after_relative_matrix_delta": pair_delta(a["relative_after"][anchor], b["relative_after"][anchor]),
                    "reference_body_anchor_world_bracket": r["body_bracket_deltas"][anchor],
                    "candidate_body_anchor_world_bracket": c["body_bracket_deltas"][anchor],
                }
            row["items"][key] = {"reference_handle": a["full_handle"], "candidate_handle": b["full_handle"],
                                  "anchor_relation_comparison": anchors}
        out.append(row)
    return out


def repeat_dispersion(groups):
    require(len(groups) == 2 and [x["repeat"] for x in groups] == [0, 1], "Repeat pair required")
    a, b = groups
    out = {"body_anchors": {}, "items": {}}
    for anchor in ("root_motion", "wpn", "jiggle_primary"):
        before_key = {"root_motion": "body_root_motion_world_before", "wpn": "body_wpn_world_before",
                      "jiggle_primary": "body_jiggle_world_before"}[anchor]
        after_key = {"root_motion": "body_root_motion_world_after", "wpn": "body_wpn_world_after",
                     "jiggle_primary": "body_jiggle_world_after"}[anchor]
        out["body_anchors"][anchor] = {
            "before_repeat_delta": mat_delta(a[before_key], b[before_key]),
            "after_repeat_delta": mat_delta(a[after_key], b[after_key]),
            "repeat0_held_bracket": a["body_bracket_deltas"][anchor],
            "repeat1_held_bracket": b["body_bracket_deltas"][anchor],
        }
    for item in ("knife", "awp"):
        out["items"][item] = {}
        for anchor in ("root_motion", "wpn", "jiggle_primary"):
            out["items"][item][anchor] = {
                "before_relative_repeat_delta": mat_delta(a[item]["relative_before"][anchor], b[item]["relative_before"][anchor]),
                "after_relative_repeat_delta": mat_delta(a[item]["relative_after"][anchor], b[item]["relative_after"][anchor]),
            }
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True)
    p.add_argument("--reference-receipt-sha256", required=True)
    p.add_argument("--reference-closure", type=Path, required=True)
    p.add_argument("--reference-closure-sha256", required=True)
    p.add_argument("--reference-census", type=Path, required=True)
    p.add_argument("--reference-census-sha256", required=True)
    p.add_argument("--reference-plan", type=Path, required=True)
    p.add_argument("--candidate-dir", type=Path, required=True)
    p.add_argument("--candidate-receipt-sha256", required=True)
    p.add_argument("--candidate-plan", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    ref, ref_pins = validate_reference(a.reference_dir, a.reference_receipt_sha256,
        a.reference_closure, a.reference_closure_sha256, a.reference_census,
        a.reference_census_sha256, a.reference_plan)
    cand, cand_pins = validate_candidate(a.candidate_dir, a.candidate_receipt_sha256, a.candidate_plan)
    ref_groups = analyze(ref, a.reference_dir, 1300, 421)
    cand_groups = analyze(cand, a.candidate_dir, 1549, 326)
    ref_states = [x["active_knife_gameplay_anim_state"]["gameplay_anim_state"] for x in ref_groups]
    cand_states = [x["active_knife_gameplay_anim_state"]["gameplay_anim_state"] for x in cand_groups]
    report = {
        "schema": "awp-sas-reference-candidate-root-comparison.14188.v1",
        "reference_receipt_sha256": a.reference_receipt_sha256.upper(),
        "reference_original_receipt_closed": False,
        "reference_closure_addendum_sha256": a.reference_closure_sha256.upper(),
        "reference_cleanup_recovered_by_addendum": True,
        "census_owner_cleanup_flag": "not used as standalone closure proof; original run receipt/addendum carries owner exit/absence evidence",
        "candidate_receipt_sha256": a.candidate_receipt_sha256.upper(),
        "candidate_closed": True,
        "reference_demo": {"path": ref["owner"]["demo_path"], "sha256": ref["candidate_sha256"]},
        "candidate_demo": {"path": cand["owner"]["demo_path"], "sha256": cand["candidate_sha256"]},
        "reference_tick_and_actor": {"demo_tick": 1300, "pawn_index": 421},
        "candidate_tick_and_actor": {"demo_tick": 1549, "pawn_index": 326},
        "common_models_and_econ": {"body_model": MODEL_BODY, "active_knife_model": MODEL_KNIFE,
            "active_knife_item": 42, "active_knife_subclass": KNIFE_SUBCLASS,
            "inactive_awp_model": MODEL_AWP, "inactive_awp_item": 9, "inactive_awp_subclass": AWP_SUBCLASS},
        "reference_active_knife_gameplay_anim_states": ref_states,
        "candidate_active_knife_gameplay_anim_states": cand_states,
        "knife_animation_pose_matched": ref_states == cand_states,
        "reference_groups": ref_groups,
        "candidate_groups": cand_groups,
        "reference_within_run_repeat_dispersion": repeat_dispersion(ref_groups),
        "candidate_within_run_repeat_dispersion": repeat_dispersion(cand_groups),
        "cross_run_named_root_relation_deltas_by_repeat": cross_run_deltas(ref_groups, cand_groups),
        "source_pin_counts": {"reference": len(ref_pins), "candidate": len(cand_pins)},
        "acceptance": False,
        "GPU_visibility": "unproven",
        "physical_attachment_acceptance": False,
        "scope": "Numeric named-body-anchor and named weapon-root comparison only. Different sampled public ticks and active knife gameplay animation states are reported; no matched-pose, holster, visibility, or whole-skeleton claim.",
    }
    require(not a.out.exists(), "Refusing to overwrite comparison report")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    print(json.dumps({"report": str(a.out.resolve()), "sha256": sha(a.out), "acceptance": False}))


if __name__ == "__main__":
    main()
