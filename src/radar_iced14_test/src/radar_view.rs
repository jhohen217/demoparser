//! Radar view canvas widget for displaying player positions on map

use crate::npz_loader::{NpzData, PlayerBounds};
use crate::radar_config::RadarConfig;
use iced::mouse::{Cursor, ScrollDelta};
use iced::widget::canvas::{self, Cache, Canvas, Frame, Geometry, Path, Stroke};
use iced::widget::{container, image, mouse_area, stack, Image};
use iced::{Color, Element, Length, Point, Rectangle, Renderer, Size, Vector};
use std::sync::Arc;
use std::path::Path as FilePath;

/// Represents the shooting state for player marker border styling
#[derive(Debug, Clone, Copy, PartialEq)]
enum ShotState {
    None,
    Miss,
    Hit,
    Kill,
}

pub struct RadarView {
    cache: Cache,
    npz_data: Option<Arc<NpzData>>,
    radar_config: Option<RadarConfig>,
    current_tick_idx: usize,
    player_bounds: Option<PlayerBounds>,
    map_name: Option<String>,
    radar_image_handle: Option<image::Handle>,
    zoom_level: f32,
    pan_offset: (f32, f32),
    player_lock: bool,
    cam_lock: bool,
    drag_start: Option<Point>,
}

impl RadarView {
    pub fn new() -> Self {
        Self {
            cache: Cache::new(),
            npz_data: None,
            radar_config: None,
            current_tick_idx: 0,
            player_bounds: None,
            map_name: None,
            radar_image_handle: None,
            zoom_level: 1.0,
            pan_offset: (0.0, 0.0),
            player_lock: false,
            cam_lock: false,
            drag_start: None,
        }
    }

    pub fn set_npz_data(&mut self, data: Option<Arc<NpzData>>) {
        self.player_bounds = data.as_ref().and_then(|d| d.calculate_player_bounds());
        self.npz_data = data;
        self.cache.clear();
    }

    pub fn set_radar_config(&mut self, config: Option<RadarConfig>) {
        // Load radar image when config is set
        if let Some(ref cfg) = config {
            let image_path = FilePath::new("radar").join(format!("{}_radar_psd.png", cfg.map_name));
            if image_path.exists() {
                println!("Loading radar image: {}", image_path.display());
                self.radar_image_handle = Some(image::Handle::from_path(&image_path));
            } else {
                eprintln!("⚠ Radar image not found: {}", image_path.display());
                self.radar_image_handle = None;
            }
        } else {
            self.radar_image_handle = None;
        }
        
        self.radar_config = config;
        self.cache.clear();
    }

    pub fn set_current_tick(&mut self, tick_idx: usize) {
        if self.current_tick_idx != tick_idx {
            self.current_tick_idx = tick_idx;
            self.cache.clear();
        }
    }

    pub fn set_player_lock(&mut self, locked: bool) {
        self.player_lock = locked;
        if !locked {
            // Reset pan when unlocking
            self.pan_offset = (0.0, 0.0);
        }
        self.cache.clear();
    }

    pub fn set_cam_lock(&mut self, locked: bool) {
        self.cam_lock = locked;
        self.cache.clear();
    }

    pub fn adjust_zoom(&mut self, delta: f32) {
        self.zoom_level = (self.zoom_level + delta).clamp(0.1, 10.0);
        self.cache.clear();
    }

    pub fn adjust_pan(&mut self, offset: (f32, f32)) {
        if !self.player_lock {
            self.pan_offset.0 += offset.0;
            self.pan_offset.1 += offset.1;
            self.cache.clear();
        }
    }

    pub fn view(&self) -> Element<'_, crate::playbar::Message> {
        let canvas = Canvas::new(self)
            .width(Length::Fill)
            .height(Length::Fill);

        // Layer radar image behind canvas if available
        let content: Element<'_, crate::playbar::Message> = if let Some(ref handle) = self.radar_image_handle {
            let radar_img = Image::new(handle.clone())
                .width(Length::Fill)
                .height(Length::Fill)
                .content_fit(iced::ContentFit::Contain);
            
            stack![radar_img, canvas].into()
        } else {
            canvas.into()
        };

        // Wrap in mouse_area for scroll wheel zoom support
        mouse_area(content)
            .on_scroll(|delta| {
                let zoom_delta = match delta {
                    ScrollDelta::Lines { y, .. } => y * 0.1,
                    ScrollDelta::Pixels { y, .. } => y * 0.01,
                };
                crate::playbar::Message::Zoom(zoom_delta)
            })
            .into()
    }
}

impl canvas::Program<crate::playbar::Message> for RadarView {
    type State = ();

    fn draw(
        &self,
        _state: &Self::State,
        renderer: &Renderer,
        _theme: &iced::Theme,
        bounds: Rectangle,
        _cursor: Cursor,
    ) -> Vec<Geometry> {
        let geometry = self.cache.draw(renderer, bounds.size(), |frame| {
            let size = bounds.width.min(bounds.height);
            let offset_x = (bounds.width - size) / 2.0;
            let offset_y = (bounds.height - size) / 2.0;
            frame.translate(Vector::new(offset_x, offset_y));
            
            // Only draw dark background if no radar image is loaded
            if self.radar_image_handle.is_none() {
                let background = Path::rectangle(Point::ORIGIN, Size::new(size, size));
                frame.fill(&background, Color::from_rgb(0.1, 0.1, 0.1));
                self.draw_grid(frame, size);
            }

            if let Some(npz_data) = &self.npz_data {
                self.draw_shoot_lines(frame, npz_data, self.radar_config.as_ref(), size);
                self.draw_players(frame, npz_data, self.radar_config.as_ref(), size);
                
                if self.current_tick_idx < npz_data.frames.len() {
                    let tick = npz_data.frames[self.current_tick_idx];
                    self.draw_tick_info(frame, tick, self.current_tick_idx, npz_data.frames.len(), size);
                }
            }
        });

        vec![geometry]
    }
}

impl RadarView {
    fn draw_grid(&self, frame: &mut Frame, size: f32) {
        let grid_color = Color::from_rgba(0.5, 0.5, 0.5, 0.1);
        let grid_spacing = 100.0;
        let num_lines = (size / grid_spacing) as usize;

        for i in 0..=num_lines {
            let pos = i as f32 * grid_spacing;
            let v_line = Path::line(Point::new(pos, 0.0), Point::new(pos, size));
            frame.stroke(&v_line, Stroke::default().with_color(grid_color).with_width(1.0));
            
            let h_line = Path::line(Point::new(0.0, pos), Point::new(size, pos));
            frame.stroke(&h_line, Stroke::default().with_color(grid_color).with_width(1.0));
        }
    }

    fn world_to_radar_dynamic(&self, world_x: f32, world_y: f32, canvas_size: f32) -> (f32, f32) {
        if let Some(bounds) = &self.player_bounds {
            let (center_x, center_y) = bounds.center();
            let (width, height) = bounds.dimensions();
            
            let padding_factor = 1.3;
            let padded_width = width * padding_factor;
            let padded_height = height * padding_factor;
            let max_dimension = padded_width.max(padded_height);
            let scale = if max_dimension > 0.0 { canvas_size / max_dimension } else { 1.0 };
            
            let radar_x = ((world_x - center_x) * scale) + (canvas_size / 2.0);
            let radar_y = ((center_y - world_y) * scale) + (canvas_size / 2.0);
            
            (radar_x, radar_y)
        } else {
            let default_scale = canvas_size / 5000.0;
            let radar_x = (world_x * default_scale) + (canvas_size / 2.0);
            let radar_y = (-world_y * default_scale) + (canvas_size / 2.0);
            (radar_x, radar_y)
        }
    }

    /// Apply camera transformations (zoom, pan, player lock, cam lock) to world coordinates
    fn apply_camera_transform(&self, world_x: f32, world_y: f32, npz_data: &NpzData, radar_config: Option<&RadarConfig>, size: f32) -> (f32, f32) {
        // Get base radar coordinates
        let (mut radar_x, mut radar_y) = if let Some(config) = radar_config {
            config.world_to_radar(world_x, world_y, size)
        } else {
            self.world_to_radar_dynamic(world_x, world_y, size)
        };

        let center = size / 2.0;

        // Get killer position and angle for camera lock
        let (killer_pos, killer_yaw) = if self.player_lock || self.cam_lock {
            let killer_idx = npz_data.player_meta.iter()
                .position(|meta| meta.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid));
            
            if let Some(idx) = killer_idx {
                let pos = npz_data.get_player_position(self.current_tick_idx, idx);
                let yaw = npz_data.get_player_angles(self.current_tick_idx, idx)
                    .map(|(_, y)| y);
                (pos, yaw)
            } else {
                (None, None)
            }
        } else {
            (None, None)
        };

        // Apply cam lock rotation (rotate around killer position)
        if self.cam_lock {
            if let (Some((kx, ky, _)), Some(yaw)) = (killer_pos, killer_yaw) {
                // Get killer position in radar coordinates
                let (killer_radar_x, killer_radar_y) = if let Some(config) = radar_config {
                    config.world_to_radar(kx, ky, size)
                } else {
                    self.world_to_radar_dynamic(kx, ky, size)
                };

                // Translate to killer-centric coordinates
                let rel_x = radar_x - killer_radar_x;
                let rel_y = radar_y - killer_radar_y;

                // Rotate by -yaw (so the killer always faces "up")
                let angle = yaw.to_radians();
                let cos_a = angle.cos();
                let sin_a = angle.sin();
                
                let rotated_x = rel_x * cos_a + rel_y * sin_a;
                let rotated_y = -rel_x * sin_a + rel_y * cos_a;

                radar_x = rotated_x + killer_radar_x;
                radar_y = rotated_y + killer_radar_y;
            }
        }

        // Apply player lock (center on killer)
        let effective_pan = if self.player_lock {
            if let Some((kx, ky, _)) = killer_pos {
                let (killer_radar_x, killer_radar_y) = if let Some(config) = radar_config {
                    config.world_to_radar(kx, ky, size)
                } else {
                    self.world_to_radar_dynamic(kx, ky, size)
                };
                
                // Offset to center killer
                (center - killer_radar_x, center - killer_radar_y)
            } else {
                (0.0, 0.0)
            }
        } else {
            self.pan_offset
        };

        // Apply zoom (scale around center)
        let zoom_offset_x = (radar_x - center) * self.zoom_level;
        let zoom_offset_y = (radar_y - center) * self.zoom_level;
        radar_x = center + zoom_offset_x;
        radar_y = center + zoom_offset_y;

        // Apply pan
        radar_x += effective_pan.0;
        radar_y += effective_pan.1;

        (radar_x, radar_y)
    }

    fn draw_players(&self, frame: &mut Frame, npz_data: &NpzData, radar_config: Option<&RadarConfig>, size: f32) {
        let num_players = npz_data.num_players();

        for player_idx in 0..num_players {
            let player_alive = npz_data.get_player_position(self.current_tick_idx, player_idx).is_some();
            
            if player_alive {
                if let Some((x, y, _z)) = npz_data.get_player_position(self.current_tick_idx, player_idx) {
                    let (radar_x, radar_y) = self.apply_camera_transform(x, y, npz_data, radar_config, size);

                    if radar_x < -10.0 || radar_x > size + 10.0 || radar_y < -10.0 || radar_y > size + 10.0 {
                        continue;
                    }

                    let player_meta = npz_data.get_player_meta(player_idx);
                    let is_killer = player_meta.map(|m| {
                        m.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid)
                    }).unwrap_or(false);

                    let killer_team = npz_data.player_meta.iter()
                        .find(|m| m.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid))
                        .map(|m| m.team.as_str());
                    
                    let mut color = if let Some(meta) = player_meta {
                        self.get_team_color(&meta.team, is_killer, false)
                    } else {
                        Color::from_rgb(0.5, 0.5, 0.5) 
                    };
                    
                    if !is_killer {
                        let is_teammate = player_meta.as_ref()
                            .and_then(|m| killer_team.map(|kt| m.team == kt))
                            .unwrap_or(false);
                        
                        color.a = if is_teammate { 0.5 } else { 0.25 };
                    }

                    let view_yaw = npz_data.get_player_angles(self.current_tick_idx, player_idx)
                        .map(|(_, yaw)| yaw)
                        .unwrap_or(0.0);

                    let marker_size = size * 0.012;
                    let shot_state = if is_killer {
                        self.get_killer_shot_state(npz_data, self.current_tick_idx, player_idx)
                    } else {
                        ShotState::None
                    };
                    
                    self.draw_triangle_marker(frame, radar_x, radar_y, marker_size, view_yaw, color, is_killer, shot_state);
                }
            } else {
                let search_start = if self.current_tick_idx > 0 { self.current_tick_idx - 1 } else { 0 };
                let mut last_pos = None;
                for tick_idx in (0..=search_start).rev() {
                    if let Some(pos) = npz_data.get_player_position(tick_idx, player_idx) {
                        if pos.0.abs() > 1.0 || pos.1.abs() > 1.0 {
                            last_pos = Some(pos);
                            break;
                        }
                    }
                }
                
                if let Some((x, y, _z)) = last_pos {
                    let (radar_x, radar_y) = self.apply_camera_transform(x, y, npz_data, radar_config, size);

                    if radar_x < -10.0 || radar_x > size + 10.0 || radar_y < -10.0 || radar_y > size + 10.0 {
                        continue;
                    }

                    let player_meta = npz_data.get_player_meta(player_idx);
                    let is_killer = player_meta.map(|m| {
                        m.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid)
                    }).unwrap_or(false);
                    
                    let killer_team = npz_data.player_meta.iter()
                        .find(|m| m.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid))
                        .map(|m| m.team.as_str());
                    
                    let mut color = if let Some(meta) = player_meta {
                        self.get_team_color(&meta.team, is_killer, true)
                    } else {
                        Color::from_rgba(0.5, 0.5, 0.5, 0.5)
                    };
                    
                    if is_killer {
                        color.a = 0.15;
                    } else {
                        let is_enemy_of_killer = player_meta.as_ref()
                            .and_then(|m| killer_team.map(|kt| m.team != kt))
                            .unwrap_or(false);
                        
                        if is_enemy_of_killer {
                            color.a = 0.40;
                        }
                    }

                    let marker_size = size * 0.008;
                    self.draw_x_marker(frame, radar_x, radar_y, marker_size, color);
                }
            }
        }
    }

    fn draw_triangle_marker(&self, frame: &mut Frame, x: f32, y: f32, size: f32, yaw: f32, color: Color, is_killer: bool, shot_state: ShotState) {
        let angle = (-yaw).to_radians();
        let cos_a = angle.cos();
        let sin_a = angle.sin();

        let (border_color, border_width) = match shot_state {
            ShotState::None => {
                let bright_r = (color.r * 1.3).min(1.0);
                let bright_g = (color.g * 1.3).min(1.0);
                let bright_b = (color.b * 1.3).min(1.0);
                (Color::from_rgb(bright_r, bright_g, bright_b), 1.2)
            },
            ShotState::Miss => (Color::from_rgb(0.9, 0.9, 0.9), 2.0),
            ShotState::Hit => (Color::from_rgb(0.7, 0.0, 0.0), 2.0),
            ShotState::Kill => (Color::from_rgb(1.0, 0.0, 0.0), 2.5),
        };

        let border_expansion = (border_width - 1.2) * 0.5;
        let effective_size = size + border_expansion;

        let tip_dist = effective_size * 1.2;
        let base_dist = effective_size * 0.6;
        let base_width = effective_size * 0.7;

        let p1_local = (tip_dist, 0.0);
        let p2_local = (-base_dist, -base_width);
        let p3_local = (-base_dist, base_width);

        let p1_x = x + (p1_local.0 * cos_a - p1_local.1 * sin_a);
        let p1_y = y + (p1_local.0 * sin_a + p1_local.1 * cos_a);
        
        let p2_x = x + (p2_local.0 * cos_a - p2_local.1 * sin_a);
        let p2_y = y + (p2_local.0 * sin_a + p2_local.1 * cos_a);
        
        let p3_x = x + (p3_local.0 * cos_a - p3_local.1 * sin_a);
        let p3_y = y + (p3_local.0 * sin_a + p3_local.1 * cos_a);

        let mut path_builder = canvas::path::Builder::new();
        path_builder.move_to(Point::new(p1_x, p1_y));
        path_builder.line_to(Point::new(p2_x, p2_y));
        path_builder.line_to(Point::new(p3_x, p3_y));
        path_builder.close();
        let triangle = path_builder.build();

        frame.fill(&triangle, color);

        if is_killer {
            let glow_color = Color { r: color.r, g: color.g, b: color.b, a: 0.4 };
            frame.stroke(&triangle, Stroke::default().with_color(glow_color).with_width(2.5));
        }

        frame.stroke(&triangle, Stroke::default().with_color(border_color).with_width(border_width));
        
        if is_killer {
            let halo_color = match shot_state {
                ShotState::None => Color::from_rgb(190.0/255.0, 190.0/255.0, 190.0/255.0),
                ShotState::Miss => Color::from_rgb(1.0, 1.0, 1.0),
                ShotState::Hit => Color::from_rgb(0.7, 0.0, 0.0),
                ShotState::Kill => Color::from_rgb(1.0, 0.0, 0.0),
            };
            
            let gap_size = 3.0;
            let halo_expansion = border_width + gap_size;
            let halo_size = effective_size + halo_expansion;
            
            let halo_tip_dist = halo_size * 1.2;
            let halo_base_dist = halo_size * 0.6;
            let halo_base_width = halo_size * 0.7;
            
            let h1_local = (halo_tip_dist, 0.0);
            let h2_local = (-halo_base_dist, -halo_base_width);
            let h3_local = (-halo_base_dist, halo_base_width);
            
            let h1_x = x + (h1_local.0 * cos_a - h1_local.1 * sin_a);
            let h1_y = y + (h1_local.0 * sin_a + h1_local.1 * cos_a);
            
            let h2_x = x + (h2_local.0 * cos_a - h2_local.1 * sin_a);
            let h2_y = y + (h2_local.0 * sin_a + h2_local.1 * cos_a);
            
            let h3_x = x + (h3_local.0 * cos_a - h3_local.1 * sin_a);
            let h3_y = y + (h3_local.0 * sin_a + h3_local.1 * cos_a);
            
            let mut halo_builder = canvas::path::Builder::new();
            halo_builder.move_to(Point::new(h1_x, h1_y));
            halo_builder.line_to(Point::new(h2_x, h2_y));
            halo_builder.line_to(Point::new(h3_x, h3_y));
            halo_builder.close();
            let halo = halo_builder.build();
            
            frame.stroke(&halo, Stroke::default().with_color(halo_color).with_width(1.0));
        }
    }

    fn draw_x_marker(&self, frame: &mut Frame, x: f32, y: f32, size: f32, color: Color) {
        let half_size = size * 1.2;
        
        let line1 = Path::line(
            Point::new(x - half_size, y - half_size),
            Point::new(x + half_size, y + half_size)
        );
        let line2 = Path::line(
            Point::new(x - half_size, y + half_size),
            Point::new(x + half_size, y - half_size)
        );
        
        frame.stroke(&line1, Stroke::default().with_color(color).with_width(2.0));
        frame.stroke(&line2, Stroke::default().with_color(color).with_width(2.0));
    }

    fn get_team_color(&self, team: &str, is_killer: bool, is_dead: bool) -> Color {
        let (r, g, b) = match team {
            "CT" => (0.3, 0.5, 0.9),
            "T" => (0.9, 0.5, 0.2),
            _ => (0.5, 0.5, 0.5),
        };
        
        let brightness = if is_killer { 1.3_f32 } else { 1.0_f32 };
        let opacity = if is_dead { 0.4 } else { 1.0 };
        
        Color::from_rgba(
            (r * brightness).min(1.0), 
            (g * brightness).min(1.0), 
            (b * brightness).min(1.0),
            opacity
        )
    }

    fn get_killer_shot_state(&self, npz_data: &NpzData, tick_idx: usize, player_idx: usize) -> ShotState {
        if let Some(wf) = &npz_data.weapon_fire {
            if tick_idx >= npz_data.frames.len() {
                return ShotState::None;
            }
            
            let current_tick = npz_data.frames[tick_idx];
            
            for (i, &shot_tick) in wf.tick.iter().enumerate() {
                let attacker_idx = wf.attacker[i] as usize;
                
                if attacker_idx != player_idx {
                    continue;
                }
                
                let display_tick = shot_tick - 1;
                
                if current_tick == display_tick {
                    let start_offset = wf.offsets[i] as usize;
                    let end_offset = wf.offsets.get(i + 1).copied().unwrap_or(start_offset as i32) as usize;
                    // wf.kill is a flat per-victim CSR array — use the victim offset,
                    // not the event index, to avoid misalignment when miss events exist.
                    let is_kill = wf.kill.get(start_offset).map(|&k| k > 0).unwrap_or(false);
                    if is_kill {
                        return ShotState::Kill;
                    }
                    if end_offset > start_offset {
                        return ShotState::Hit;
                    }
                    return ShotState::Miss;
                }
            }
        }
        
        ShotState::None
    }

    fn draw_tick_info(&self, frame: &mut Frame, tick: i32, tick_idx: usize, total_ticks: usize, _size: f32) {
        let info_bg = Path::rectangle(Point::new(5.0, 5.0), Size::new(180.0, 45.0));
        let bg_color = Color::from_rgba(0.0, 0.0, 0.0, 0.7);
        frame.fill(&info_bg, bg_color);

        let text_color = Color::WHITE;
        frame.fill_text(canvas::Text {
            content: format!("Tick: {} / {}", tick_idx + 1, total_ticks),
            position: Point::new(10.0, 15.0),
            color: text_color,
            size: 12.0.into(),
            ..canvas::Text::default()
        });
        frame.fill_text(canvas::Text {
            content: format!("Time: {:.2}s", tick as f32 / 64.0),
            position: Point::new(10.0, 30.0),
            color: text_color,
            size: 12.0.into(),
            ..canvas::Text::default()
        });
    }

    fn draw_shoot_lines(&self, frame: &mut Frame, npz_data: &NpzData, radar_config: Option<&RadarConfig>, size: f32) {
        const DECAY_FRAMES: i32 = 8;
        
        if let Some(wf) = &npz_data.weapon_fire {
            if self.current_tick_idx >= npz_data.frames.len() {
                return;
            }
            
            let current_tick = npz_data.frames[self.current_tick_idx];
            
            let killer_idx = npz_data.player_meta.iter()
                .position(|meta| meta.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid));
            
            if killer_idx.is_none() {
                return;
            }
            let killer_player_idx = killer_idx.unwrap();

            for (i, &shot_tick) in wf.tick.iter().enumerate() {
                let attacker_idx = wf.attacker[i] as usize;
                
                if attacker_idx != killer_player_idx {
                    continue;
                }
                
                let display_tick = shot_tick - 1;
                let frames_since_shot = current_tick - display_tick;
                
                if frames_since_shot < 0 || frames_since_shot >= DECAY_FRAMES {
                    continue;
                }
                
                let opacity_multiplier = if DECAY_FRAMES > 1 {
                    1.0 - (frames_since_shot as f32 / (DECAY_FRAMES - 1) as f32)
                } else {
                    1.0
                };
                
                let shot_tick_idx = if let Some(idx) = npz_data.get_tick_index(display_tick) {
                    idx
                } else {
                    continue;
                };

                let attacker_pos = if let Some(pos) = npz_data.get_player_position(shot_tick_idx, attacker_idx) {
                    pos
                } else {
                    continue;
                };

                let (ax, ay) = if let Some(config) = radar_config {
                     config.world_to_radar(attacker_pos.0, attacker_pos.1, size)
                } else {
                     self.world_to_radar_dynamic(attacker_pos.0, attacker_pos.1, size)
                };

                let (muzzle_end_x, muzzle_end_y) = if let Some((_, yaw)) = npz_data.get_player_angles(shot_tick_idx, attacker_idx) {
                    let angle = (-yaw).to_radians();
                    let flash_length = size * 0.02;
                    
                    let flash_end_x = ax + angle.cos() * flash_length;
                    let flash_end_y = ay + angle.sin() * flash_length;
                    
                    let flash_line = Path::line(Point::new(ax, ay), Point::new(flash_end_x, flash_end_y));
                    let flash_color = Color { r: 1.0, g: 1.0, b: 0.0, a: 0.9 * opacity_multiplier };
                    frame.stroke(&flash_line, Stroke::default().with_color(flash_color).with_width(2.0));
                    
                    (flash_end_x, flash_end_y)
                } else {
                    (ax, ay)
                };

                let start_offset = wf.offsets[i] as usize;
                let end_offset = wf.offsets[i+1] as usize;
                
                if end_offset > start_offset {
                    // Use victim offset (CSR), not event index, to read kill flag correctly
                    // when miss events (0 victims) precede kill events in the array.
                    let is_kill = wf.kill.get(start_offset).map(|&k| k > 0).unwrap_or(false);
                    
                    for v_ptr in start_offset..end_offset {
                         let victim_idx = wf.victim_idx[v_ptr] as usize;
                         let impact_tick = wf.impact_tick[i];
                         let impact_display_tick = impact_tick - 1;
                         let impact_tick_idx = npz_data.get_tick_index(impact_display_tick).unwrap_or(shot_tick_idx);
                         
                         // Try direct position lookup; fall back to last known position
                         // (S2R stores only alive frames, so the death tick may be NaN/missing).
                         let victim_pos = npz_data.get_player_position(impact_tick_idx, victim_idx)
                             .or_else(|| {
                                 // Search backward from impact_tick_idx for last valid position
                                 (0..impact_tick_idx).rev().find_map(|t| {
                                     npz_data.get_player_position(t, victim_idx)
                                 })
                             });

                         if let Some(victim_pos) = victim_pos {
                             let (vx, vy) = if let Some(config) = radar_config {
                                 config.world_to_radar(victim_pos.0, victim_pos.1, size)
                             } else {
                                 self.world_to_radar_dynamic(victim_pos.0, victim_pos.1, size)
                             };
                             
                             let line = Path::line(Point::new(muzzle_end_x, muzzle_end_y), Point::new(vx, vy));
                             let (base_color, width) = if is_kill {
                                 (Color { r: 1.0, g: 0.0, b: 0.0, a: 1.0 }, 2.5)
                             } else {
                                 (Color { r: 0.7, g: 0.0, b: 0.0, a: 0.8 }, 1.5)
                             };
                             let color = Color { 
                                 r: base_color.r, 
                                 g: base_color.g, 
                                 b: base_color.b, 
                                 a: base_color.a * opacity_multiplier 
                             };
                             frame.stroke(&line, Stroke::default().with_color(color).with_width(width));
                         }
                    }
                }
            }
        }
    }
}

impl Default for RadarView {
    fn default() -> Self {
        Self::new()
    }
}
