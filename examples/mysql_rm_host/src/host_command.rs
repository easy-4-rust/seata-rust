use crate::{HostArguments, HostError};
use std::{ffi::OsString, path::PathBuf};

/// 保留操作系统路径的命令解析结果，不在解析期间读文件或启动运行时。
/// 对应 Java: 服务启动参数解析职责；Rust CLI 扩展。
pub enum HostCommand {
    /// 仅打印帮助。
    Help,
    /// 仅打印单一来源版本。
    Version,
    /// 运行显式指定的 RM 宿主。
    Run(HostArguments),
}
impl HostCommand {
    /// 参数为不含程序名的操作系统参数；返回严格命令，未知/重复/缺失项返回用法错误。
    pub fn parse(args: impl IntoIterator<Item = OsString>) -> Result<Self, HostError> {
        let args: Vec<_> = args.into_iter().collect();
        if args.len() == 1 && args[0] == "--help" {
            return Ok(Self::Help);
        }
        if args.len() == 1 && args[0] == "--version" {
            return Ok(Self::Version);
        }
        let mut client = None;
        let mut host = None;
        let mut stdin = false;
        let mut check_config = false;
        let mut args = args.into_iter();
        while let Some(arg) = args.next() {
            if arg == "--check-config" && !check_config {
                check_config = true;
                continue;
            }
            if arg == "--stdin-shutdown" && !stdin {
                stdin = true;
                continue;
            }
            let slot = if arg == "--client-config" {
                &mut client
            } else if arg == "--host-config" {
                &mut host
            } else {
                return Err(HostError::usage());
            };
            if slot.is_some() {
                return Err(HostError::usage());
            }
            let value = PathBuf::from(args.next().ok_or_else(HostError::usage)?);
            if !value.is_absolute() {
                return Err(HostError::usage());
            }
            *slot = Some(value);
        }
        if check_config && stdin {
            return Err(HostError::usage());
        }
        Ok(Self::Run(HostArguments {
            client_config: client.ok_or_else(HostError::usage)?,
            host_config: host.ok_or_else(HostError::usage)?,
            stdin_shutdown: stdin,
            check_config,
        }))
    }

    /// 无参数；返回稳定的无颜色帮助文本。
    pub fn help() -> &'static str {
        "seata-mysql-rm-host --client-config ABSOLUTE_PATH --host-config ABSOLUTE_PATH [--check-config | --stdin-shutdown]\nseata-mysql-rm-host --help\nseata-mysql-rm-host --version\n"
    }
}
