use std::path::PathBuf;

#[derive(Debug, Clone)]
pub struct CliArgs {
    pub track_all_players: Option<bool>,
    pub padding: Option<String>,
    pub collection_nums: Option<Vec<u32>>,
    pub collection_types: CollectionTypeFilter,
    pub output_dir: Option<PathBuf>,
    /// When `Some(false)`, skip writing the `.s2r` file alongside the NPZ.
    /// When `None`, falls back to the config.ini `output_s2r` setting (default: true).
    pub output_s2r: Option<bool>,
}

#[derive(Debug, Clone)]
pub struct CollectionTypeFilter {
    pub ace: Option<bool>,
    pub quad: Option<bool>,
    pub triple: Option<bool>,
    pub multi: Option<bool>,
    pub double: Option<bool>,
    pub single: Option<bool>,
    pub all_types: bool,
}

impl Default for CollectionTypeFilter {
    fn default() -> Self {
        Self {
            ace: None,
            quad: None,
            triple: None,
            multi: None,
            double: None,
            single: None,
            all_types: false,
        }
    }
}
