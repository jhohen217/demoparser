//! Main radar application

use crate::npz_loader::NpzData;
use crate::playbar::PlaybarState;
use crate::radar_config::RadarConfig;
use crate::radar_view::RadarView;
use std::path::Path;
use std::sync::Arc;
use std::time::Duration;

pub struct RadarApp {
    radar_view: RadarView,
    playbar: PlaybarState,
    npz_data: Option<Arc<NpzData>>,
    last_frame_time: std::time::Instant,
}

impl RadarApp {
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        // Enable dark mode
        cc.egui_ctx.set_visuals(egui::Visuals::dark());
        
        let mut app = RadarApp {
            radar_view: RadarView::new(),
            playbar: PlaybarState::new(),
            npz_data: None,
            last_frame_time: std::time::Instant::now(),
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

                // Try to load radar image
                let radar_image_path = Path::new("radar").join(format!("{}_radar_psd.png", map_name));
                if let Err(e) = app.radar_view.load_radar_image(&radar_image_path, &cc.egui_ctx) {
                    eprintln!("⚠ Failed to load radar image: {}", e);
                }
            }
            Err(e) => {
                eprintln!("✗ Failed to load NPZ: {}", e);
                eprintln!("  Make sure the file exists at: {}", npz_path.display());
            }
        }

        app
    }
}

impl eframe::App for RadarApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        // Handle playback timing
        if self.playbar.playing {
            let now = std::time::Instant::now();
            let elapsed = now.duration_since(self.last_frame_time);
            
            // Calculate target frame time based on playback speed
            // Assuming 64 ticks per second in source data
            let base_frame_time = Duration::from_secs_f32(1.0 / 64.0);
            let target_frame_time = base_frame_time.div_f32(self.playbar.playback_speed);
            
            if elapsed >= target_frame_time {
                self.playbar.advance_tick();
                self.radar_view.set_current_tick(self.playbar.current_tick_idx);
                self.last_frame_time = now;
            }
            
            // Request repaint for smooth playback
            ctx.request_repaint();
        }

        // Main layout
        egui::CentralPanel::default().show(ctx, |ui| {
            ui.vertical(|ui| {
                // Radar view (takes most of the space)
                let available_height = ui.available_height();
                let radar_height = available_height - 100.0; // Reserve space for playbar
                
                ui.allocate_ui_with_layout(
                    egui::vec2(ui.available_width(), radar_height),
                    egui::Layout::top_down(egui::Align::Center),
                    |ui| {
                        self.radar_view.ui(ui, &self.playbar);
                    },
                );

                ui.add_space(5.0);
                ui.separator();

                // Playbar controls at the bottom
                self.playbar.ui(ui, &mut self.radar_view);
            });
        });
    }
}
