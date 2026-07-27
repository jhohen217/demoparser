//! Radar configuration parser for CS2 map radar files

use anyhow::{anyhow, Result};
use std::fs;
use std::path::Path;

#[derive(Debug, Clone)]
pub struct RadarConfig {
    pub map_name: String,
    pub material: String,
    pub pos_x: f32,
    pub pos_y: f32,
    pub scale: f32,
    pub vertical_sections: Vec<VerticalSection>,
}

#[derive(Debug, Clone)]
pub struct VerticalSection {
    pub name: String,
    pub altitude_max: f32,
    pub altitude_min: f32,
}

impl RadarConfig {
    /// Parse a radar config file (e.g., de_nuke.txt)
    pub fn from_file(path: &Path) -> Result<Self> {
        let content = fs::read_to_string(path)?;
        Self::parse(&content)
    }

    /// Parse radar config from string content
    pub fn parse(content: &str) -> Result<Self> {
        let mut map_name = String::new();
        let mut material = String::new();
        let mut pos_x = 0.0;
        let mut pos_y = 0.0;
        let mut scale = 1.0;
        let mut vertical_sections = Vec::new();
        
        let mut in_vertical_sections = false;
        let mut in_section = false;
        let mut current_section_name = String::new();
        let mut current_altitude_max = 10000.0;
        let mut current_altitude_min = -10000.0;

        for line in content.lines() {
            let trimmed = line.trim();
            
            // Skip comments and empty lines
            if trimmed.starts_with("//") || trimmed.is_empty() {
                continue;
            }

            // Skip opening braces
            if trimmed == "{" {
                continue;
            }

            // Handle closing braces
            if trimmed == "}" {
                // If we're in a vertical section, save it
                if in_section && !current_section_name.is_empty() {
                    vertical_sections.push(VerticalSection {
                        name: current_section_name.clone(),
                        altitude_max: current_altitude_max,
                        altitude_min: current_altitude_min,
                    });
                    current_section_name.clear();
                    current_altitude_max = 10000.0;
                    current_altitude_min = -10000.0;
                    in_section = false;
                } else if in_vertical_sections {
                    in_vertical_sections = false;
                }
                continue;
            }

            // Extract map name from section header
            if map_name.is_empty() && trimmed.starts_with('"') && trimmed.ends_with('"') && !trimmed.contains('\t') {
                map_name = trimmed.trim_matches('"').to_string();
                continue;
            }

            // Check for verticalsections block
            if trimmed == "\"verticalsections\"" {
                in_vertical_sections = true;
                continue;
            }

            // Parse key-value pairs
            if let Some((key, value)) = Self::parse_key_value(trimmed) {
                if in_vertical_sections && in_section {
                    // Inside a vertical section
                    match key {
                        "AltitudeMax" => current_altitude_max = value.parse().unwrap_or(10000.0),
                        "AltitudeMin" => current_altitude_min = value.parse().unwrap_or(-10000.0),
                        _ => {}
                    }
                } else if !in_vertical_sections {
                    // Top level
                    match key {
                        "material" => material = value.to_string(),
                        "pos_x" => pos_x = value.parse().unwrap_or(0.0),
                        "pos_y" => pos_y = value.parse().unwrap_or(0.0),
                        "scale" => scale = value.parse().unwrap_or(1.0),
                        _ => {}
                    }
                }
                continue;
            }

            // Detect vertical section names
            if in_vertical_sections && trimmed.starts_with('"') && trimmed.ends_with('"') && !trimmed.contains('\t') {
                // Save previous section if any
                if in_section && !current_section_name.is_empty() {
                    vertical_sections.push(VerticalSection {
                        name: current_section_name.clone(),
                        altitude_max: current_altitude_max,
                        altitude_min: current_altitude_min,
                    });
                    current_altitude_max = 10000.0;
                    current_altitude_min = -10000.0;
                }
                
                current_section_name = trimmed.trim_matches('"').to_string();
                in_section = true;
            }
        }

        // If no vertical sections, add a default one
        if vertical_sections.is_empty() {
            vertical_sections.push(VerticalSection {
                name: "default".to_string(),
                altitude_max: 10000.0,
                altitude_min: -10000.0,
            });
        }

        Ok(RadarConfig {
            map_name,
            material,
            pos_x,
            pos_y,
            scale,
            vertical_sections,
        })
    }

    /// Parse a key-value line from the config
    fn parse_key_value(line: &str) -> Option<(&str, &str)> {
        if !line.contains('\t') {
            return None;
        }

        let parts: Vec<&str> = line.split('\t').filter(|s| !s.trim().is_empty()).collect();
        if parts.len() < 2 {
            return None;
        }

        let key = parts[0].trim().trim_matches('"');
        let value = parts[1]
            .split("//").next()
            .unwrap_or("")
            .trim()
            .trim_matches('"');

        Some((key, value))
    }

    /// Get the appropriate vertical section for a given altitude
    pub fn get_section_for_altitude(&self, altitude: f32) -> Option<&VerticalSection> {
        self.vertical_sections.iter().find(|section| {
            altitude > section.altitude_min && altitude <= section.altitude_max
        })
    }

    /// Transform world coordinates to radar pixel coordinates
    pub fn world_to_radar(&self, world_x: f32, world_y: f32, canvas_size: f32) -> (f32, f32) {
        // Transform world coordinates to radar texture pixels (0-1024 range)
        let radar_pixel_x = (world_x - self.pos_x) / self.scale;
        let radar_pixel_y = (self.pos_y - world_y) / self.scale;

        // Scale from texture pixels to canvas pixels
        let radar_image_size = 1024.0;
        let canvas_x = (radar_pixel_x / radar_image_size) * canvas_size;
        let canvas_y = (radar_pixel_y / radar_image_size) * canvas_size;

        (canvas_x, canvas_y)
    }
}
