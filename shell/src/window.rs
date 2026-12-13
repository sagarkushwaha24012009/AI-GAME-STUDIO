use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct WindowBounds {
    pub width: u32,
    pub height: u32,
    pub x: i32,
    pub y: i32,
    pub maximized: bool,
}

impl Default for WindowBounds {
    fn default() -> Self {
        Self {
            width: 1360,
            height: 860,
            x: 80,
            y: 60,
            maximized: false,
        }
    }
}

pub fn save_bounds(state_file: &Path, bounds: &WindowBounds) -> Result<(), String> {
    if let Some(parent) = state_file.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let json = serde_json::to_string_pretty(bounds).map_err(|e| e.to_string())?;
    let tmp = state_file.with_extension("tmp");
    fs::write(&tmp, json).map_err(|e| e.to_string())?;
    fs::rename(&tmp, state_file).map_err(|e| e.to_string())?;
    Ok(())
}

pub fn load_bounds(state_file: &Path) -> WindowBounds {
    fs::read_to_string(state_file)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

pub fn bounds_path(data_dir: &Path) -> PathBuf {
    data_dir.join("window_state.json")
}
