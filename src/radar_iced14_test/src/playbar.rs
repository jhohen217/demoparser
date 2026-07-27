//! Playbar widget for scrubbing through round replay

use iced::widget::{button, checkbox, container, row, slider, text, Column};
use iced::{Element, Length};

#[derive(Debug, Clone)]
pub enum Message {
    TogglePlayback,
    SetPlaybackSpeed(f32),
    ScrubTimeline(usize),
    Tick,
    TogglePlayerLock,
    ToggleCamLock,
    Zoom(f32),
    Pan((f32, f32)),
}

pub struct PlaybarState {
    pub playing: bool,
    pub current_tick_idx: usize,
    pub total_ticks: usize,
    pub playback_speed: f32,
    pub player_lock: bool,
    pub cam_lock: bool,
}

impl PlaybarState {
    pub fn new() -> Self {
        Self {
            playing: false,
            current_tick_idx: 0,
            total_ticks: 0,
            playback_speed: 1.0,
            player_lock: false,
            cam_lock: false,
        }
    }

    pub fn set_total_ticks(&mut self, total: usize) {
        self.total_ticks = total;
        if self.current_tick_idx >= total && total > 0 {
            self.current_tick_idx = total - 1;
        }
    }

    pub fn advance_tick(&mut self) {
        if self.playing && self.total_ticks > 0 {
            self.current_tick_idx += 1;
            if self.current_tick_idx >= self.total_ticks {
                self.current_tick_idx = 0; // Loop
            }
        }
    }

    pub fn reset(&mut self) {
        self.playing = false;
        self.current_tick_idx = 0;
        self.total_ticks = 0;
    }
}

impl Default for PlaybarState {
    fn default() -> Self {
        Self::new()
    }
}

/// Create playbar view
pub fn view(state: &PlaybarState) -> Element<'_, Message> {
    if state.total_ticks == 0 {
        return container(
            text("No replay data loaded")
                .size(14)
        )
        .padding(10)
        .width(Length::Fill)
        .into();
    }

    // Play/Pause button
    let play_pause_btn = button(
        text(if state.playing { "⏸" } else { "▶" })
            .size(16)
    )
    .on_press(Message::TogglePlayback)
    .padding([6, 12]);

    // Speed buttons
    let speed_05x = button(text("0.5x").size(12))
        .on_press(Message::SetPlaybackSpeed(0.5))
        .padding([5, 8]);

    let speed_1x = button(text("1x").size(12))
        .on_press(Message::SetPlaybackSpeed(1.0))
        .padding([5, 8]);

    let speed_2x = button(text("2x").size(12))
        .on_press(Message::SetPlaybackSpeed(2.0))
        .padding([5, 8]);

    let speed_4x = button(text("4x").size(12))
        .on_press(Message::SetPlaybackSpeed(4.0))
        .padding([5, 8]);

    // Tick info
    let tick_info = text(format!(
        "Tick: {} / {} ({:.1}s / {:.1}s)",
        state.current_tick_idx + 1,
        state.total_ticks,
        (state.current_tick_idx as f32) / 64.0,
        (state.total_ticks as f32) / 64.0
    ))
    .size(13);

    // Camera lock checkboxes with labels
    let player_lock_checkbox = row![
        checkbox(state.player_lock)
            .on_toggle(|_| Message::TogglePlayerLock),
        text("Player Lock").size(13)
    ]
    .spacing(5)
    .align_y(iced::Alignment::Center);

    let cam_lock_checkbox = row![
        checkbox(state.cam_lock)
            .on_toggle(|_| Message::ToggleCamLock),
        text("Cam Lock").size(13)
    ]
    .spacing(5)
    .align_y(iced::Alignment::Center);

    // Timeline slider - use f64 for iced 0.14
    let slider_widget = if state.total_ticks > 0 {
        slider(
            0.0..=(state.total_ticks.saturating_sub(1) as f64),
            state.current_tick_idx as f64,
            |value| Message::ScrubTimeline(value as usize),
        )
        .step(1.0)
        .width(Length::Fill)
    } else {
        slider(0.0..=0.0, 0.0, |_| Message::ScrubTimeline(0))
            .step(1.0)
            .width(Length::Fill)
    };

    // Controls row
    let controls = row![
        play_pause_btn,
        speed_05x,
        speed_1x,
        speed_2x,
        speed_4x,
        tick_info,
        player_lock_checkbox,
        cam_lock_checkbox,
    ]
    .spacing(10)
    .padding([8, 12]);

    // Timeline row
    let timeline_row = container(slider_widget)
        .padding([0, 12])
        .width(Length::Fill);

    // Combine into column
    let content = Column::new()
        .push(controls)
        .push(timeline_row)
        .width(Length::Fill)
        .spacing(5);

    container(content)
        .width(Length::Fill)
        .padding(8)
        .into()
}
