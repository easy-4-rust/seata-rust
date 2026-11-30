use crate::StructuredLogRotationConfig;
use std::{
    fs::{self, OpenOptions},
    io,
    path::{Path, PathBuf},
};
use tokio::fs::File;

/// 只管理本次独占创建目录中的单调段名，父目录与同 UID 属于部署信任域。
/// 对应 Java: 无直接对象；WP07 Rust 文件任务内部轮转状态。
pub(crate) struct LogRotation {
    directory: PathBuf,
    sequence: u64,
    oldest: u64,
    maximum_files: u64,
}
impl LogRotation {
    /// 参数为绝对新目录和留存预算；返回唯一轮转状态及新建第一段，不接管任何既有目录。
    pub(crate) fn create(
        directory: &Path,
        config: StructuredLogRotationConfig,
    ) -> io::Result<(Self, std::fs::File)> {
        let mut builder = fs::DirBuilder::new();
        builder.recursive(false);
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
        }
        builder.create(directory)?;
        let state = Self {
            directory: directory.to_owned(),
            sequence: 1,
            oldest: 1,
            maximum_files: config.maximum_files,
        };
        let mut options = OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let file = options.open(state.path(1))?;
        Ok((state, file))
    }
    fn path(&self, sequence: u64) -> PathBuf {
        self.directory.join(format!("segment-{sequence:020}.jsonl"))
    }
    /// 无参数；独占创建下一空段；调用方须先同步原段，不覆盖名称碰撞的文件。
    pub(crate) async fn create_next(&mut self) -> io::Result<File> {
        let metadata = tokio::fs::symlink_metadata(&self.directory).await?;
        if !metadata.is_dir() || metadata.file_type().is_symlink() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid rotation directory",
            ));
        }
        let sequence = self.sequence.checked_add(1).ok_or_else(|| {
            io::Error::new(io::ErrorKind::InvalidInput, "rotation sequence exhausted")
        })?;
        let mut options = tokio::fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            options.mode(0o600);
        }
        let next = options.open(self.path(sequence)).await?;
        self.sequence = sequence;
        Ok(next)
    }
    /// 无参数；只删除本任务编号范围内超额的最旧普通段，不递归删除或跟随符号链接。
    pub(crate) async fn prune(&mut self) -> io::Result<()> {
        if self.sequence - self.oldest < self.maximum_files {
            return Ok(());
        }
        let path = self.path(self.oldest);
        let metadata = tokio::fs::symlink_metadata(&path).await?;
        if !metadata.is_file() || metadata.file_type().is_symlink() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid retained log segment",
            ));
        }
        tokio::fs::remove_file(path).await?;
        self.oldest += 1;
        Ok(())
    }
}
