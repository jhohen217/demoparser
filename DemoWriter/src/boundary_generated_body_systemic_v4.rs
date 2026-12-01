//! Survey/receipt-driven generated-body schedule for multiple captures.
//!
//! Unlike the frozen 14188 systemic writer, this module has no fixed pawn
//! roster, window labels, tick limits, schema paths, or write count.  The
//! contract describes capture ownership and the real per-actor mappings;
//! descriptors, decoders, donor lifetimes, and recipient lifetimes are still
//! checked by the shared generated-body reader and scheduler.
use super::*;
use serde_json::Value;
use sha2::{Digest, Sha256};

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
pub struct SystemicBodyV4Actor {
    pub entity: i32,
    pub class: u32,
    pub serial: u32,
}

#[derive(Clone, Debug, serde::Deserialize)]
pub struct SystemicBodyV4Group {
    pub id: String,
    pub donor: String,
    pub donor_sha256: String,
    /// The complete target-tick interval whose body writes this capture owns.
    pub owned_first: i32,
    pub owned_last: i32,
    /// Actor ownership is clipped to source-alive spans and the group's
    /// already-resolved tick ownership. Adjacent spans merge across captures.
    pub owners: Vec<SystemicBodyV4OwnerInterval>,
    pub mappings: Vec<BorrowedBodyMapping>,
}

#[derive(Clone, Debug, serde::Deserialize)]
pub struct SystemicBodyV4OwnerInterval {
    pub actor: SystemicBodyV4Actor,
    pub first: i32,
    pub last: i32,
}

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
pub struct SystemicBodyV4Island {
    pub first: i32,
    pub last: i32,
    pub groups: Vec<String>,
}

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
pub struct SystemicBodyV4Seam {
    pub tick: i32,
    pub reason: String,
    pub actors: Vec<SystemicBodyV4Actor>,
}

#[derive(Clone, Debug, serde::Deserialize)]
pub struct SystemicBodyV4Contract {
    pub schema: String,
    pub target_sha256: String,
    pub survey_path: String,
    pub survey_sha256: String,
    pub coverage_contract_path: String,
    pub coverage_contract_sha256: String,
    /// Derived from the pinned survey and checked against every mapping.
    pub roster: Vec<SystemicBodyV4Actor>,
    pub groups: Vec<SystemicBodyV4Group>,
    pub islands: Vec<SystemicBodyV4Island>,
    /// Only uncovered, native-qualified boundaries may reset borrowed state.
    pub restore_seams: Vec<SystemicBodyV4Seam>,
}

pub struct SystemicBodyV4NativeProof {
    candidate_sha256: String,
    qualified: BTreeSet<(i32, i32, u32, u32)>,
}

fn digest(bytes: &[u8]) -> String {
    format!("{:X}", Sha256::digest(bytes))
}

fn i64_field(v: &Value, key: &str, label: &str) -> Result<i64> {
    v[key]
        .as_i64()
        .with_context(|| format!("systemic v4 {label} must be an integer ({key})"))
}

fn hex_words(text: &Value, count: usize, label: &str) -> Result<Vec<u32>> {
    let s = text
        .as_str()
        .with_context(|| format!("systemic v4 {label} raw bytes absent"))?;
    ensure!(
        s.len() == count * 8 && s.is_ascii(),
        "systemic v4 {label} raw width differs"
    );
    let bytes = (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16))
        .collect::<std::result::Result<Vec<_>, _>>()?;
    Ok(bytes
        .chunks_exact(4)
        .map(|b| u32::from_le_bytes(b.try_into().unwrap()))
        .collect())
}

fn actor_key(a: &SystemicBodyV4Actor) -> (i32, u32, u32) {
    (a.entity, a.class, a.serial)
}

fn validate_systemic_body_v2_startup(
    c: &SystemicBodyV4Contract,
    survey: &Value,
    coverage: &Value,
) -> Result<()> {
    let baseline = &coverage["startup_baseline"];
    ensure!(
        baseline["first"].as_i64() == Some(0)
            && baseline["last"].as_i64() == Some(1)
            && baseline["owner"] == "target-candidate-baseline"
            && baseline["donor_body_writes"] == false
            && baseline["source_events_and_history"]
                == "retained from original pinned source files",
        "systemic v4 v2 startup baseline ownership is invalid"
    );
    let startup_ticks = baseline["ticks"]
        .as_array()
        .context("systemic v4 v2 startup tick evidence absent")?;
    ensure!(
        startup_ticks.len() == 2
            && startup_ticks[0]["tick"].as_i64() == Some(0)
            && startup_ticks[0]["pack_status"] == "not represented by prior AG2P"
            && startup_ticks[0]["body_claim"] == false
            && startup_ticks[0]["write"] == false
            && startup_ticks[1]["tick"].as_i64() == Some(1)
            && startup_ticks[1]["pack_status"]
                == "all source roster records absent and zero-filled"
            && startup_ticks[1]["body_claim"] == false
            && startup_ticks[1]["write"] == false,
        "systemic v4 v2 startup ticks claim donor state or body writes"
    );
    let mut source_roster = survey["pawn_entities"]
        .as_array()
        .context("survey pawn roster absent")?
        .iter()
        .map(|v| v.as_i64().context("survey pawn id invalid"))
        .collect::<Result<Vec<_>>>()?;
    source_roster.sort_unstable();
    let mut history_roster = baseline["full_source_roster"]
        .as_array()
        .context("systemic v4 v2 startup full roster absent")?
        .iter()
        .map(|v| v.as_i64().context("startup full-roster pawn id invalid"))
        .collect::<Result<Vec<_>>>()?;
    history_roster.sort_unstable();
    ensure!(
        history_roster == source_roster
            && baseline["source_history_authority"]
                .as_object()
                .is_some_and(|m| !m.is_empty()),
        "systemic v4 v2 startup source history/roster authority is absent or differs"
    );

    let boundary = &coverage["startup_boundary_check"];
    let offset = survey["public_to_native_tick_offset"]
        .as_i64()
        .context("survey native tick offset absent")?;
    let mut alive_at_one = Vec::new();
    let alive = survey["alive_spans"]
        .as_object()
        .context("survey alive spans absent")?;
    for pawn in &source_roster {
        let spans = alive[&pawn.to_string()]
            .as_array()
            .context("survey actor alive spans absent")?;
        if spans.iter().any(|span| {
            span.as_array().is_some_and(|pair| {
                pair.len() == 2
                    && pair[0].as_i64().is_some_and(|first| first <= 1)
                    && pair[1].as_i64().is_some_and(|last| last >= 1)
            })
        }) {
            alive_at_one.push(*pawn);
        }
    }
    let mut boundary_actors = boundary["actors"]
        .as_array()
        .context("systemic v4 v2 startup boundary actors absent")?
        .iter()
        .map(|v| v.as_i64().context("startup boundary actor id invalid"))
        .collect::<Result<Vec<_>>>()?;
    boundary_actors.sort_unstable();
    alive_at_one.sort_unstable();
    ensure!(
        boundary["required"] == true
            && boundary["kind"] == "actual-candidate-readback"
            && boundary["public_tick"].as_i64() == Some(1)
            && boundary["native_tick"].as_i64() == Some(offset + 1)
            && boundary["pawn_class_id"].as_u64() == survey["player_pawn_class_id"].as_u64()
            && boundary_actors == alive_at_one
            && boundary["requires_closed_native_session"] == true
            && boundary["status"]
                == "required; no native boundary result is represented by this plan"
            && boundary["required_fields"]
                == serde_json::json!([
                    "entity",
                    "class",
                    "serial",
                    "full_handle",
                    "model",
                    "m_angRotation_raw_hex",
                    "model_state_root_offsets_raw_hex",
                    "root_offset_reset_serial_raw_hex"
                ]),
        "systemic v4 v2 startup candidate-boundary metadata is invalid or not pending"
    );
    ensure!(
        c.groups.iter().all(|g| g.owned_first > 1)
            && coverage["coverage_groups"]
                .as_array()
                .is_some_and(|groups| {
                    groups
                        .iter()
                        .all(|g| g["owned_first"].as_i64().map_or(true, |first| first > 1))
                })
            && c.restore_seams.iter().all(|s| s.tick > 1)
            && coverage["restore_seams"].as_array().is_some_and(|seams| {
                seams
                    .iter()
                    .all(|s| s["tick"].as_i64().is_some_and(|tick| tick > 1))
            }),
        "systemic v4 v2 startup baseline/check must remain outside donor writes and restore seams"
    );
    Ok(())
}

/// Rejoin the embedded roster, target paths, capture ownership, islands, and
/// seams to the pinned survey-derived coverage source. This keeps caller JSON
/// from silently substituting a different schedule under a valid schema.
pub fn validate_systemic_body_v4_sources(
    c: &SystemicBodyV4Contract,
    survey: &Value,
    coverage: &Value,
    survey_sha256: &str,
    coverage_sha256: &str,
) -> Result<()> {
    validate_systemic_body_v4_contract(c)?;
    let coverage_schema = coverage["schema"].as_str().unwrap_or("");
    ensure!(
        c.survey_sha256.eq_ignore_ascii_case(survey_sha256)
            && c.coverage_contract_sha256
                .eq_ignore_ascii_case(coverage_sha256)
            && coverage["survey"]["path"]
                .as_str()
                .is_some_and(|p| p.eq_ignore_ascii_case(&c.survey_path))
            && survey["schema"] == "upgrader-survey.v1"
            && (coverage_schema == "survey-derived-generated-body-coverage.v1"
                || coverage_schema == "survey-derived-generated-body-coverage.v2")
            && coverage["acceptance_passed"] == false
            && coverage["native_capture_or_graft_performed"] == false
            && coverage["survey"]["sha256"]
                .as_str()
                .is_some_and(|h| h.eq_ignore_ascii_case(survey_sha256)),
        "systemic v4 survey or coverage-contract pin/schema differs"
    );
    if coverage_schema == "survey-derived-generated-body-coverage.v2" {
        validate_systemic_body_v2_startup(c, survey, coverage)?;
    }
    let mut source_roster = survey["pawn_entities"]
        .as_array()
        .context("survey pawn roster absent")?
        .iter()
        .map(|v| {
            v.as_i64()
                .and_then(|n| i32::try_from(n).ok())
                .context("survey pawn id is invalid")
        })
        .collect::<Result<Vec<_>>>()?;
    let mut contract_roster = c.roster.iter().map(|a| a.entity).collect::<Vec<_>>();
    source_roster.sort_unstable();
    contract_roster.sort_unstable();
    ensure!(
        source_roster == contract_roster
            && c.roster
                .iter()
                .all(|a| a.class
                    == survey["player_pawn_class_id"].as_u64().unwrap_or(u64::MAX) as u32)
            && coverage["pawn_class_id"].as_u64()
                == Some(survey["player_pawn_class_id"].as_u64().unwrap_or(u64::MAX))
            && coverage["pawn_roster"].as_array().is_some_and(|r| {
                let mut got = r
                    .iter()
                    .filter_map(Value::as_i64)
                    .filter_map(|n| i32::try_from(n).ok())
                    .collect::<Vec<_>>();
                got.sort_unstable();
                got == contract_roster
            }),
        "systemic v4 roster/class is not derived from the pinned survey"
    );

    let groups = coverage["coverage_groups"]
        .as_array()
        .context("coverage groups absent")?;
    ensure!(
        groups.len() == c.groups.len(),
        "systemic v4 group count differs from pinned coverage schedule"
    );
    for group in &c.groups {
        let rows = groups
            .iter()
            .filter(|g| g["group_id"].as_str() == Some(group.id.as_str()))
            .collect::<Vec<_>>();
        ensure!(
            rows.len() == 1
                && rows[0]["owned_first"].as_i64() == Some(group.owned_first as i64)
                && rows[0]["owned_last"].as_i64() == Some(group.owned_last as i64),
            "systemic v4 group interval/identity differs from pinned coverage schedule"
        );
        let alive = rows[0]["source_alive"]
            .as_object()
            .context("per-group source-alive spans absent")?;
        let mut expected_owners = BTreeSet::new();
        for actor in &c.roster {
            let entity_text = actor.entity.to_string();
            let survey_spans = survey["alive_spans"][&entity_text]
                .as_array()
                .context("survey source-alive spans absent")?;
            let actual_spans = alive
                .get(&entity_text)
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default();
            let mut expected_spans = Vec::new();
            for span in survey_spans {
                let pair = span
                    .as_array()
                    .context("survey source-alive interval is not a pair")?;
                ensure!(
                    pair.len() == 2,
                    "survey source-alive interval does not have two endpoints"
                );
                let first = i32::try_from(
                    pair[0]
                        .as_i64()
                        .context("survey source-alive first tick absent")?,
                )?;
                let last = i32::try_from(
                    pair[1]
                        .as_i64()
                        .context("survey source-alive last tick absent")?,
                )?;
                let clipped_first = first.max(group.owned_first);
                let clipped_last = last.min(group.owned_last);
                if clipped_first <= clipped_last {
                    expected_spans.push((clipped_first, clipped_last));
                    expected_owners.insert((
                        actor.entity,
                        actor.class,
                        actor.serial,
                        clipped_first,
                        clipped_last,
                    ));
                }
            }
            expected_spans.sort_unstable();
            let mut actual_spans = actual_spans
                .iter()
                .map(|span| -> Result<(i32, i32)> {
                    let pair = span
                        .as_array()
                        .context("coverage source-alive interval is not a pair")?;
                    ensure!(
                        pair.len() == 2,
                        "coverage source-alive interval lacks endpoints"
                    );
                    Ok((
                        i32::try_from(
                            pair[0]
                                .as_i64()
                                .context("coverage source-alive start absent")?,
                        )?,
                        i32::try_from(
                            pair[1]
                                .as_i64()
                                .context("coverage source-alive end absent")?,
                        )?,
                    ))
                })
                .collect::<Result<Vec<_>>>()?;
            actual_spans.sort_unstable();
            ensure!(
                actual_spans == expected_spans,
                "coverage source-alive spans differ from the pinned survey"
            );
        }
        let actual_owners = group
            .owners
            .iter()
            .map(|o| {
                (
                    o.actor.entity,
                    o.actor.class,
                    o.actor.serial,
                    o.first,
                    o.last,
                )
            })
            .collect::<BTreeSet<_>>();
        ensure!(
            actual_owners == expected_owners,
            "systemic v4 per-actor ownership intervals differ from pinned source-alive schedule"
        );
    }
    let islands = coverage["continuous_body_islands"]
        .as_array()
        .context("coverage islands absent")?;
    ensure!(
        islands.len() == c.islands.len(),
        "systemic v4 island count differs from pinned coverage schedule"
    );
    for island in &c.islands {
        let rows = islands
            .iter()
            .filter(|i| {
                i["first"].as_i64() == Some(island.first as i64)
                    && i["last"].as_i64() == Some(island.last as i64)
            })
            .collect::<Vec<_>>();
        ensure!(
            rows.len() == 1 && rows[0]["groups"] == serde_json::to_value(&island.groups)?,
            "systemic v4 island membership differs from pinned coverage schedule"
        );
    }
    let source_seams = coverage["restore_seams"]
        .as_array()
        .context("coverage restore seams absent")?;
    for source_seam in source_seams {
        let tick = i32::try_from(
            source_seam["tick"]
                .as_i64()
                .context("source restore seam tick absent")?,
        )?;
        ensure!(
            c.restore_seams.iter().any(|s| s.tick == tick),
            "systemic v4 omits a pinned global unowned restore seam"
        );
    }

    let schema = &coverage["target_base"]["schema"];
    ensure!(
        coverage["target_base"]["sha256"]
            .as_str()
            .is_some_and(|h| h.eq_ignore_ascii_case(&c.target_sha256))
            && schema["protocol"].as_u64() == survey["protocol"].as_u64()
            && schema["player_pawn_class_id"].as_u64() == Some(c.roster[0].class as u64),
        "systemic v4 target schema class differs from pinned class-path query"
    );
    let required = &schema["required_class_paths"];
    let field_keys = [
        "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_angRotation",
        "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_flRootBoneOffset_x",
        "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_flRootBoneOffset_y",
        "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_flRootBoneOffset_z",
    ];
    let mut target_paths = Vec::new();
    for key in field_keys {
        let paths = required[key]
            .as_array()
            .context("target body path absent in actual schema query")?;
        ensure!(
            paths.len() == 1,
            "target body field path is ambiguous in actual schema query"
        );
        let path = paths[0]
            .as_array()
            .context("target body path is not a vector")?
            .iter()
            .map(|v| {
                v.as_i64()
                    .and_then(|n| i32::try_from(n).ok())
                    .context("target body path index invalid")
            })
            .collect::<Result<Vec<_>>>()?;
        target_paths.push(path);
    }
    let dynamic_path = vec![
        i32::try_from(
            schema["body_path"]
                .as_i64()
                .context("body path id absent")?,
        )?,
        i32::try_from(
            schema["dynamic_field"]
                .as_i64()
                .context("dynamic field id absent")?,
        )?,
    ];
    let vector_paths = required["<vector>"]
        .as_array()
        .context("target dynamic-vector paths absent")?;
    ensure!(
        vector_paths
            .iter()
            .any(|p| p.as_array().is_some_and(|v| v.len() == 2
                && v[0].as_i64() == Some(dynamic_path[0] as i64)
                && v[1].as_i64() == Some(dynamic_path[1] as i64))),
        "target schema query does not contain the surveyed dynamic field"
    );
    ensure!(
        c.groups
            .iter()
            .flat_map(|g| &g.mappings)
            .all(|m| m.target_paths == target_paths),
        "systemic v4 mapping paths do not equal the pinned target body schema paths"
    );
    Ok(())
}

/// Validate ownership independent of any particular build's roster, paths, or
/// number of windows.  A raw capture overlap is represented by clipping its
/// later group's `owned_first`; ownership intervals themselves cannot overlap.
pub fn validate_systemic_body_v4_contract(c: &SystemicBodyV4Contract) -> Result<()> {
    ensure!(
        c.schema == "survey-derived-generated-body-contract.v4"
            && !c.target_sha256.is_empty()
            && c.target_sha256.len() == 64
            && c.target_sha256.bytes().all(|b| b.is_ascii_hexdigit()),
        "systemic v4 contract schema or target pin differs"
    );
    ensure!(
        !c.roster.is_empty() && !c.groups.is_empty() && !c.islands.is_empty(),
        "systemic v4 roster, groups, or coverage islands are empty"
    );
    let roster = c.roster.iter().map(actor_key).collect::<BTreeSet<_>>();
    ensure!(
        roster.len() == c.roster.len()
            && c.roster
                .iter()
                .all(|a| (0..0x8000).contains(&a.entity) && a.serial < 0x20000 && a.class > 0),
        "systemic v4 survey roster contains duplicates or invalid actor generations"
    );

    let mut ids = BTreeSet::new();
    let mut intervals = Vec::new();
    let mut seen_write = BTreeSet::new();
    let mut touched = BTreeSet::new();
    let mut owner_intervals: BTreeMap<(i32, u32, u32), Vec<(i32, i32)>> = BTreeMap::new();
    for group in &c.groups {
        ensure!(
            !group.id.is_empty()
                && ids.insert(group.id.clone())
                && group.owned_first <= group.owned_last
                && !group.mappings.is_empty()
                && !group.owners.is_empty()
                && group.donor_sha256.len() == 64
                && group.donor_sha256.bytes().all(|b| b.is_ascii_hexdigit()),
            "systemic v4 group identity, interval, donor pin, or mappings are invalid"
        );
        intervals.push((group.owned_first, group.owned_last, group.id.as_str()));
        let mut owner_spans = BTreeSet::new();
        for owner in &group.owners {
            let key = actor_key(&owner.actor);
            ensure!(
                roster.contains(&key)
                    && owner_spans.insert((key, owner.first, owner.last))
                    && group.owned_first <= owner.first
                    && owner.first <= owner.last
                    && owner.last <= group.owned_last,
                "systemic v4 owner interval is outside group ownership or duplicates an actor"
            );
            owner_intervals
                .entry(key)
                .or_default()
                .push((owner.first, owner.last));
        }
        let mut group_actors = BTreeSet::new();
        for m in &group.mappings {
            ensure!(
                roster.contains(&(m.target_entity, m.target_class, m.target_serial))
                    && group_actors.insert((m.target_entity, m.target_class, m.target_serial)),
                "systemic v4 mapping actor is outside the surveyed roster or duplicated in a group"
            );
            ensure!(
                !m.ticks.is_empty()
                    && m.donor_paths.len() == 4
                    && m.target_paths.len() == 4
                    && m.donor_paths.iter().all(|p| !p.is_empty())
                    && m.target_paths.iter().all(|p| !p.is_empty())
                    && m.donor_paths.iter().collect::<BTreeSet<_>>().len() == 4
                    && m.target_paths.iter().collect::<BTreeSet<_>>().len() == 4,
                "systemic v4 body mapping must name four distinct actual leaves"
            );
            ensure!(
                m.ticks
                    .windows(2)
                    .all(|w| w[0].donor_tick < w[1].donor_tick
                        && w[0].target_tick < w[1].target_tick),
                "systemic v4 mapped ticks are not strictly ordered"
            );
            let owner_key = (m.target_entity, m.target_class, m.target_serial);
            let actor_owners = group
                .owners
                .iter()
                .filter(|o| actor_key(&o.actor) == owner_key)
                .collect::<Vec<_>>();
            ensure!(!actor_owners.is_empty() && m.ticks.iter().all(|t| actor_owners.iter().any(|o|
                (o.first..=o.last).contains(&t.target_tick))),
                "systemic v4 mapped body tick is outside actual per-actor ownership/source-life intervals");
            for owner in &actor_owners {
                let owned_ticks = m
                    .ticks
                    .iter()
                    .filter(|t| (owner.first..=owner.last).contains(&t.target_tick))
                    .collect::<Vec<_>>();
                let span = owner
                    .last
                    .checked_sub(owner.first)
                    .and_then(|v| v.checked_add(1))
                    .context("systemic v4 owner interval length overflow")?;
                let count = usize::try_from(span)?;
                ensure!(
                    owned_ticks.len() == count
                        && owned_ticks
                            .first()
                            .is_some_and(|t| t.target_tick == owner.first)
                        && owned_ticks
                            .last()
                            .is_some_and(|t| t.target_tick == owner.last)
                        && owned_ticks.windows(2).all(|w| {
                            w[0].target_tick.checked_add(1) == Some(w[1].target_tick)
                                && w[0].donor_tick.checked_add(1) == Some(w[1].donor_tick)
                        }),
                    "systemic v4 donor schedule does not cover every owned tick contiguously"
                );
            }
            for tick in &m.ticks {
                ensure!(
                    (group.owned_first..=group.owned_last).contains(&tick.target_tick),
                    "systemic v4 mapping writes outside its group's owned interval"
                );
                touched.insert((m.target_entity, m.target_class, m.target_serial));
                for path in &m.target_paths {
                    ensure!(
                        seen_write.insert((tick.target_tick, m.target_entity, path.clone())),
                        "systemic v4 duplicate field/tick ownership"
                    );
                }
            }
        }
    }
    intervals.sort_by_key(|x| (x.0, x.1));
    ensure!(
        intervals.windows(2).all(|w| w[0].1 < w[1].0),
        "systemic v4 owned intervals overlap; resolve packet/capture ownership before mapping"
    );

    let mut covered_groups = BTreeSet::new();
    let mut expected_global_seams = BTreeSet::new();
    for island in &c.islands {
        ensure!(
            island.first <= island.last && !island.groups.is_empty(),
            "systemic v4 coverage island is empty"
        );
        let mut members = island
            .groups
            .iter()
            .map(|id| {
                let group = c
                    .groups
                    .iter()
                    .find(|g| &g.id == id)
                    .context("systemic v4 island names unknown group")?;
                ensure!(
                    covered_groups.insert(id.clone()),
                    "systemic v4 group belongs to multiple islands"
                );
                Ok(group)
            })
            .collect::<Result<Vec<_>>>()?;
        members.sort_by_key(|g| (g.owned_first, g.owned_last));
        ensure!(
            members.first().unwrap().owned_first == island.first
                && members.last().unwrap().owned_last == island.last
                && members
                    .windows(2)
                    .all(|w| w[0].owned_last.checked_add(1) == Some(w[1].owned_first)),
            "systemic v4 island is not the exact union of contiguous owned groups"
        );
        expected_global_seams.insert(
            island
                .last
                .checked_add(1)
                .context("systemic v4 seam tick overflow")?,
        );
    }
    ensure!(
        covered_groups == ids,
        "systemic v4 group omitted from coverage islands"
    );

    // Every contiguous per-actor ownership island gets exactly one reset at
    // its first unowned tick. This also handles actor death/source-life gaps
    // inside a global round island without resetting unrelated actors.
    let mut expected_actor_seams = BTreeSet::new();
    for (actor, spans) in &mut owner_intervals {
        spans.sort_unstable();
        let mut merged: Vec<(i32, i32)> = Vec::new();
        for span in spans.iter().copied() {
            if let Some(last) = merged.last_mut() {
                ensure!(
                    last.1 < span.0,
                    "systemic v4 per-actor ownership intervals overlap"
                );
                if last.1.checked_add(1) == Some(span.0) {
                    last.1 = span.1;
                    continue;
                }
                expected_actor_seams.insert((
                    actor.0,
                    actor.1,
                    actor.2,
                    last.1
                        .checked_add(1)
                        .context("systemic v4 actor seam overflow")?,
                ));
            }
            merged.push(span);
        }
        if let Some(last) = merged.last() {
            expected_actor_seams.insert((
                actor.0,
                actor.1,
                actor.2,
                last.1
                    .checked_add(1)
                    .context("systemic v4 actor seam overflow")?,
            ));
        }
    }
    let mut seams = BTreeSet::new();
    for seam in &c.restore_seams {
        ensure!(
            seam.reason == "first_unowned_tick_after_actor_body_coverage"
                && (0..0x7fff_ffff).contains(&seam.tick),
            "systemic v4 reset seam reason/tick is invalid"
        );
        let actors = seam.actors.iter().map(actor_key).collect::<BTreeSet<_>>();
        ensure!(
            actors.len() == seam.actors.len() && actors.iter().all(|a| touched.contains(a)),
            "systemic v4 seam actors are duplicated or have no borrowed body state"
        );
        for actor in &seam.actors {
            ensure!(
                seams.insert((actor.entity, actor.class, actor.serial, seam.tick)),
                "systemic v4 actor seam duplicated"
            );
            ensure!(
                c.groups
                    .iter()
                    .flat_map(|g| &g.mappings)
                    .filter(
                        |m| (m.target_entity, m.target_class, m.target_serial) == actor_key(actor)
                    )
                    .flat_map(|m| &m.ticks)
                    .all(|t| t.target_tick < seam.tick),
                "systemic v4 actor reset seam is not after its owned writes"
            );
        }
        ensure!(
            !seen_write.iter().any(|(tick, entity, _)| *tick == seam.tick
                && seam.actors.iter().any(|a| a.entity == *entity)),
            "systemic v4 reset collides with an owned body write"
        );
    }
    ensure!(
        seams == expected_actor_seams,
        "systemic v4 actor coverage lacks its exact unowned restore seam"
    );
    ensure!(
        expected_global_seams
            .iter()
            .all(|t| c.restore_seams.iter().any(|s| s.tick == *t)),
        "systemic v4 global coverage island lacks a represented actor restore seam"
    );
    Ok(())
}

#[cfg(test)]
mod contract_tests_v4 {
    use super::*;

    fn actor(entity: i32, serial: u32) -> SystemicBodyV4Actor {
        SystemicBodyV4Actor {
            entity,
            class: 41,
            serial,
        }
    }

    fn mapping(
        target: &SystemicBodyV4Actor,
        first: i32,
        last: i32,
        donor_first: i32,
    ) -> BorrowedBodyMapping {
        BorrowedBodyMapping {
            donor_entity: 423,
            donor_class: 45,
            donor_serial: 2,
            target_entity: target.entity,
            target_class: target.class,
            target_serial: target.serial,
            donor_paths: vec![vec![9, 7], vec![9, 16], vec![9, 17], vec![9, 18]],
            target_paths: vec![vec![12, 7], vec![12, 48], vec![12, 49], vec![12, 50]],
            ticks: (first..=last)
                .map(|offset| BorrowedBodyTick {
                    donor_tick: donor_first + offset - first,
                    target_tick: offset,
                })
                .collect(),
        }
    }

    fn group(
        id: &str,
        actor: &SystemicBodyV4Actor,
        first: i32,
        last: i32,
        donor_first: i32,
    ) -> SystemicBodyV4Group {
        SystemicBodyV4Group {
            id: id.to_owned(),
            donor: "offline-donor.dem".to_owned(),
            donor_sha256: "B".repeat(64),
            owned_first: first,
            owned_last: last,
            owners: vec![SystemicBodyV4OwnerInterval {
                actor: actor.clone(),
                first,
                last,
            }],
            mappings: vec![mapping(actor, first, last, donor_first)],
        }
    }

    fn valid_contract() -> SystemicBodyV4Contract {
        let pawn = actor(95, 3);
        SystemicBodyV4Contract {
            schema: "survey-derived-generated-body-contract.v4".to_owned(),
            target_sha256: "A".repeat(64),
            survey_path: "survey.json".to_owned(),
            survey_sha256: "C".repeat(64),
            coverage_contract_path: "coverage.json".to_owned(),
            coverage_contract_sha256: "D".repeat(64),
            roster: vec![pawn.clone()],
            groups: vec![group("capture-a", &pawn, 10, 12, 100)],
            islands: vec![SystemicBodyV4Island {
                first: 10,
                last: 12,
                groups: vec!["capture-a".to_owned()],
            }],
            restore_seams: vec![SystemicBodyV4Seam {
                tick: 13,
                reason: "first_unowned_tick_after_actor_body_coverage".to_owned(),
                actors: vec![pawn],
            }],
        }
    }

    fn valid_v2_sources() -> (SystemicBodyV4Contract, Value, Value) {
        let pawn = actor(95, 3);
        let mut contract = valid_contract();
        contract.groups = vec![group("prior-round-tail", &pawn, 2, 12, 100)];
        contract.islands = vec![SystemicBodyV4Island {
            first: 2,
            last: 12,
            groups: vec!["prior-round-tail".to_owned()],
        }];
        contract.restore_seams = vec![SystemicBodyV4Seam {
            tick: 13,
            reason: "first_unowned_tick_after_actor_body_coverage".to_owned(),
            actors: vec![pawn],
        }];
        let survey = serde_json::json!({
            "schema": "upgrader-survey.v1", "protocol": 14055,
            "player_pawn_class_id": 41, "public_to_native_tick_offset": 136667,
            "pawn_entities": [95], "alive_spans": {"95": [[1, 30]]}
        });
        let required = serde_json::json!({
            "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_angRotation": [[12,7]],
            "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_flRootBoneOffset_x": [[12,48]],
            "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_flRootBoneOffset_y": [[12,49]],
            "CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_flRootBoneOffset_z": [[12,50]],
            "<vector>": [[12,59]]
        });
        let coverage = serde_json::json!({
            "schema": "survey-derived-generated-body-coverage.v2",
            "acceptance_passed": false, "native_capture_or_graft_performed": false,
            "survey": {"path": "survey.json", "sha256": "C".repeat(64)},
            "tick_offset": 136667, "pawn_class_id": 41, "pawn_roster": [95],
            "coverage_groups": [{
                "group_id": "prior-round-tail", "owned_first": 2, "owned_last": 12,
                "source_alive": {"95": [[2,12]]}
            }],
            "continuous_body_islands": [{
                "first": 2, "last": 12, "groups": ["prior-round-tail"]
            }],
            "restore_seams": [{"tick": 13}],
            "target_base": {"sha256": "A".repeat(64), "schema": {
                "protocol": 14055, "player_pawn_class_id": 41,
                "body_path": 12, "dynamic_field": 59,
                "required_class_paths": required
            }},
            "startup_baseline": {
                "first": 0, "last": 1, "owner": "target-candidate-baseline",
                "donor_body_writes": false,
                "ticks": [
                    {"tick": 0, "pack_status": "not represented by prior AG2P",
                     "body_claim": false, "write": false},
                    {"tick": 1, "pack_status": "all source roster records absent and zero-filled",
                     "body_claim": false, "write": false}
                ],
                "source_events_and_history": "retained from original pinned source files",
                "source_history_authority": {"survey": {"path": "survey.json", "sha256": "C".repeat(64)}},
                "full_source_roster": [95]
            },
            "startup_boundary_check": {
                "required": true, "kind": "actual-candidate-readback",
                "public_tick": 1, "native_tick": 136668, "actors": [95],
                "pawn_class_id": 41,
                "required_fields": ["entity", "class", "serial", "full_handle", "model",
                    "m_angRotation_raw_hex", "model_state_root_offsets_raw_hex",
                    "root_offset_reset_serial_raw_hex"],
                "requires_closed_native_session": true,
                "status": "required; no native boundary result is represented by this plan"
            }
        });
        (contract, survey, coverage)
    }

    #[test]
    fn accepts_well_formed_structural_contract_without_claiming_native_proof() {
        assert!(validate_systemic_body_v4_contract(&valid_contract()).is_ok());
    }

    #[test]
    fn rejects_owner_interval_with_missing_owned_tick() {
        let mut contract = valid_contract();
        contract.groups[0].owners[0].last = 11;
        let error = validate_systemic_body_v4_contract(&contract).unwrap_err();
        assert!(error
            .to_string()
            .contains("outside actual per-actor ownership"));
    }

    #[test]
    fn rejects_overlapping_capture_ownership_intervals() {
        let mut contract = valid_contract();
        let second = actor(143, 4);
        contract.roster.push(second.clone());
        contract
            .groups
            .push(group("capture-b", &second, 12, 14, 200));
        let error = validate_systemic_body_v4_contract(&contract).unwrap_err();
        assert!(error.to_string().contains("owned intervals overlap"));
    }

    #[test]
    fn accepts_v2_startup_baseline_and_separate_pending_candidate_readback() {
        let (contract, survey, coverage) = valid_v2_sources();
        assert!(validate_systemic_body_v4_sources(
            &contract,
            &survey,
            &coverage,
            &"C".repeat(64),
            &"D".repeat(64)
        )
        .is_ok());
    }

    #[test]
    fn rejects_v2_startup_baseline_that_claims_body_writes() {
        let (contract, survey, mut coverage) = valid_v2_sources();
        coverage["startup_baseline"]["donor_body_writes"] = Value::Bool(true);
        let error = validate_systemic_body_v4_sources(
            &contract,
            &survey,
            &coverage,
            &"C".repeat(64),
            &"D".repeat(64),
        )
        .unwrap_err();
        assert!(error.to_string().contains("startup baseline ownership"));
    }

    #[test]
    fn rejects_v2_boundary_tick_mismatch_or_seam_collision() {
        let (contract, survey, mut coverage) = valid_v2_sources();
        coverage["startup_boundary_check"]["native_tick"] = Value::from(136669);
        let error = validate_systemic_body_v4_sources(
            &contract,
            &survey,
            &coverage,
            &"C".repeat(64),
            &"D".repeat(64),
        )
        .unwrap_err();
        assert!(error.to_string().contains("candidate-boundary metadata"));

        let (contract, survey, mut coverage) = valid_v2_sources();
        coverage["restore_seams"][0]["tick"] = Value::from(1);
        let error = validate_systemic_body_v4_sources(
            &contract,
            &survey,
            &coverage,
            &"C".repeat(64),
            &"D".repeat(64),
        )
        .unwrap_err();
        assert!(error
            .to_string()
            .contains("outside donor writes and restore seams"));
    }
}

/// Mint reset authority only from a closed actual native boundary result joined
/// to its exact plan, contract, candidate, and two-pass raw rows. A boolean flag
/// such as `native_zero_qualified` is deliberately insufficient.
pub fn qualify_systemic_body_v4_native_boundaries(
    c: &SystemicBodyV4Contract,
    receipt: &Value,
    plan: &Value,
    qualification: &Value,
    candidate_sha256: &str,
    receipt_sha256: &str,
    plan_sha256: &str,
    contract_sha256: &str,
) -> Result<SystemicBodyV4NativeProof> {
    validate_systemic_body_v4_contract(c)?;
    ensure!(
        c.target_sha256.eq_ignore_ascii_case(candidate_sha256)
            && receipt["schema"] == "generated-body-native-boundary-run.v4"
            && receipt["normal_owned_cleanup"] == true
            && receipt["acceptance"] == false
            && receipt["native_calls"].as_i64() == Some(0)
            && receipt["process_memory_writes"].as_i64() == Some(0)
            && receipt["images"].as_i64() == Some(0),
        "systemic v4 native boundary receipt is absent, unclosed, or outside read-only scope"
    );
    ensure!(
        plan["schema"] == "generated-body-native-boundary-plan.v4"
            && receipt["plan_sha256"]
                .as_str()
                .is_some_and(|h| h.eq_ignore_ascii_case(plan_sha256))
            && receipt["contract_sha256"]
                .as_str()
                .is_some_and(|h| h.eq_ignore_ascii_case(contract_sha256))
            && qualification["schema"] == "generated-body-native-boundary-qualification.v4"
            && qualification["candidate_sha256"]
                .as_str()
                .is_some_and(|h| h.eq_ignore_ascii_case(candidate_sha256))
            && qualification["receipt_sha256"]
                .as_str()
                .is_some_and(|h| h.eq_ignore_ascii_case(receipt_sha256))
            && qualification["plan_sha256"]
                .as_str()
                .is_some_and(|h| h.eq_ignore_ascii_case(plan_sha256))
            && qualification["contract_sha256"]
                .as_str()
                .is_some_and(|h| h.eq_ignore_ascii_case(contract_sha256))
            && qualification["qualification_sources"]
                .as_object()
                .is_some_and(|m| !m.is_empty())
            && qualification["acceptance"] == false,
        "systemic v4 actual result/plan/qualification pins or verifier-source pins differ"
    );

    let mut expected = BTreeMap::new();
    for seam in &c.restore_seams {
        for actor in &seam.actors {
            expected.insert((actor.entity, seam.tick), actor);
        }
    }
    let cases = receipt["cases"]
        .as_array()
        .context("systemic v4 native boundary cases absent")?;
    let planned = plan["cases"]
        .as_array()
        .context("systemic v4 planned native boundaries absent")?;
    let qualified = qualification["rows"]
        .as_array()
        .context("systemic v4 replayed boundary rows absent")?;
    ensure!(
        cases.len() == expected.len()
            && planned.len() == cases.len()
            && qualified.len() == expected.len()
            && cases.iter().zip(planned).all(|(c, p)| &c["case"] == p),
        "systemic v4 native boundary case count or plan join differs"
    );
    let mut seen = BTreeSet::new();
    for case in cases {
        let tick = i32::try_from(i64_field(&case["case"], "public_tick", "public tick")?)?;
        let entity = i32::try_from(i64_field(&case["case"], "target_entity", "target entity")?)?;
        let actor = *expected
            .get(&(entity, tick))
            .context("systemic v4 native sample is not an exact restore seam")?;
        ensure!(
            seen.insert((entity, tick))
                && case["case"]["candidate_sha256"]
                    .as_str()
                    .is_some_and(|h| h.eq_ignore_ascii_case(candidate_sha256))
                && case["cleanup"]["normal_finish"] == true
                && case["cleanup"]["config_restored"] == true
                && case["owned_exit_code"].as_i64() == Some(0),
            "systemic v4 boundary sample is not uniquely closed against the candidate"
        );
        let raw = &case["words"]["raw"];
        ensure!(
            raw["before"] == raw["after"]
                && raw["before"] == raw["engine_pause_two_pass"]["before"]
                && raw["after"] == raw["engine_pause_two_pass"]["after"],
            "systemic v4 native raw boundary is not stable across both reads"
        );
        let rows = raw["before"]
            .as_array()
            .context("systemic v4 native boundary raw rows absent")?;
        let matches = rows
            .iter()
            .filter(|r| r["entity"].as_i64() == Some(entity as i64))
            .collect::<Vec<_>>();
        ensure!(
            matches.len() == 1,
            "systemic v4 native boundary lacks exactly one actor row"
        );
        let row = matches[0];
        let handle = (actor.serial as u64) << 15 | actor.entity as u64;
        let offsets = hex_words(&row["model_state_root_offsets_raw_hex"], 3, "root offsets")?;
        let angles = hex_words(&row["m_angRotation_raw_hex"], 3, "angles")?;
        ensure!(
            row["class_id"].as_u64() == Some(actor.class as u64)
                && row["serial"].as_u64() == Some(actor.serial as u64)
                && row["full_handle"].as_u64() == Some(handle)
                && row["identity"]["handle"].as_u64() == Some(handle)
                && offsets == vec![0, 0, 0]
                && angles.iter().all(|bits| f32::from_bits(*bits).is_finite()),
            "systemic v4 native row generation or positive-zero fields differ from target actor"
        );
        let qrows = qualified
            .iter()
            .filter(|r| {
                r["entity"].as_i64() == Some(entity as i64)
                    && r["public_tick"].as_i64() == Some(tick as i64)
            })
            .collect::<Vec<_>>();
        ensure!(
            qrows.len() == 1
                && qrows[0]["serial"].as_u64() == Some(actor.serial as u64)
                && qrows[0]["full_handle"].as_u64() == Some(handle)
                && qrows[0]["model"] == row["model"]
                && qrows[0]["XYZ_raw_hex"] == row["model_state_root_offsets_raw_hex"]
                && qrows[0]["native_angles_raw_hex"] == row["m_angRotation_raw_hex"],
            "systemic v4 replayed row is not the exact observed actual native boundary row"
        );
    }
    ensure!(
        seen.len() == expected.len(),
        "systemic v4 actual native boundary proof is incomplete"
    );
    Ok(SystemicBodyV4NativeProof {
        candidate_sha256: candidate_sha256.to_owned(),
        qualified: expected
            .iter()
            .map(|(&(entity, tick), a)| (entity, tick, a.class, a.serial))
            .collect(),
    })
}

/// Create the exact schedule. The shared reader enforces flattened descriptor,
/// decoder, quantizer, encoded-bit, and donor-lifetime equivalence per write.
pub fn borrow_systemic_generated_body_state_v4(
    target: &[u8],
    donors: &[Vec<u8>],
    c: &SystemicBodyV4Contract,
    proof: &SystemicBodyV4NativeProof,
) -> Result<Vec<ScheduledFieldWrite>> {
    validate_systemic_body_v4_contract(c)?;
    ensure!(
        digest(target).eq_ignore_ascii_case(&c.target_sha256)
            && digest(target).eq_ignore_ascii_case(&proof.candidate_sha256)
            && donors.len() == c.groups.len(),
        "systemic v4 target/proof/donor scope differs"
    );
    let mut writes = Vec::new();
    for (group, donor) in c.groups.iter().zip(donors) {
        ensure!(
            digest(donor).eq_ignore_ascii_case(&group.donor_sha256),
            "systemic v4 donor bytes changed"
        );
        writes.extend(borrow_generated_body_state(target, donor, &group.mappings)?);
    }
    let index = index::DemoIndex::build(target)?;
    let boundary = BoundaryBuilder::new(target, &index)?;
    for seam in &c.restore_seams {
        for actor in &seam.actors {
            ensure!(
                proof
                    .qualified
                    .contains(&(actor.entity, seam.tick, actor.class, actor.serial)),
                "systemic v4 native proof lacks this actor's exact restore seam"
            );
            let source = c
                .groups
                .iter()
                .flat_map(|g| g.mappings.iter())
                .find(|m| (m.target_entity, m.target_class, m.target_serial) == actor_key(actor))
                .context("systemic v4 reset actor lacks an admitted donor mapping")?;
            ensure!(
                source.target_paths.len() == 4 && source.donor_paths.len() == 4,
                "systemic v4 reset mapping does not cover full body state"
            );
            let mut names = Vec::new();
            for path in &source.target_paths {
                let name = field_name(super::generated_body::restore_leaf(
                    &boundary.classes,
                    actor.class,
                    path,
                )?)
                .rsplit('.')
                .next()
                .context("systemic v4 reset field name absent")?
                .to_owned();
                names.push(name);
            }
            ensure!(
                names.iter().collect::<BTreeSet<_>>().len() == 4
                    && names.iter().any(|n| n == "m_angRotation"),
                "systemic v4 reset needs four unique body fields including rotation"
            );
            for i in 0..4 {
                let angle = names[i] == "m_angRotation";
                let one = BorrowedBodyMapping {
                    donor_entity: if angle {
                        actor.entity
                    } else {
                        source.donor_entity
                    },
                    donor_class: if angle {
                        actor.class
                    } else {
                        source.donor_class
                    },
                    donor_serial: if angle {
                        actor.serial
                    } else {
                        source.donor_serial
                    },
                    target_entity: actor.entity,
                    target_class: actor.class,
                    target_serial: actor.serial,
                    donor_paths: vec![if angle {
                        source.target_paths[i].clone()
                    } else {
                        source.donor_paths[i].clone()
                    }],
                    target_paths: vec![source.target_paths[i].clone()],
                    ticks: vec![BorrowedBodyTick {
                        donor_tick: if angle {
                            seam.tick
                        } else {
                            source.ticks[0].donor_tick
                        },
                        target_tick: seam.tick,
                    }],
                };
                writes.extend(if angle {
                    borrow_generated_body_state(target, target, &[one])?
                } else {
                    generated_body::borrow_baseline_root_zeros(
                        target,
                        &donors[c
                            .groups
                            .iter()
                            .position(|g| g.mappings.iter().any(|m| std::ptr::eq(m, source)))
                            .context("systemic v4 reset donor group absent")?],
                        &[one],
                    )?
                });
            }
        }
    }
    let mut scheduled = BTreeSet::new();
    for w in &writes {
        ensure!(
            scheduled.insert((w.tick, w.entity_id, w.field_path.clone())),
            "systemic v4 final schedule contains duplicate field/tick writes"
        );
    }
    // Restore rows must refer to the exact live target generation at the seam.
    for seam in &c.restore_seams {
        for actor in &seam.actors {
            ensure!(
                scheduled
                    .iter()
                    .filter(|(tick, entity, _)| *tick == seam.tick && *entity == actor.entity)
                    .count()
                    == 4,
                "systemic v4 restore did not produce exactly four unique fields for its actor"
            );
        }
    }
    Ok(writes)
}
