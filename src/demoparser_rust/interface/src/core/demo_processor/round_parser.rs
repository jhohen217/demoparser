use crate::core::demo_processor::types::RoundInfo;
use parser::parse_demo::DemoOutput;
use parser::second_pass::game_events::GameEvent;
use parser::second_pass::variants::Variant;

#[derive(Debug)]
struct RoundStart {
    tick: i32,
    total_rounds_played: Option<i32>,
}

#[derive(Debug)]
struct RoundEnd {
    tick: i32,
    round: Option<i32>,
    total_rounds_played: Option<i32>,
    winner: Option<String>,
    reason: Option<String>,
    warmup: bool,
}

fn field<'a>(event: &'a GameEvent, name: &str) -> Option<&'a Variant> {
    event
        .fields
        .iter()
        .find(|field| field.name == name)
        .and_then(|field| field.data.as_ref())
}

fn integer_field(event: &GameEvent, name: &str) -> Option<i32> {
    match field(event, name)? {
        Variant::I32(value) => Some(*value),
        Variant::U32(value) => i32::try_from(*value).ok(),
        Variant::U64(value) => i32::try_from(*value).ok(),
        Variant::String(value) => value.parse().ok(),
        _ => None,
    }
}

fn event_tick(event: &GameEvent) -> i32 {
    integer_field(event, "tick").unwrap_or(event.tick)
}

fn is_warmup(event: &GameEvent) -> bool {
    matches!(field(event, "is_warmup_period"), Some(Variant::Bool(true)))
}

/// `winner` arrives in two shapes depending on demo patch: newer demos emit the
/// parser's synthesised `round_end` with a "T"/"CT" string, older ones emit the native
/// game event with the raw team number (2 = T, 3 = CT).
///
/// When a round has no winning side (draw, game_start, ...) the parser has no entry in
/// its reason->winner table and falls back to stringifying the *reason code*. That is not
/// a winner, so it must not be passed through as one.
fn winner(event: &GameEvent) -> Option<String> {
    match field(event, "winner")? {
        Variant::String(value) => match value.as_str() {
            "2" | "T" => Some("T".to_string()),
            "3" | "CT" => Some("CT".to_string()),
            _ => None,
        },
        Variant::I32(2) | Variant::U32(2) => Some("T".to_string()),
        Variant::I32(3) | Variant::U32(3) => Some("CT".to_string()),
        _ => None,
    }
}

fn reason(event: &GameEvent) -> Option<String> {
    match field(event, "reason")? {
        Variant::String(value) => Some(value.clone()),
        Variant::I32(value) => Some(reason_name(*value).to_string()),
        Variant::U32(value) => i32::try_from(*value)
            .ok()
            .map(|value| reason_name(value).to_string()),
        _ => None,
    }
}

/// Older demos emit the raw win-reason code. Resolve it through the core parser's own
/// table so both demo shapes yield identical strings rather than two tables that drift.
fn reason_name(reason: i32) -> &'static str {
    parser::maps::ROUND_WIN_REASON
        .get(&reason)
        .copied()
        .unwrap_or("unknown")
}

fn is_non_playable_reason(reason: Option<&str>) -> bool {
    matches!(reason, Some("game_start" | "still_in_progress"))
}

fn build_rounds(events: &[GameEvent]) -> Result<Vec<RoundInfo>, String> {
    let mut round_starts: Vec<RoundStart> = events
        .iter()
        .filter(|event| event.name == "round_start" && !is_warmup(event))
        .map(|event| RoundStart {
            tick: event_tick(event),
            total_rounds_played: integer_field(event, "total_rounds_played"),
        })
        .collect();
    let mut freeze_ticks: Vec<i32> = events
        .iter()
        .filter(|event| event.name == "round_freeze_end" && !is_warmup(event))
        .map(event_tick)
        .collect();
    // `round_announce_match_start` (fired at live round 1 freeze_end) and
    // `begin_new_match` (fired on match start/restart) separate any pre-live knife
    // round or aborted start from the real live match. Guard on `total_rounds_played <= 0`
    // (when present) so mid-match events can never be misread as a match restart.
    let mut match_start_markers: Vec<i32> = events
        .iter()
        .filter(|event| {
            matches!(
                event.name.as_str(),
                "round_announce_match_start" | "begin_new_match"
            ) && !is_warmup(event)
                && integer_field(event, "total_rounds_played").is_none_or(|trp| trp <= 0)
        })
        .map(event_tick)
        .collect();
    let mut round_ends: Vec<RoundEnd> = events
        .iter()
        .filter(|event| event.name == "round_end")
        .map(|event| RoundEnd {
            tick: event_tick(event),
            round: integer_field(event, "round"),
            total_rounds_played: integer_field(event, "total_rounds_played"),
            winner: winner(event),
            reason: reason(event),
            warmup: is_warmup(event),
        })
        .filter(|event| !event.warmup && !is_non_playable_reason(event.reason.as_deref()))
        .collect();

    round_starts.sort_by_key(|event| event.tick);
    freeze_ticks.sort_unstable();
    match_start_markers.sort_unstable();
    round_ends.sort_by_key(|event| event.tick);

    if round_ends.is_empty() {
        return Err("No non-warmup round_end events found in demo".to_string());
    }

    // Use the latest live match-start marker that still has at least one playable
    // round_end after it; anything at or before that marker belongs to a knife round
    // or pre-live false start.
    let live_match_start_tick = match_start_markers
        .iter()
        .copied()
        .filter(|marker| round_ends.iter().any(|end| end.tick > *marker))
        .max();

    let mut previous_end: Option<i32> = None;
    let mut live_round_ends: Vec<RoundEnd> = Vec::with_capacity(round_ends.len());
    for round_end in round_ends {
        if live_match_start_tick.is_some_and(|marker| round_end.tick <= marker) {
            previous_end = Some(round_end.tick);
            continue;
        }
        live_round_ends.push(round_end);
    }

    if live_round_ends.is_empty() {
        return Err("No non-warmup round_end events found in demo".to_string());
    }

    // When `total_rounds_played` is unavailable (e.g., synthetic fixtures), detect
    // 0-based `m_nRoundEndCount` (`Some(0), Some(1), ...`) so `Some(0)` and `Some(1)`
    // do not both map to round 1.
    let zero_based_round_field = live_round_ends
        .iter()
        .all(|event| event.total_rounds_played.is_none())
        && live_round_ends.iter().any(|event| event.round == Some(0));

    let mut rounds: Vec<RoundInfo> = Vec::with_capacity(live_round_ends.len());

    for round_end in live_round_ends {
        let lower_bound = previous_end.unwrap_or(i32::MIN);
        let matched_start = round_starts
            .iter()
            .filter(|start| start.tick > lower_bound && start.tick <= round_end.tick)
            .max_by_key(|start| start.tick);
        let start_tick = matched_start
            .map(|start| start.tick)
            .unwrap_or_else(|| previous_end.map_or(0, |tick| tick.saturating_add(1)));
        let freeze_end = freeze_ticks
            .iter()
            .copied()
            .filter(|tick| *tick >= start_tick && *tick <= round_end.tick)
            .max()
            .unwrap_or(start_tick);

        previous_end = Some(round_end.tick);
        if start_tick >= round_end.tick {
            continue;
        }

        // Prefer `total_rounds_played` over `m_nRoundEndCount` (`round_end.round`),
        // because `m_nRoundEndCount` does not reset after knife rounds or restarts and
        // may be 0-based. On modern synthesized `round_end` events (`round` present),
        // `total_rounds_played` has already incremented (1-based). On legacy native
        // `round_end` events (`round` absent), it increments at `round_officially_ended`
        // (0-based, equal to `round_start.total_rounds_played`).
        let authoritative_round = match round_end.total_rounds_played {
            Some(end_trp) => match matched_start.and_then(|start| start.total_rounds_played) {
                Some(start_trp) if end_trp > start_trp && end_trp > 0 => Some(end_trp),
                Some(start_trp) if end_trp == start_trp && end_trp >= 0 => {
                    end_trp.checked_add(1)
                }
                Some(_) if end_trp > 0 => Some(end_trp),
                Some(_) => Some(1),
                None => {
                    if round_end.round.is_some() {
                        Some(if end_trp > 0 { end_trp } else { 1 })
                    } else if end_trp >= 0 {
                        end_trp.checked_add(1)
                    } else {
                        None
                    }
                }
            },
            None => round_end.round.and_then(|round| {
                if zero_based_round_field && round >= 0 {
                    round.checked_add(1)
                } else if round > 0 {
                    Some(round)
                } else {
                    None
                }
            }),
        };

        let next_ordinal = rounds.last().map_or(1, |last| last.round.saturating_add(1));
        let round_number = authoritative_round.unwrap_or(next_ordinal).max(1);

        // A match restart (e.g., after a knife round without a match-start event) or
        // round-backup restore resets/rewinds the round number; discard the superseded
        // round(s) so round numbers remain unique and strictly increasing.
        if rounds.last().is_some_and(|last| round_number <= last.round) {
            rounds.retain(|existing| existing.round < round_number);
        }

        rounds.push(RoundInfo {
            next_start_tick: None,
            round: round_number,
            start_tick,
            end_tick: round_end.tick,
            freeze_end,
            winner: round_end.winner.unwrap_or_else(|| "UNKNOWN".to_string()),
            win_reason: round_end.reason.unwrap_or_else(|| "unknown".to_string()),
        });
    }

    if rounds.is_empty() {
        return Err("No valid non-warmup rounds found in demo".to_string());
    }

    // Populate `next_start_tick` from the earliest observed non-warmup `round_start`
    // after each round's `end_tick`, clamped to the next retained round's `start_tick`
    // so post-round windows never overlap a subsequent round or an aborted restart.
    for idx in 0..rounds.len() {
        let end_tick = rounds[idx].end_tick;
        let next_round_start = rounds.get(idx + 1).map(|next| next.start_tick);
        let observed_next_start = round_starts
            .iter()
            .map(|start| start.tick)
            .find(|&tick| tick > end_tick);
        rounds[idx].next_start_tick = match (observed_next_start, next_round_start) {
            (Some(obs), Some(next)) => Some(obs.min(next)),
            (Some(obs), None) => Some(obs),
            (None, Some(next)) if next > end_tick => Some(next),
            _ => None,
        };
    }

    Ok(rounds)
}

pub fn parse_round_info_from_output(output: &DemoOutput) -> Result<Vec<RoundInfo>, String> {
    build_rounds(&output.game_events)
}

#[cfg(test)]
mod tests {
    use super::*;
    use parser::second_pass::game_events::EventField;

    fn event(name: &str, tick: i32, fields: Vec<(&str, Variant)>) -> GameEvent {
        GameEvent {
            name: name.to_string(),
            fields: fields
                .into_iter()
                .map(|(name, value)| EventField {
                    name: name.to_string(),
                    data: Some(value),
                })
                .collect(),
            tick,
        }
    }

    #[test]
    fn uses_authoritative_round_fields_and_timings() {
        let events = vec![
            event("round_start", 100, vec![]),
            event("round_freeze_end", 250, vec![]),
            event(
                "round_end",
                900,
                vec![
                    ("round", Variant::U32(1)),
                    ("winner", Variant::String("CT".to_string())),
                    ("reason", Variant::String("t_killed".to_string())),
                ],
            ),
        ];

        let rounds = build_rounds(&events).unwrap();
        assert_eq!(rounds.len(), 1);
        assert_eq!(rounds[0].round, 1);
        assert_eq!(rounds[0].start_tick, 100);
        assert_eq!(rounds[0].freeze_end, 250);
        assert_eq!(rounds[0].end_tick, 900);
        assert_eq!(rounds[0].winner, "CT");
        assert_eq!(rounds[0].win_reason, "t_killed");
    }

    #[test]
    fn ignores_warmup_events_and_accepts_legacy_numeric_fields() {
        let events = vec![
            event(
                "round_start",
                10,
                vec![("is_warmup_period", Variant::Bool(true))],
            ),
            event(
                "round_end",
                50,
                vec![
                    ("is_warmup_period", Variant::Bool(true)),
                    ("winner", Variant::I32(2)),
                    ("reason", Variant::I32(9)),
                ],
            ),
            event("round_start", 100, vec![]),
            event("round_freeze_end", 200, vec![]),
            event(
                "round_end",
                800,
                vec![("winner", Variant::I32(2)), ("reason", Variant::I32(9))],
            ),
        ];

        let rounds = build_rounds(&events).unwrap();
        assert_eq!(rounds.len(), 1);
        assert_eq!(rounds[0].round, 1);
        assert_eq!(rounds[0].winner, "T");
        assert_eq!(rounds[0].win_reason, "ct_killed");
    }

    #[test]
    fn discards_knife_round_before_match_restart_and_avoids_duplicate_round_one() {
        // Reproduces Wildcard_vs_DENDELE / FACEIT knife-round shape:
        // - Knife round ends with m_nRoundEndCount old=0 (or 1) and total_rounds_played=1
        // - Warmup/restart resets total_rounds_played to 0 and fires round_announce_match_start
        // - Live pistol round 1 ends with m_nRoundEndCount old=1 (or 2) and total_rounds_played=1
        // - Live round 2 ends with m_nRoundEndCount old=2 (or 3) and total_rounds_played=2
        let events = vec![
            event("round_start", 71, vec![("total_rounds_played", Variant::I32(0))]),
            event("round_freeze_end", 711, vec![("total_rounds_played", Variant::I32(0))]),
            event(
                "round_announce_match_start",
                711,
                vec![("total_rounds_played", Variant::I32(0))],
            ),
            event(
                "round_end",
                3435,
                vec![
                    ("round", Variant::U32(0)),
                    ("total_rounds_played", Variant::I32(1)),
                    ("winner", Variant::String("T".to_string())),
                    ("reason", Variant::String("ct_killed".to_string())),
                ],
            ),
            event(
                "round_start",
                3600,
                vec![
                    ("is_warmup_period", Variant::Bool(true)),
                    ("total_rounds_played", Variant::I32(0)),
                ],
            ),
            event("round_start", 4101, vec![("total_rounds_played", Variant::I32(0))]),
            event("begin_new_match", 4104, vec![("total_rounds_played", Variant::I32(0))]),
            event("round_freeze_end", 5381, vec![("total_rounds_played", Variant::I32(0))]),
            event(
                "round_announce_match_start",
                5381,
                vec![("total_rounds_played", Variant::I32(0))],
            ),
            event(
                "round_end",
                9246,
                vec![
                    ("round", Variant::U32(1)),
                    ("total_rounds_played", Variant::I32(1)),
                    ("winner", Variant::String("T".to_string())),
                    ("reason", Variant::String("ct_killed".to_string())),
                ],
            ),
            event("round_start", 9566, vec![("total_rounds_played", Variant::I32(1))]),
            event("round_freeze_end", 10846, vec![("total_rounds_played", Variant::I32(1))]),
            event(
                "round_end",
                16000,
                vec![
                    ("round", Variant::U32(2)),
                    ("total_rounds_played", Variant::I32(2)),
                    ("winner", Variant::String("CT".to_string())),
                    ("reason", Variant::String("t_killed".to_string())),
                ],
            ),
        ];

        let rounds = build_rounds(&events).unwrap();
        assert_eq!(rounds.len(), 2);
        assert_eq!(rounds[0].round, 1);
        assert_eq!(rounds[0].start_tick, 4101);
        assert_eq!(rounds[0].freeze_end, 5381);
        assert_eq!(rounds[0].end_tick, 9246);
        assert_eq!(rounds[0].next_start_tick, Some(9566));
        assert_eq!(rounds[1].round, 2);
        assert_eq!(rounds[1].start_tick, 9566);
        assert_eq!(rounds[1].freeze_end, 10846);
        assert_eq!(rounds[1].end_tick, 16000);
        assert_eq!(rounds[1].next_start_tick, None);
    }

    #[test]
    fn discards_knife_round_via_total_rounds_played_reset_even_without_match_start_event() {
        let events = vec![
            event("round_start", 10, vec![("total_rounds_played", Variant::I32(0))]),
            event("round_freeze_end", 100, vec![("total_rounds_played", Variant::I32(0))]),
            event(
                "round_end",
                3000,
                vec![
                    ("round", Variant::U32(1)),
                    ("total_rounds_played", Variant::I32(1)),
                    ("winner", Variant::String("T".to_string())),
                ],
            ),
            event("round_start", 4000, vec![("total_rounds_played", Variant::I32(0))]),
            event("round_freeze_end", 5280, vec![("total_rounds_played", Variant::I32(0))]),
            event(
                "round_end",
                9000,
                vec![
                    ("round", Variant::U32(2)),
                    ("total_rounds_played", Variant::I32(1)),
                    ("winner", Variant::String("CT".to_string())),
                ],
            ),
            event("round_start", 9320, vec![("total_rounds_played", Variant::I32(1))]),
            event(
                "round_end",
                14000,
                vec![
                    ("round", Variant::U32(3)),
                    ("total_rounds_played", Variant::I32(2)),
                    ("winner", Variant::String("CT".to_string())),
                ],
            ),
        ];

        let rounds = build_rounds(&events).unwrap();
        assert_eq!(rounds.iter().map(|r| r.round).collect::<Vec<_>>(), vec![1, 2]);
        assert_eq!(rounds[0].start_tick, 4000);
        assert_eq!(rounds[0].end_tick, 9000);
        assert_eq!(rounds[0].next_start_tick, Some(9320));
        assert_eq!(rounds[1].start_tick, 9320);
        assert_eq!(rounds[1].end_tick, 14000);
    }

    #[test]
    fn zero_based_round_field_without_total_rounds_played_never_duplicates_round_one() {
        let events = vec![
            event("round_start", 100, vec![]),
            event("round_end", 900, vec![("round", Variant::U32(0))]),
            event("round_start", 1200, vec![]),
            event("round_end", 2000, vec![("round", Variant::U32(1))]),
            event("round_start", 2300, vec![]),
            event("round_end", 3000, vec![("round", Variant::U32(2))]),
        ];

        let rounds = build_rounds(&events).unwrap();
        assert_eq!(rounds.iter().map(|r| r.round).collect::<Vec<_>>(), vec![1, 2, 3]);
    }

    #[test]
    fn preserves_mid_match_round_numbers_and_legacy_native_round_end_offsets() {
        // Mid-match modern clip (synthesized round_end: total_rounds_played already incremented)
        let mid_match = vec![
            event("round_start", 0, vec![("total_rounds_played", Variant::I32(14))]),
            event("round_freeze_end", 2, vec![("total_rounds_played", Variant::I32(14))]),
            event(
                "round_end",
                3788,
                vec![
                    ("round", Variant::U32(16)),
                    ("total_rounds_played", Variant::I32(15)),
                    ("winner", Variant::String("CT".to_string())),
                ],
            ),
        ];
        let rounds = build_rounds(&mid_match).unwrap();
        assert_eq!(rounds.len(), 1);
        assert_eq!(rounds[0].round, 15);

        // Legacy native round_end (no `round` field; total_rounds_played is 0-based at round_end)
        let legacy = vec![
            event("round_start", 100, vec![("total_rounds_played", Variant::I32(0))]),
            event(
                "round_end",
                900,
                vec![
                    ("total_rounds_played", Variant::I32(0)),
                    ("winner", Variant::I32(2)),
                    ("reason", Variant::I32(9)),
                ],
            ),
            event("round_start", 1300, vec![("total_rounds_played", Variant::I32(1))]),
            event(
                "round_end",
                2100,
                vec![
                    ("total_rounds_played", Variant::I32(1)),
                    ("winner", Variant::I32(3)),
                    ("reason", Variant::I32(8)),
                ],
            ),
        ];
        let rounds = build_rounds(&legacy).unwrap();
        assert_eq!(rounds.iter().map(|r| r.round).collect::<Vec<_>>(), vec![1, 2]);
    }
}
