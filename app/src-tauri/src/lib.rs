mod sidecar;

use sidecar::{get_sidecar_info, retry_sidecar_start, SidecarState};
use tauri::Manager;

#[tauri::command]
async fn hide_launcher(window: tauri::Window) -> Result<(), String> {
    window.hide().map_err(|e| e.to_string())
}

#[tauri::command]
async fn show_launcher(window: tauri::Window) -> Result<(), String> {
    window.show().map_err(|e| e.to_string())?;
    window.set_focus().map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
async fn close_launcher(window: tauri::Window, state: tauri::State<'_, SidecarState>) -> Result<(), String> {
    state.kill_child();
    window.close().map_err(|e| e.to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let sidecar_state = SidecarState::pending();

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(sidecar_state)
        .setup(|app| {
            let state = app.state::<SidecarState>().inner().clone();
            tauri::async_runtime::spawn(async move {
                let _ = state.start().await;
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_sidecar_info,
            retry_sidecar_start,
            hide_launcher,
            show_launcher,
            close_launcher
        ])
        .build(tauri::generate_context!())
        .expect("error while building tauri application");

    app.run(|app_handle, event| {
        if let tauri::RunEvent::Exit | tauri::RunEvent::ExitRequested { .. } = event {
            if let Some(state) = app_handle.try_state::<SidecarState>() {
                state.kill_child();
            }
        }
    });
}
