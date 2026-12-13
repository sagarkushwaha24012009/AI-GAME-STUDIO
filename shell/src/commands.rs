use crate::paths::{app_paths_summary, default_data_dir, is_safe_local_dir};
use crate::sidecar::{SidecarEndpoint, SidecarManager};
use crate::window::{bounds_path, save_bounds, WindowBounds};
use std::path::PathBuf;
use std::process::Command;
use tauri::State;

/// IPC 1: Return authenticated loopback endpoint + per-launch Bearer token.
#[tauri::command]
pub fn get_sidecar_endpoint(manager: State<'_, SidecarManager>) -> Result<SidecarEndpoint, String> {
    manager.get_endpoint()
}

/// IPC 2: Restart Python sidecar and rotate Bearer token cleanly.
#[tauri::command]
pub fn restart_sidecar(manager: State<'_, SidecarManager>) -> Result<SidecarEndpoint, String> {
    manager.start_or_restart(Some(default_data_dir()))
}

/// IPC 3: Return safe application data, log, and backup directories.
#[tauri::command]
pub fn get_app_paths() -> serde_json::Value {
    app_paths_summary()
}

/// IPC 4: Validate a chosen workspace directory (never UNC, never traversal).
#[tauri::command]
pub fn validate_workspace_folder(path: String) -> Result<String, String> {
    let candidate = PathBuf::from(&path);
    if !is_safe_local_dir(&candidate) {
        return Err("Selected folder must be a clean local absolute path".to_string());
    }
    Ok(candidate.to_string_lossy().to_string())
}

/// IPC 5: Open a validated local directory in the OS file manager.
#[tauri::command]
pub fn open_in_file_manager(path: String) -> Result<(), String> {
    let target = PathBuf::from(&path);
    if !is_safe_local_dir(&target) || !target.exists() {
        return Err("Path does not exist or is outside local safety boundaries".to_string());
    }
    #[cfg(target_os = "windows")]
    Command::new("explorer.exe")
        .arg(&target)
        .spawn()
        .map_err(|e| e.to_string())?;
    #[cfg(target_os = "macos")]
    Command::new("open")
        .arg(&target)
        .spawn()
        .map_err(|e| e.to_string())?;
    #[cfg(target_os = "linux")]
    Command::new("xdg-open")
        .arg(&target)
        .spawn()
        .map_err(|e| e.to_string())?;
    Ok(())
}

/// IPC 6: Persist desktop window dimensions inside app data directory.
#[tauri::command]
pub fn save_window_state(bounds: WindowBounds) -> Result<(), String> {
    let file = bounds_path(&default_data_dir());
    save_bounds(&file, &bounds)
}

/// IPC 7: Inspect shell supervisor state (without exposing raw token).
#[tauri::command]
pub fn get_shell_health(manager: State<'_, SidecarManager>) -> serde_json::Value {
    match manager.get_endpoint() {
        Ok(ep) => serde_json::json!({
            "sidecar_running": true,
            "base_url": ep.base_url,
            "pid": ep.pid,
            "restart_count": ep.restart_count,
        }),
        Err(e) => serde_json::json!({
            "sidecar_running": false,
            "error": e,
        }),
    }
}
