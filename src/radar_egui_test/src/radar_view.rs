//! Radar view widget for displaying player positions on map with egui transforms

use crate::npz_loader::{NpzData, PlayerBounds};
use crate::playbar::PlaybarState;
use crate::radar_config::RadarConfig;
use anyhow::Result;
use egui::{Color32, Pos2, Rect, Response, Sense, Stroke, TextureHandle, Vec2};
use std::path::Path;
use std::sync::Arc;

/// Represents the shooting state for player marker border styling
#[derive(Debug, Clone, Copy, PartialEq)]
enum ShotState {
    None,
    Miss,
    Hit,
    Kill,
}

pub struct RadarView {
    npz_data: Option<Arc<NpzData>>,
    radar_config: Option<RadarConfig>,
    current_tick_idx: usize,
    player_bounds: Option<PlayerBounds>,
    radar_image: Option<TextureHandle>,
    
    // Transform state
    pub zoom_level: f32,
    pan_offset: Vec2,
    
    // Drag state
    is_dragging: bool,
    drag_start_pos: Pos2,
    drag_start_offset: Vec2,
}

impl RadarView {
    pub fn new() -> Self {
        Self {
            npz_data: None,
            radar_config: None,
            current_tick_idx: 0,
            player_bounds: None,
            radar_image: None,
            zoom_level: 1.0,
            pan_offset: Vec2::ZERO,
            is_dragging: false,
            drag_start_pos: Pos2::ZERO,
            drag_start_offset: Vec2::ZERO,
        }
    }

    pub fn set_npz_data(&mut self, data: Option<Arc<NpzData>>) {
        self.player_bounds = data.as_ref().and_then(|d| d.calculate_player_bounds());
        self.npz_data = data;
    }

    pub fn set_radar_config(&mut self, config: Option<RadarConfig>) {
        self.radar_config = config;
    }

    pub fn set_current_tick(&mut self, tick_idx: usize) {
        self.current_tick_idx = tick_idx;
    }

    pub fn load_radar_image(&mut self, path: &Path, ctx: &egui::Context) -> Result<()> {
        if !path.exists() {
            return Err(anyhow::anyhow!("Radar image not found: {}", path.display()));
        }

        println!("Loading radar image: {}", path.display());
        let image = image::open(path)?;
        let size = [image.width() as usize, image.height() as usize];
        let image_buffer = image.to_rgba8();
        let pixels = image_buffer.as_flat_samples();
        
        let color_image = egui::ColorImage::from_rgba_unmultiplied(size, pixels.as_slice());
        self.radar_image = Some(ctx.load_texture(
            "radar_image",
            color_image,
            egui::TextureOptions::LINEAR,
        ));
        
        println!("✓ Radar image loaded: {}x{}", size[0], size[1]);
        Ok(())
    }

    pub fn adjust_zoom(&mut self, delta: f32) {
        self.zoom_level = (self.zoom_level + delta).clamp(0.5, 10.0);
    }

    pub fn adjust_pan(&mut self, offset: Vec2) {
        self.pan_offset += offset;
    }

    pub fn reset_view(&mut self) {
        self.zoom_level = 1.0;
        self.pan_offset = Vec2::ZERO;
    }

    pub fn ui(&mut self, ui: &mut egui::Ui, playbar: &PlaybarState) -> Response {
        let available_size = ui.available_size();
        let square_size = available_size.x.min(available_size.y);
        
        let (response, painter) = ui.allocate_painter(
            Vec2::splat(square_size),
            Sense::click_and_drag(),
        );
        
        let rect = response.rect;
        let center = rect.center();

        // Handle mouse interactions
        self.handle_mouse_events(ui, &response, center, playbar);

        // Calculate effective pan based on player lock
        let effective_pan = if playbar.player_lock {
            self.calculate_player_lock_pan(square_size)
        } else {
            self.pan_offset
        };

        // Draw background if no radar image
        if self.radar_image.is_none() {
            painter.rect_filled(rect, 0.0, Color32::from_rgb(25, 25, 25));
            self.draw_grid(&painter, rect);
        }

        // Get rotation angle if cam_lock is enabled
        let rotation_angle = if playbar.cam_lock {
            self.get_cam_lock_rotation()
        } else {
            0.0
        };

        // Draw radar image with transform if available
        if let Some(texture) = &self.radar_image {
            self.draw_radar_image(&painter, texture, rect, effective_pan, rotation_angle);
        }

        // Draw game elements with transform
        if let Some(npz_data) = &self.npz_data {
            self.draw_shoot_lines(&painter, npz_data, rect, effective_pan, playbar);
            self.draw_players(&painter, npz_data, rect, effective_pan, playbar);
            
            if self.current_tick_idx < npz_data.frames.len() {
                let tick = npz_data.frames[self.current_tick_idx];
                self.draw_tick_info(&painter, tick, self.current_tick_idx, npz_data.frames.len(), rect);
            }
        }

        response
    }

    fn handle_mouse_events(&mut self, ui: &mut egui::Ui, response: &Response, center: Pos2, playbar: &PlaybarState) {
        // Scroll wheel for zoom
        if response.hovered() {
            let scroll_delta = ui.input(|i| i.smooth_scroll_delta.y);
            if scroll_delta != 0.0 {
                let zoom_delta = scroll_delta * 0.002;
                
                // When player lock is on, adjust pan to keep player centered while zooming
                if playbar.player_lock {
                    // Calculate the pan adjustment needed to maintain player centering
                    // The effective pan changes with zoom, so we need to compensate
                    let old_zoom = self.zoom_level;
                    self.adjust_zoom(zoom_delta);
                    // Pan doesn't need adjustment since we recalculate it based on player position
                } else {
                    self.adjust_zoom(zoom_delta);
                }
            }
        }

        // Middle mouse button drag for pan (only if not player locked)
        if !playbar.player_lock {
            if response.dragged_by(egui::PointerButton::Middle) || 
               (response.dragged_by(egui::PointerButton::Primary) && ui.input(|i| i.modifiers.shift)) {
                if !self.is_dragging {
                    self.is_dragging = true;
                    self.drag_start_pos = response.interact_pointer_pos().unwrap_or(center);
                    self.drag_start_offset = self.pan_offset;
                }
                
                if let Some(pos) = response.interact_pointer_pos() {
                    let delta = pos - self.drag_start_pos;
                    self.pan_offset = self.drag_start_offset + delta;
                }
            } else {
                self.is_dragging = false;
            }
        }
    }

    fn calculate_player_lock_pan(&self, canvas_size: f32) -> Vec2 {
        if let Some(npz_data) = &self.npz_data {
            let killer_idx = npz_data.player_meta.iter()
                .position(|meta| meta.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid));
            
            if let Some(idx) = killer_idx {
                if let Some((kx, ky, _)) = npz_data.get_player_position(self.current_tick_idx, idx) {
                    let (killer_radar_x, killer_radar_y) = if let Some(config) = &self.radar_config {
                        config.world_to_radar(kx, ky, canvas_size)
                    } else {
                        self.world_to_radar_dynamic(kx, ky, canvas_size)
                    };
                    
                    let center = canvas_size / 2.0;
                    // Apply zoom to the offset so it scales correctly with zoom level
                    let offset_x = (center - killer_radar_x) * self.zoom_level;
                    let offset_y = (center - killer_radar_y) * self.zoom_level;
                    return Vec2::new(offset_x, offset_y);
                }
            }
        }
        Vec2::ZERO
    }

    fn get_cam_lock_rotation(&self) -> f32 {
        if let Some(npz_data) = &self.npz_data {
            let killer_idx = npz_data.player_meta.iter()
                .position(|meta| meta.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid));
            
            if let Some(idx) = killer_idx {
                if let Some((_, yaw)) = npz_data.get_player_angles(self.current_tick_idx, idx) {
                    // Rotate the world so the killer's VIEW direction always points UP on screen
                    // Negate yaw so when player turns, the world rotates opposite direction
                    return -yaw;
                }
            }
        }
        0.0
    }

    fn draw_grid(&self, painter: &egui::Painter, rect: Rect) {
        let grid_color = Color32::from_rgba_unmultiplied(128, 128, 128, 25);
        let grid_spacing = 100.0;
        let num_lines = (rect.width() / grid_spacing) as usize;

        for i in 0..=num_lines {
            let pos = rect.min.x + i as f32 * grid_spacing;
            painter.line_segment(
                [Pos2::new(pos, rect.min.y), Pos2::new(pos, rect.max.y)],
                Stroke::new(1.0, grid_color),
            );
        }

        for i in 0..=num_lines {
            let pos = rect.min.y + i as f32 * grid_spacing;
            painter.line_segment(
                [Pos2::new(rect.min.x, pos), Pos2::new(rect.max.x, pos)],
                Stroke::new(1.0, grid_color),
            );
        }
    }

    fn draw_radar_image(&self, painter: &egui::Painter, texture: &TextureHandle, rect: Rect, pan: Vec2, rotation_angle: f32) {
        let center = rect.center();
        let size = rect.width(); // Use square size
        
        // Calculate the four corners of the image in local coordinates
        let half_size = size / 2.0;
        let corners = [
            Vec2::new(-half_size, -half_size),  // top-left
            Vec2::new(half_size, -half_size),   // top-right
            Vec2::new(half_size, half_size),    // bottom-right
            Vec2::new(-half_size, half_size),   // bottom-left
        ];
        
        // Apply transform: scale by zoom, rotate if needed, apply pan, translate to center
        let angle = rotation_angle.to_radians();
        let cos_a = angle.cos();
        let sin_a = angle.sin();
        
        let transform = |local_pos: Vec2| -> Pos2 {
            // Scale
            let scaled = local_pos * self.zoom_level;
            
            // Rotate
            let rotated = if rotation_angle != 0.0 {
                Vec2::new(
                    scaled.x * cos_a + scaled.y * sin_a,
                    -scaled.x * sin_a + scaled.y * cos_a,
                )
            } else {
                scaled
            };
            
            // Pan and translate to center
            Pos2::new(center.x + rotated.x + pan.x, center.y + rotated.y + pan.y)
        };

        // Transform all four corners
        let transformed_corners: Vec<Pos2> = corners.iter().map(|&c| transform(c)).collect();

        // Draw as a textured mesh using egui's mesh API
        use egui::epaint::{Mesh, Vertex};
        
        let uv_coords = [
            Pos2::new(0.0, 0.0),  // top-left
            Pos2::new(1.0, 0.0),  // top-right
            Pos2::new(1.0, 1.0),  // bottom-right
            Pos2::new(0.0, 1.0),  // bottom-left
        ];
        
        let mut mesh = Mesh::with_texture(texture.id());
        mesh.vertices = transformed_corners
            .iter()
            .zip(&uv_coords)
            .map(|(&pos, &uv)| Vertex {
                pos,
                uv,
                color: Color32::WHITE,
            })
            .collect();
        
        // Two triangles to form the quad
        mesh.indices = vec![0, 1, 2, 0, 2, 3];
        
        painter.add(egui::Shape::Mesh(mesh));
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

    fn apply_transform(&self, x: f32, y: f32, rect: Rect, pan: Vec2) -> Pos2 {
        let center = rect.center();
        let size = rect.width();
        
        // Treat x,y as local coordinates (0 to size range)
        // Transform: relative to center, scale, pan
        let relative_to_center = Vec2::new(x, y) - Vec2::splat(size / 2.0);
        let scaled = relative_to_center * self.zoom_level;
        let panned = scaled + pan;
        
        Pos2::new(center.x + panned.x, center.y + panned.y)
    }

    fn apply_camera_transform(&self, world_x: f32, world_y: f32, npz_data: &NpzData, 
                               rect: Rect, pan: Vec2, playbar: &PlaybarState) -> Pos2 {
        let canvas_size = rect.width();
        
        // Get base radar coordinates
        let (mut radar_x, mut radar_y) = if let Some(config) = &self.radar_config {
            config.world_to_radar(world_x, world_y, canvas_size)
        } else {
            self.world_to_radar_dynamic(world_x, world_y, canvas_size)
        };

        // Apply cam lock rotation if enabled
        if playbar.cam_lock {
            if let Some((_, yaw)) = npz_data.player_meta.iter()
                .position(|meta| meta.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid))
                .and_then(|idx| npz_data.get_player_angles(self.current_tick_idx, idx))
            {
                // Rotate around canvas center to match radar image rotation
                // Use -yaw so player's view direction points up
                let center = canvas_size / 2.0;
                let rel_x = radar_x - center;
                let rel_y = radar_y - center;

                let angle = (-yaw).to_radians();
                let cos_a = angle.cos();
                let sin_a = angle.sin();
                
                let rotated_x = rel_x * cos_a + rel_y * sin_a;
                let rotated_y = -rel_x * sin_a + rel_y * cos_a;

                radar_x = rotated_x + center;
                radar_y = rotated_y + center;
            }
        }

        // Apply zoom and pan transform
        self.apply_transform(radar_x, radar_y, rect, pan)
    }

    fn draw_players(&self, painter: &egui::Painter, npz_data: &NpzData, rect: Rect, pan: Vec2, playbar: &PlaybarState) {
        let num_players = npz_data.num_players();
        let marker_size = rect.width() * 0.012;

        for player_idx in 0..num_players {
            let player_alive = npz_data.get_player_position(self.current_tick_idx, player_idx).is_some();
            
            if player_alive {
                if let Some((x, y, _z)) = npz_data.get_player_position(self.current_tick_idx, player_idx) {
                    let pos = self.apply_camera_transform(x, y, npz_data, rect, pan, playbar);

                    // Skip if off-screen
                    if !rect.expand(50.0).contains(pos) {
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
                        Color32::from_rgba_unmultiplied(128, 128, 128, 255)
                    };
                    
                    if !is_killer {
                        let is_teammate = player_meta.as_ref()
                            .and_then(|m| killer_team.map(|kt| m.team == kt))
                            .unwrap_or(false);
                        
                        let alpha = if is_teammate { 128 } else { 64 };
                        color = Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), alpha);
                    }

                    let mut view_yaw = npz_data.get_player_angles(self.current_tick_idx, player_idx)
                        .map(|(_, yaw)| yaw)
                        .unwrap_or(0.0);

                    // If cam_lock is on, adjust player view yaw to account for camera rotation
                    if playbar.cam_lock {
                        if let Some((_, killer_yaw)) = npz_data.player_meta.iter()
                            .position(|meta| meta.steamid.parse::<u64>().ok() == Some(npz_data.killer_steamid))
                            .and_then(|idx| npz_data.get_player_angles(self.current_tick_idx, idx))
                        {
                            // Subtract camera rotation to keep triangle pointing in correct world direction
                            view_yaw = view_yaw - killer_yaw;
                        }
                    }

                    let shot_state = if is_killer {
                        self.get_killer_shot_state(npz_data, self.current_tick_idx, player_idx)
                    } else {
                        ShotState::None
                    };
                    
                    self.draw_triangle_marker(painter, pos, marker_size, view_yaw, color, is_killer, shot_state);
                }
            } else {
                // Draw dead player marker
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
                    let pos = self.apply_camera_transform(x, y, npz_data, rect, pan, playbar);

                    if !rect.expand(50.0).contains(pos) {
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
                        Color32::from_rgba_unmultiplied(128, 128, 128, 128)
                    };
                    
                    if is_killer {
                        color = Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), 38);
                    } else {
                        let is_enemy_of_killer = player_meta.as_ref()
                            .and_then(|m| killer_team.map(|kt| m.team != kt))
                            .unwrap_or(false);
                        
                        if is_enemy_of_killer {
                            color = Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), 102);
                        }
                    }

                    let marker_size = rect.width() * 0.008;
                    self.draw_x_marker(painter, pos, marker_size, color);
                }
            }
        }
    }

    fn draw_triangle_marker(&self, painter: &egui::Painter, pos: Pos2, size: f32, 
                            yaw: f32, color: Color32, is_killer: bool, shot_state: ShotState) {
        let angle = (-yaw).to_radians();
        let cos_a = angle.cos();
        let sin_a = angle.sin();

        let (border_color, border_width) = match shot_state {
            ShotState::None => {
                let r = ((color.r() as f32 * 1.3).min(255.0)) as u8;
                let g = ((color.g() as f32 * 1.3).min(255.0)) as u8;
                let b = ((color.b() as f32 * 1.3).min(255.0)) as u8;
                (Color32::from_rgb(r, g, b), 1.2)
            },
            ShotState::Miss => (Color32::from_rgb(230, 230, 230), 2.0),
            ShotState::Hit => (Color32::from_rgb(179, 0, 0), 2.0),
            ShotState::Kill => (Color32::from_rgb(255, 0, 0), 2.5),
        };

        let border_expansion = (border_width - 1.2) * 0.5;
        let effective_size = size + border_expansion;

        let tip_dist = effective_size * 1.2;
        let base_dist = effective_size * 0.6;
        let base_width = effective_size * 0.7;

        let rotate = |local_x: f32, local_y: f32| -> Pos2 {
            let x = pos.x + (local_x * cos_a - local_y * sin_a);
            let y = pos.y + (local_x * sin_a + local_y * cos_a);
            Pos2::new(x, y)
        };

        let p1 = rotate(tip_dist, 0.0);
        let p2 = rotate(-base_dist, -base_width);
        let p3 = rotate(-base_dist, base_width);

        // Fill triangle
        painter.add(egui::Shape::convex_polygon(
            vec![p1, p2, p3],
            color,
            Stroke::NONE,
        ));

        // Draw glow for killer
        if is_killer {
            let glow_color = Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), 102);
            painter.add(egui::Shape::convex_polygon(
                vec![p1, p2, p3],
                Color32::TRANSPARENT,
                Stroke::new(2.5, glow_color),
            ));
        }

        // Border
        painter.add(egui::Shape::convex_polygon(
            vec![p1, p2, p3],
            Color32::TRANSPARENT,
            Stroke::new(border_width, border_color),
        ));
        
        // Halo for killer
        if is_killer {
            let halo_color = match shot_state {
                ShotState::None => Color32::from_rgb(190, 190, 190),
                ShotState::Miss => Color32::from_rgb(255, 255, 255),
                ShotState::Hit => Color32::from_rgb(179, 0, 0),
                ShotState::Kill => Color32::from_rgb(255, 0, 0),
            };
            
            let gap_size = 3.0;
            let halo_expansion = border_width + gap_size;
            let halo_size = effective_size + halo_expansion;
            
            let halo_tip = halo_size * 1.2;
            let halo_base = halo_size * 0.6;
            let halo_width = halo_size * 0.7;
            
            let h1 = rotate(halo_tip, 0.0);
            let h2 = rotate(-halo_base, -halo_width);
            let h3 = rotate(-halo_base, halo_width);
            
            painter.add(egui::Shape::convex_polygon(
                vec![h1, h2, h3],
                Color32::TRANSPARENT,
                Stroke::new(1.0, halo_color),
            ));
        }
    }

    fn draw_x_marker(&self, painter: &egui::Painter, pos: Pos2, size: f32, color: Color32) {
        let half_size = size * 1.2;
        
        painter.line_segment(
            [pos + Vec2::new(-half_size, -half_size), pos + Vec2::new(half_size, half_size)],
            Stroke::new(2.0, color),
        );
        painter.line_segment(
            [pos + Vec2::new(-half_size, half_size), pos + Vec2::new(half_size, -half_size)],
            Stroke::new(2.0, color),
        );
    }

    fn get_team_color(&self, team: &str, is_killer: bool, _is_dead: bool) -> Color32 {
        let (r, g, b) = match team {
            "CT" => (76, 128, 230),
            "T" => (230, 128, 51),
            _ => (128, 128, 128),
        };
        
        let brightness = if is_killer { 1.3_f32 } else { 1.0_f32 };
        
        Color32::from_rgb(
            ((r as f32 * brightness).min(255.0)) as u8,
            ((g as f32 * brightness).min(255.0)) as u8,
            ((b as f32 * brightness).min(255.0)) as u8,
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
                    let is_kill = wf.kill.get(i).map(|&k| k > 0).unwrap_or(false);
                    if is_kill {
                        return ShotState::Kill;
                    }
                    
                    let start_offset = wf.offsets[i] as usize;
                    let end_offset = wf.offsets[i+1] as usize;
                    if end_offset > start_offset {
                        return ShotState::Hit;
                    }
                    
                    return ShotState::Miss;
                }
            }
        }
        
        ShotState::None
    }

    fn draw_tick_info(&self, painter: &egui::Painter, tick: i32, tick_idx: usize, total_ticks: usize, rect: Rect) {
        let bg_rect = Rect::from_min_size(
            rect.min + Vec2::new(5.0, 5.0),
            Vec2::new(180.0, 45.0),
        );
        painter.rect_filled(bg_rect, 3.0, Color32::from_rgba_unmultiplied(0, 0, 0, 179));

        let font_id = egui::FontId::proportional(12.0);
        
        painter.text(
            bg_rect.min + Vec2::new(10.0, 10.0),
            egui::Align2::LEFT_TOP,
            format!("Tick: {} / {}", tick_idx + 1, total_ticks),
            font_id.clone(),
            Color32::WHITE,
        );
        
        painter.text(
            bg_rect.min + Vec2::new(10.0, 25.0),
            egui::Align2::LEFT_TOP,
            format!("Time: {:.2}s", tick as f32 / 64.0),
            font_id,
            Color32::WHITE,
        );
    }

    fn draw_shoot_lines(&self, painter: &egui::Painter, npz_data: &NpzData, rect: Rect, pan: Vec2, playbar: &PlaybarState) {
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

                let attacker_screen_pos = self.apply_camera_transform(attacker_pos.0, attacker_pos.1, npz_data, rect, pan, playbar);

                let muzzle_end = if let Some((_, yaw)) = npz_data.get_player_angles(shot_tick_idx, attacker_idx) {
                    let angle = (-yaw).to_radians();
                    let flash_length = rect.width() * 0.02;
                    
                    let flash_end = attacker_screen_pos + Vec2::new(
                        angle.cos() * flash_length,
                        angle.sin() * flash_length,
                    );
                    
                    let flash_alpha = (229.0 * opacity_multiplier) as u8;
                    let flash_color = Color32::from_rgba_unmultiplied(255, 255, 0, flash_alpha);
                    painter.line_segment([attacker_screen_pos, flash_end], Stroke::new(2.0, flash_color));
                    
                    flash_end
                } else {
                    attacker_screen_pos
                };

                let start_offset = wf.offsets[i] as usize;
                let end_offset = wf.offsets[i+1] as usize;
                
                if end_offset > start_offset {
                    let is_kill = wf.kill.get(i).map(|&k| k > 0).unwrap_or(false);
                    
                    for v_ptr in start_offset..end_offset {
                        let victim_idx = wf.victim_idx[v_ptr] as usize;
                        let impact_tick = wf.impact_tick[i];
                        let impact_display_tick = impact_tick - 1;
                        let impact_tick_idx = npz_data.get_tick_index(impact_display_tick).unwrap_or(shot_tick_idx);
                        
                        if let Some(victim_pos) = npz_data.get_player_position(impact_tick_idx, victim_idx) {
                            let victim_screen_pos = self.apply_camera_transform(victim_pos.0, victim_pos.1, npz_data, rect, pan, playbar);
                            
                            let (base_color, width) = if is_kill {
                                (Color32::from_rgb(255, 0, 0), 2.5)
                            } else {
                                (Color32::from_rgba_unmultiplied(179, 0, 0, 204), 1.5)
                            };
                            
                            let alpha = (base_color.a() as f32 * opacity_multiplier) as u8;
                            let color = Color32::from_rgba_unmultiplied(
                                base_color.r(),
                                base_color.g(),
                                base_color.b(),
                                alpha,
                            );
                            
                            painter.line_segment([muzzle_end, victim_screen_pos], Stroke::new(width, color));
                        }
                    }
                }
            }
        }
    }
}
