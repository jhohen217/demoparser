use ahash::AHashMap;
use parser::second_pass::variants::VarVec;

// Helper functions to extract values from the dataframe
pub fn get_i32_value(
    df: &AHashMap<u32, parser::second_pass::variants::PropColumn>,
    prop_id: &u32,
    index: usize,
) -> Option<i32> {
    if let Some(column) = df.get(prop_id) {
        if let Some(VarVec::I32(values)) = &column.data {
            if let Some(Some(value)) = values.get(index) {
                return Some(*value);
            }
        }
    }
    None
}

pub fn get_u64_value(
    df: &AHashMap<u32, parser::second_pass::variants::PropColumn>,
    prop_id: &u32,
    index: usize,
) -> Option<u64> {
    if let Some(column) = df.get(prop_id) {
        if let Some(VarVec::U64(values)) = &column.data {
            if let Some(Some(value)) = values.get(index) {
                return Some(*value);
            }
        }
    }
    None
}

pub fn get_f32_value(
    df: &AHashMap<u32, parser::second_pass::variants::PropColumn>,
    prop_id: &u32,
    index: usize,
) -> Option<f32> {
    if let Some(column) = df.get(prop_id) {
        if let Some(VarVec::F32(values)) = &column.data {
            if let Some(Some(value)) = values.get(index) {
                return Some(*value);
            }
        }
    }
    None
}

pub fn get_string_value(
    df: &AHashMap<u32, parser::second_pass::variants::PropColumn>,
    prop_id: &u32,
    index: usize,
) -> Option<String> {
    if let Some(column) = df.get(prop_id) {
        if let Some(VarVec::String(values)) = &column.data {
            if let Some(Some(value)) = values.get(index) {
                return Some(value.clone());
            }
        }
    }
    None
}

pub fn truncate_string(s: &str, max_len: usize) -> String {
    if s.len() <= max_len {
        s.to_string()
    } else {
        format!("{}...", &s[..max_len - 3])
    }
}
