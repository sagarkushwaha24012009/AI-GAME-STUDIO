use std::path::{Component, Path, PathBuf};

/// Normalize and validate directory paths before opening or forwarding to sidecar.
pub fn is_safe_local_dir(path: &Path) -> bool {
    let raw = path.to_string_lossy();
    if raw.starts_with(r"\\") || raw.starts_with("//") {
        return false; // Reject UNC network paths (Rule / Ch. 29)
    }
    for comp in path.components() {
        if matches!(comp, Component::ParentDir) {
            return false;
        }
    }
    path.is_absolute()
}

pub fn default_data_dir() -> PathBuf {
    if let Ok(explicit) = std::env::var("UAGS_DATA_DIR") {
        return PathBuf::from(explicit);
    }
    #[cfg(target_os = "windows")]
    {
        if let Ok(local) = std::env::var("LOCALAPPDATA") {
            return PathBuf::from(local).join("UAGS");
        }
    }
    std::env::temp_dir().join("uags-data")
}

pub fn app_paths_summary() -> serde_json::Value {
    let data = default_data_dir();
    serde_json::json!({
        "data_dir": data,
        "logs_dir": data.join("logs"),
        "backups_dir": data.join("backups"),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_unc_and_traversal_paths() {
        assert!(!is_safe_local_dir(Path::new(r"\\fileserver\share\proj")));
        assert!(!is_safe_local_dir(Path::new("//fileserver/share/proj")));
        assert!(!is_safe_local_dir(Path::new(r"C:\projects\..\escape")));
    }

    #[test]
    fn accepts_clean_absolute_local_path() {
        #[cfg(target_os = "windows")]
        assert!(is_safe_local_dir(Path::new(r"C:\Users\Dev\UAGS\projects")));
        #[cfg(not(target_os = "windows"))]
        assert!(is_safe_local_dir(Path::new("/tmp/uags/projects")));
    }
}
