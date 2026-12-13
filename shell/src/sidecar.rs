use rand::RngCore;
use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SidecarReadyLine {
    pub uags_ready: bool,
    pub host: String,
    pub port: u16,
    pub pid: u32,
    pub version: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct SidecarEndpoint {
    pub base_url: String,
    pub token: String,
    pub pid: u32,
    pub restart_count: u32,
}

pub struct SidecarState {
    pub endpoint: Option<SidecarEndpoint>,
    pub child: Option<Child>,
    pub restart_count: u32,
}

pub struct SidecarManager {
    inner: Mutex<SidecarState>,
}

/// Generate a URL-safe 32-byte (256-bit) cryptographically random Bearer token.
pub fn generate_bearer_token() -> String {
    let mut bytes = [0u8; 32];
    rand::thread_rng().fill_bytes(&mut bytes);
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(64);
    for b in bytes {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0f) as usize] as char);
    }
    out
}

pub fn parse_ready_line(line: &str) -> Result<SidecarReadyLine, String> {
    let parsed: SidecarReadyLine =
        serde_json::from_str(line.trim()).map_err(|e| format!("Invalid readiness JSON: {e}"))?;
    if !parsed.uags_ready {
        return Err("Sidecar reported uags_ready=false".to_string());
    }
    if parsed.host != "127.0.0.1" && parsed.host != "localhost" {
        return Err(format!("Refusing non-loopback sidecar host: {}", parsed.host));
    }
    if parsed.port == 0 {
        return Err("Sidecar returned ephemeral port 0".to_string());
    }
    Ok(parsed)
}

#[cfg(target_os = "windows")]
fn assign_kill_on_close_job(child: &Child) {
    use std::os::windows::io::AsRawHandle;

    #[repr(C)]
    struct IoCounters {
        read_op: u64,
        write_op: u64,
        other_op: u64,
        read_tx: u64,
        write_tx: u64,
        other_tx: u64,
    }
    #[repr(C)]
    struct BasicLimitInfo {
        per_process_user_time: i64,
        per_job_user_time: i64,
        limit_flags: u32,
        minimum_working_set: usize,
        maximum_working_set: usize,
        active_process_limit: u32,
        affinity: usize,
        priority_class: u32,
        scheduling_class: u32,
    }
    #[repr(C)]
    struct ExtendedLimitInfo {
        basic: BasicLimitInfo,
        io: IoCounters,
        process_mem_limit: usize,
        job_mem_limit: usize,
        peak_process_mem: usize,
        peak_job_mem: usize,
    }

    extern "system" {
        fn CreateJobObjectW(attrs: *const std::ffi::c_void, name: *const u16) -> *mut std::ffi::c_void;
        fn SetInformationJobObject(
            job: *mut std::ffi::c_void,
            class: i32,
            info: *const std::ffi::c_void,
            len: u32,
        ) -> i32;
        fn AssignProcessToJobObject(job: *mut std::ffi::c_void, proc_h: *mut std::ffi::c_void) -> i32;
    }

    const JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: u32 = 0x0000_2000;
    const JOB_OBJECT_EXTENDED_LIMIT_INFORMATION: i32 = 9;

    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if !job.is_null() {
            let mut info: ExtendedLimitInfo = std::mem::zeroed();
            info.basic.limit_flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(
                job,
                JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                &info as *const _ as *const std::ffi::c_void,
                std::mem::size_of::<ExtendedLimitInfo>() as u32,
            );
            AssignProcessToJobObject(job, child.as_raw_handle() as *mut std::ffi::c_void);
            // Deliberately keep `job` handle open for the shell lifetime so OS kills tree on exit.
        }
    }
}

#[cfg(not(target_os = "windows"))]
fn assign_kill_on_close_job(_child: &Child) {}

fn resolve_python_executable() -> PathBuf {
    if let Ok(explicit) = std::env::var("UAGS_PYTHON_EXE") {
        return PathBuf::from(explicit);
    }
    let dev_venv = PathBuf::from("../.venv/Scripts/python.exe");
    if dev_venv.is_file() {
        return dev_venv;
    }
    PathBuf::from("python")
}

impl SidecarManager {
    pub fn new() -> Self {
        Self {
            inner: Mutex::new(SidecarState {
                endpoint: None,
                child: None,
                restart_count: 0,
            }),
        }
    }

    pub fn start_or_restart(&self, data_dir: Option<PathBuf>) -> Result<SidecarEndpoint, String> {
        let mut guard = self.inner.lock().map_err(|_| "Sidecar lock poisoned".to_string())?;
        if let Some(mut old) = guard.child.take() {
            let _ = old.kill();
            let _ = old.wait();
            guard.restart_count = guard.restart_count.saturating_add(1);
        }

        let token = generate_bearer_token();
        let py = resolve_python_executable();

        let mut cmd = Command::new(&py);
        // Rule: token ONLY delivered over stdin — NEVER argv or environment variables.
        cmd.args(["-m", "uags", "--host", "127.0.0.1", "--port", "0", "--token-stdin"]);
        if let Some(dir) = data_dir {
            cmd.arg("--data-dir").arg(dir);
        }
        cmd.stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit());

        let mut child = cmd
            .spawn()
            .map_err(|e| format!("Failed to spawn Python sidecar ({}): {e}", py.display()))?;
        assign_kill_on_close_job(&child);

        if let Some(mut stdin) = child.stdin.take() {
            writeln!(stdin, "{token}").map_err(|e| format!("Failed writing stdin token: {e}"))?;
            stdin.flush().map_err(|e| format!("Failed flushing stdin token: {e}"))?;
        }

        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| "Sidecar stdout pipe unavailable".to_string())?;
        let mut reader = BufReader::new(stdout);
        let mut line = String::new();
        reader
            .read_line(&mut line)
            .map_err(|e| format!("Failed reading sidecar readiness banner: {e}"))?;

        let ready = parse_ready_line(&line)?;
        let ep = SidecarEndpoint {
            base_url: format!("http://{}:{}", ready.host, ready.port),
            token,
            pid: ready.pid,
            restart_count: guard.restart_count,
        };
        guard.endpoint = Some(ep.clone());
        guard.child = Some(child);
        Ok(ep)
    }

    pub fn get_endpoint(&self) -> Result<SidecarEndpoint, String> {
        let guard = self.inner.lock().map_err(|_| "Sidecar lock poisoned".to_string())?;
        guard
            .endpoint
            .clone()
            .ok_or_else(|| "Sidecar is not running".to_string())
    }

    pub fn shutdown(&self) {
        if let Ok(mut guard) = self.inner.lock() {
            if let Some(mut child) = guard.child.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
            guard.endpoint = None;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn generates_distinct_high_entropy_tokens() {
        let t1 = generate_bearer_token();
        let t2 = generate_bearer_token();
        assert_eq!(t1.len(), 64);
        assert_ne!(t1, t2);
    }

    #[test]
    fn parses_loopback_ready_line_and_rejects_wildcard() {
        let ok = r#"{"uags_ready":true,"host":"127.0.0.1","port":51234,"pid":999,"version":"0.1.0"}"#;
        let parsed = parse_ready_line(ok).expect("valid loopback ready banner");
        assert_eq!(parsed.port, 51234);

        let bad = r#"{"uags_ready":true,"host":"0.0.0.0","port":51234,"pid":999,"version":"0.1.0"}"#;
        assert!(parse_ready_line(bad).is_err());
    }
}
