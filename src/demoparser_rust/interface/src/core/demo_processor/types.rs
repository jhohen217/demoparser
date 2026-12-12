//! Data types for demo processing
//!
//! This module contains all the data structures used in demo processing.

use serde::{Deserialize, Serialize};

/// Demo info struct
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DemoInfo {
    /// Demo name
    pub demo_name: String,
    /// Demo path
    pub demo_path: String,
    /// Map name
    pub map_name: String,
    /// Game version extracted from game directory
    pub game_version: String,
    /// Tick rate
    pub tick_rate: f32,
    /// Playback ticks
    pub playback_ticks: i32,
    /// Playback time in seconds
    pub playback_time: f32,
    /// Demo protocol
    pub demo_protocol: i32,
    /// Network protocol
    pub network_protocol: i32,
    /// Server name
    pub server_name: String,
    /// Client name
    pub client_name: String,
    /// Game directory
    pub game_directory: String,
}

/// Player info struct
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlayerInfo {
    /// Player index
    pub index: i32,
    /// Player name
    pub name: String,
    /// Player SteamID
    pub steamid: String,
    /// Player team
    pub team: String,
}

/// Default post-round tail ticks when a round has no following `round_start`
/// (matches `demo_writer::DEFAULT_TAIL_TICKS`).
pub const DEFAULT_POST_ROUND_TAIL_TICKS: i32 = 447;

/// Round info struct
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RoundInfo {
    pub next_start_tick: Option<i32>,
    /// Round number
    pub round: i32,
    /// Round start tick
    pub start_tick: i32,
    /// Round end tick
    pub end_tick: i32,
    /// Round freeze end tick
    pub freeze_end: i32,
    /// Round winner
    pub winner: String,
    /// Round win reason
    pub win_reason: String,
}

impl RoundInfo {
    /// Inclusive end tick of this round's playable + post-round gameplay window.
    ///
    /// Preserves post-win gameplay up to, but excluding, the next round's start tick
    /// (`next_start_tick - 1`), or extends by `DEFAULT_POST_ROUND_TAIL_TICKS` on the
    /// final round of the match. Matches `collection_processor::round_replay_window`
    /// and `demo_writer::round_tick_window`.
    pub fn post_round_end_tick(&self, next_round_start: Option<i32>) -> i32 {
        let next_start = match (
            self.next_start_tick.filter(|&tick| tick > self.end_tick),
            next_round_start.filter(|&tick| tick > self.end_tick),
        ) {
            (Some(a), Some(b)) => Some(a.min(b)),
            (Some(a), None) => Some(a),
            (None, Some(b)) => Some(b),
            (None, None) => None,
        };
        next_start
            .map(|tick| tick.saturating_sub(1).max(self.end_tick))
            .unwrap_or_else(|| self.end_tick.saturating_add(DEFAULT_POST_ROUND_TAIL_TICKS))
    }
}
