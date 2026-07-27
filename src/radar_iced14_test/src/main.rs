mod app;
mod npz_loader;
mod radar_config;
mod radar_view;
mod playbar;

fn main() -> iced::Result {
    println!("Starting Radar Test App (iced 0.14)...");
    iced::application(app::RadarApp::new, app::update, app::view)
        .subscription(app::subscription)
        .theme(app::theme)
        .run()
}
