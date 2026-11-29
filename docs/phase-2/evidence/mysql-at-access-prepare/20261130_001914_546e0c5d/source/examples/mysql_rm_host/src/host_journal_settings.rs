use std::path::PathBuf;

/// 专属持久日志的显式路径和容量，不创建父目录或自动清理记录。
/// 对应 Java: RM 资源生命周期职责；Rust 持久日志扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HostJournalSettings {
    pub(crate) path: PathBuf,
    pub(crate) max_branches: usize,
    pub(crate) max_file_bytes: u64,
    pub(crate) max_record_bytes: usize,
    pub(crate) max_leases: usize,
}
