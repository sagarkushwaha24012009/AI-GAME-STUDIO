pub mod commands;
pub mod paths;
pub mod sidecar;
pub mod window;

use crate::paths::default_data_dir;
use crate::sidecar::SidecarManager;
use tauri::Manager;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let manager = SidecarManager::new();
    if let Err(err) = manager.start_or_restart(Some(default_data_dir())) {
        eprintln!("Warning: UAGS sidecar failed automatic launch: {err}");
    }

    tauri::Builder::default()
        .manage(manager)
        .invoke_handler(tauri::generate_handler![
            commands::get_sidecar_endpoint,
            commands::restart_sidecar,
            commands::get_app_paths,
            commands::validate_workspace_folder,
            commands::open_in_file_manager,
            commands::save_window_state,
            commands::get_shell_health,
        ])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                let state = window.state::<SidecarManager>();
                state.shutdown();
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running UAGS Tauri desktop shell");
}
