//! Playbar widget for scrubbing through round replay

use crate::radar_view::RadarView;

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

    pub fn ui(&mut self, ui: &mut egui::Ui, radar_view: &mut RadarView) {
        if self.total_ticks == 0 {
            ui.label("No replay data loaded");
            return;
        }

        ui.horizontal(|ui| {
            // Play/Pause button
            let play_pause_text = if self.playing { "⏸" } else { "▶" };
            if ui.button(play_pause_text).clicked() {
                self.playing = !self.playing;
            }

            ui.separator();

            // Speed buttons
            if ui.button("0.5x").clicked() {
                self.playback_speed = 0.5;
            }
            if ui.button("1x").clicked() {
                self.playback_speed = 1.0;
            }
            if ui.button("2x").clicked() {
                self.playback_speed = 2.0;
            }
            if ui.button("4x").clicked() {
                self.playback_speed = 4.0;
            }

            ui.separator();

            // Tick info
            ui.label(format!(
                "Tick: {} / {} ({:.1}s / {:.1}s)",
                self.current_tick_idx + 1,
                self.total_ticks,
                (self.current_tick_idx as f32) / 64.0,
                (self.total_ticks as f32) / 64.0
            ));

            ui.separator();

            // Camera lock controls
            ui.checkbox(&mut self.player_lock, "Player Lock");
            ui.checkbox(&mut self.cam_lock, "Cam Lock");

            ui.separator();

            // View controls
            if ui.button("Reset View").clicked() {
                radar_view.reset_view();
            }

            ui.label(format!("Zoom: {:.1}x", radar_view.zoom_level));
        });

        // Timeline slider
        ui.add_space(5.0);
        let slider = egui::Slider::new(&mut self.current_tick_idx, 0..=self.total_ticks.saturating_sub(1))
            .show_value(false);
        
        if ui.add(slider).changed() {
            radar_view.set_current_tick(self.current_tick_idx);
        }
    }
}

impl Default for PlaybarState {
    fn default() -> Self {
        Self::new()
    }
}
