mod app;
mod npz_loader;
mod radar_config;
mod radar_view;
mod playbar;

fn main() -> eframe::Result<()> {
    println!("Starting Radar Test App (egui)...");
    
    let native_options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1200.0, 800.0])
            .with_title("Radar Test - egui"),
        ..Default::default()
    };
    
    eframe::run_native(
        "radar_test",
        native_options,
        Box::new(|cc| Ok(Box::new(app::RadarApp::new(cc)))),
    )
}
