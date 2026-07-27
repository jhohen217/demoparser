//! Main radar application

use crate::npz_loader::NpzData;
use crate::playbar::{self, PlaybarState};
use crate::radar_config::RadarConfig;
use crate::radar_view::RadarView;
use iced::widget::{column, container};
use iced::{Element, Length, Subscription, Task, Theme};
use std::path::Path;
use std::sync::Arc;

pub struct RadarApp {
    radar_view: RadarView,
    playbar: PlaybarState,
    npz_data: Option<Arc<NpzData>>,
}

#[derive(Debug, Clone)]
pub enum Message {
    Playbar(playbar::Message),
}

impl RadarApp {
    pub fn new() -> (Self, Task<Message>) {
        let mut app = RadarApp {
            radar_view: RadarView::new(),
            playbar: PlaybarState::new(),
            npz_data: None,
        };

        // Load data on startup
        println!("Loading NPZ data...");
        let npz_path = Path::new("data/ACE_1-0acee85c-0fa6-4689-b3ea-1785c1c006dd_4.npz");
        
        match NpzData::load_from_file(npz_path) {
            Ok(data) => {
                println!("✓ NPZ loaded: {} ticks, {} players, map: {}", 
                    data.frames.len(), data.num_players(), data.map_name);
                
                let data_arc = Arc::new(data);
                app.npz_data = Some(data_arc.clone());
                app.radar_view.set_npz_data(Some(data_arc.clone()));
                app.playbar.set_total_ticks(data_arc.frames.len());
                
                let map_name = &data_arc.map_name;
                let radar_config_path = Path::new("radar").join(format!("{}.txt", map_name));
                
                match RadarConfig::from_file(&radar_config_path) {
                    Ok(config) => {
                        println!("✓ Radar config loaded: {} (pos_x={}, pos_y={}, scale={})",
                            config.map_name, config.pos_x, config.pos_y, config.scale);
                        app.radar_view.set_radar_config(Some(config));
                    }
                    Err(e) => {
                        eprintln!("⚠ Failed to load radar config: {}", e);
                        eprintln!("  Using dynamic coordinate scaling instead");
                    }
                }
            }
            Err(e) => {
                eprintln!("✗ Failed to load NPZ: {}", e);
                eprintln!("  Make sure the file exists at: {}", npz_path.display());
            }
        }

        (app, Task::none())
    }
}

pub fn title(_state: &RadarApp) -> String {
    String::from("Radar Test - iced 0.14")
}

pub fn update(state: &mut RadarApp, message: Message) -> Task<Message> {
    match message {
        Message::Playbar(playbar_msg) => {
            match playbar_msg {
                playbar::Message::TogglePlayback => {
                    state.playbar.playing = !state.playbar.playing;
                }
                playbar::Message::SetPlaybackSpeed(speed) => {
                    state.playbar.playback_speed = speed;
                }
                playbar::Message::ScrubTimeline(tick_idx) => {
                    state.playbar.current_tick_idx = tick_idx;
                    state.radar_view.set_current_tick(tick_idx);
                }
                playbar::Message::Tick => {
                    state.playbar.advance_tick();
                    state.radar_view.set_current_tick(state.playbar.current_tick_idx);
                }
                playbar::Message::TogglePlayerLock => {
                    state.playbar.player_lock = !state.playbar.player_lock;
                    state.radar_view.set_player_lock(state.playbar.player_lock);
                }
                playbar::Message::ToggleCamLock => {
                    state.playbar.cam_lock = !state.playbar.cam_lock;
                    state.radar_view.set_cam_lock(state.playbar.cam_lock);
                }
                playbar::Message::Zoom(delta) => {
                    state.radar_view.adjust_zoom(delta);
                }
                playbar::Message::Pan(offset) => {
                    state.radar_view.adjust_pan(offset);
                }
            }
        }
    }

    Task::none()
}

pub fn view(state: &RadarApp) -> Element<'_, Message> {
    let radar = state.radar_view.view().map(Message::Playbar);
    let controls = playbar::view(&state.playbar).map(Message::Playbar);

    let content = column![radar, controls]
        .width(Length::Fill)
        .height(Length::Fill);

    container(content)
        .width(Length::Fill)
        .height(Length::Fill)
        .into()
}

pub fn subscription(_state: &RadarApp) -> Subscription<Message> {
    // TODO: Add time subscription for playback once we verify base app works
    // The iced 0.14 time API may have changed
    Subscription::none()
}

pub fn theme(_state: &RadarApp) -> Theme {
    Theme::Dark
}
