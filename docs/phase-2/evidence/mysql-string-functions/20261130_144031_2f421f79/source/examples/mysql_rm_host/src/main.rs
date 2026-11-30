//! 薄进程入口：解析、运行、结构化输出与退出码映射。
use seata_mysql_rm_host::{
    HostCommand, HostConfig, HostError, HostLog, HostStartupControl, MySqlRmHost, ProcessControl,
};
use std::{
    io::{self, Write},
    process::ExitCode,
};

fn emit(value: &str) -> io::Result<()> {
    let mut out = io::stdout().lock();
    out.write_all(value.as_bytes())?;
    out.flush()
}
fn main() -> ExitCode {
    let command = match HostCommand::parse(std::env::args_os().skip(1)) {
        Ok(value) => value,
        Err(error) => return fail(error),
    };
    match command {
        HostCommand::Help => output(HostCommand::help()),
        HostCommand::Version => output(concat!(
            "seata-mysql-rm-host ",
            env!("CARGO_PKG_VERSION"),
            "\n"
        )),
        HostCommand::Run(args) => {
            // 静态检查复用正常加载器，不创建运行时、监听器或任何持久日志。
            if args.check_config() {
                return match HostConfig::load(&args) {
                    Ok(_) => output("{\"schema_version\":1,\"event\":\"configuration_validated\",\"static_only\":true}\n"),
                    Err(error) => fail(error),
                };
            }
            let runtime = match tokio::runtime::Builder::new_multi_thread()
                .enable_all()
                .worker_threads(2)
                .build()
            {
                Ok(runtime) => runtime,
                Err(_) => return fail_runtime("runtime_start"),
            };
            match runtime.block_on(async {
                let mut control=ProcessControl::new(args.stdin_shutdown())?;
                let mut config=HostConfig::load(&args)?;
                let mut logging=config.start_process_logging().await?;
                let result=async {
                let startup_control=HostStartupControl::new();
                let starting=MySqlRmHost::start_controlled(config,startup_control.clone());
                tokio::pin!(starting);
                let host=tokio::select! {biased;
                    stop=control.wait()=>{let cause=stop.err().unwrap_or_else(||runtime_error("startup_cancelled"));
                        return Err(startup_control.cancel_and_wait(&mut starting,cause).await);},
                    failure=wait_log_failure(&mut logging)=>return Err(startup_control.cancel_and_wait(&mut starting,failure).await),
                    host=&mut starting=>host?,
                };
                let event=serde_json::json!({"schema_version":1,"event":"started","pid":std::process::id(),"address":host.local_addr().to_string()});
                if let Err(error)=emit(&(event.to_string()+"\n")) {
                    host.shutdown().await?;
                    return if error.kind()==io::ErrorKind::BrokenPipe {Ok(())} else {Err(runtime_error("stdout_write"))};
                }
                let stop=tokio::select! {biased;
                    stop=control.wait()=>stop,
                    failure=wait_log_failure(&mut logging)=>Err(failure),
                };
                let shutdown=host.shutdown().await;
                // 无论停止源是否有效，都先尝试完整资源清理；清理失败优先返回其独立标志。
                shutdown?;stop?;
                Ok(())
                }.await;
                let report=if let Some(logging)=logging {Some(logging.finish(result).await?)} else {result?;None};
                let mut stopped=serde_json::json!({"schema_version":1,"event":"stopped","clean":true});
                if let Some(report)=report {
                    stopped["structured_logs"]=serde_json::json!({"written_records":report.written_records,
                        "synchronized_records":report.synchronized_records,"written_bytes":report.written_bytes,
                        "sync_operations":report.sync_operations});
                }
                match emit(&(stopped.to_string()+"\n")) {
                    Ok(())=>Ok(()),Err(error) if error.kind()==io::ErrorKind::BrokenPipe=>Ok(()),Err(_)=>Err(runtime_error("stdout_write")),
                }
            }) {Ok(())=>ExitCode::SUCCESS,Err(error)=>fail(error)}
        }
    }
}
async fn wait_log_failure(logging: &mut Option<HostLog>) -> HostError {
    if let Some(logging) = logging {
        logging.wait_failure().await
    } else {
        std::future::pending().await
    }
}
fn runtime_error(stage: &'static str) -> HostError {
    HostError::process_failure(stage)
}
fn fail_runtime(stage: &'static str) -> ExitCode {
    fail(runtime_error(stage))
}
fn output(text: &str) -> ExitCode {
    match emit(text) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) if error.kind() == io::ErrorKind::BrokenPipe => ExitCode::SUCCESS,
        Err(_) => fail_runtime("stdout_write"),
    }
}
fn fail(error: HostError) -> ExitCode {
    let _ = writeln!(io::stderr().lock(), "{}", error.diagnostic());
    ExitCode::from(error.exit_code())
}
