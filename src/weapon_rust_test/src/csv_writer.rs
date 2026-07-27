//! CSV output functionality for weapon skin data

use crate::data_types::WeaponSkinData;
use anyhow::Result;
use csv::Writer;
use std::collections::HashSet;
use std::fs::File;

/// CSV writer for weapon skin data
pub struct SkinCsvWriter {
    output_path: String,
}

impl SkinCsvWriter {
    pub fn new(output_path: String) -> Self {
        Self { output_path }
    }

    /// Write weapon skin data to CSV file
    pub fn write_skins(&self, skins: &HashSet<WeaponSkinData>) -> Result<()> {
        let file = File::create(&self.output_path)?;
        let mut writer = Writer::from_writer(file);

        // Write header
        writer.write_record(&["Weapon", "PaintName", "Stickers"])?;

        // Sort skins for consistent output
        let mut sorted_skins: Vec<_> = skins.iter().collect();
        sorted_skins.sort_by(|a, b| {
            a.weapon.cmp(&b.weapon)
                .then_with(|| a.paint_name.cmp(&b.paint_name))
                .then_with(|| a.stickers.cmp(&b.stickers))
        });

        // Write skin data
        for skin in sorted_skins {
            let stickers_formatted = skin.format_stickers();
            writer.write_record(&[
                &skin.weapon,
                &skin.paint_name,
                &stickers_formatted,
            ])?;
        }

        writer.flush()?;
        
        println!("✓ Wrote {} weapon skins to {}", skins.len(), self.output_path);
        Ok(())
    }
}

/// Print weapon skins to console in a formatted table
pub fn print_skins_table(skins: &HashSet<WeaponSkinData>) {
    if skins.is_empty() {
        println!("No weapon skins found.");
        return;
    }

    // Calculate column widths
    let max_weapon_width = skins.iter()
        .map(|s| s.weapon.len())
        .max()
        .unwrap_or(6)
        .max(6); // minimum width for "Weapon" header

    let max_paint_width = skins.iter()
        .map(|s| s.paint_name.len())
        .max()
        .unwrap_or(9)
        .max(9); // minimum width for "PaintName" header

    // Sort skins for display
    let mut sorted_skins: Vec<_> = skins.iter().collect();
    sorted_skins.sort_by(|a, b| {
        a.weapon.cmp(&b.weapon)
            .then_with(|| a.paint_name.cmp(&b.paint_name))
    });

    // Print header
    println!();
    println!("┌─{}─┬─{}─┬─────────────────────┐", 
        "─".repeat(max_weapon_width), 
        "─".repeat(max_paint_width)
    );
    println!("│ {:<width1$} │ {:<width2$} │ Stickers            │", 
        "Weapon", 
        "PaintName",
        width1 = max_weapon_width,
        width2 = max_paint_width
    );
    println!("├─{}─┼─{}─┼─────────────────────┤", 
        "─".repeat(max_weapon_width), 
        "─".repeat(max_paint_width)
    );

    // Print skin data
    for skin in &sorted_skins {
        let stickers_formatted = skin.format_stickers();
        let truncated_stickers = if stickers_formatted.len() > 19 {
            format!("{}...", &stickers_formatted[..16])
        } else {
            stickers_formatted
        };

        println!("│ {:<width1$} │ {:<width2$} │ {:<19} │", 
            skin.weapon,
            skin.paint_name,
            truncated_stickers,
            width1 = max_weapon_width,
            width2 = max_paint_width
        );
    }

    println!("└─{}─┴─{}─┴─────────────────────┘", 
        "─".repeat(max_weapon_width), 
        "─".repeat(max_paint_width)
    );
    println!();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_format_stickers() {
        let skin_no_stickers = WeaponSkinData::new(
            "AK-47".to_string(),
            "Redline".to_string(),
            Vec::new(),
        );
        assert_eq!(skin_no_stickers.format_stickers(), "[]");

        let skin_with_stickers = WeaponSkinData::new(
            "AK-47".to_string(),
            "Redline".to_string(),
            vec!["Sticker1".to_string(), "Sticker2".to_string()],
        );
        assert_eq!(skin_with_stickers.format_stickers(), "[Sticker1;Sticker2]");
    }
}
