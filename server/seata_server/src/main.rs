//! 独立 TC 进程入口；不输出配置或原始驱动错误。
use seata_server::{TcHost, TcHostError, TcProcessControl};
use std::{
    io::{self, Write},
    path::PathBuf,
    process::ExitCode,
};
use tokio::sync::{oneshot, watch};
fn event(name: &str) -> Result<(), TcHostError> {
    emit(serde_json::json!({"schema_version":1,"event":name}))
}
fn emit(value: serde_json::Value) -> Result<(), TcHostError> {
    let mut out = io::stdout().lock();
    writeln!(out, "{value}")
        .and_then(|_| out.flush())
        .map_err(|_| TcHostError::Io)
}
fn main() -> ExitCode {
    match command() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            let _ = emit(
                serde_json::json!({"schema_version":1,"event":"error","reason":error.to_string()}),
            );
            ExitCode::from(1)
        }
    }
}
fn command() -> Result<(), TcHostError> {
    let args = std::env::args_os().skip(1).take(5).collect::<Vec<_>>();
    if args.len() == 1 && args[0] == "--help" {
        println!(
            "seata-server check CONFIG | migrate-fresh CONFIG | run CONFIG [--stdin-shutdown]"
        );
        return Ok(());
    }
    if args.len() < 2 || args.len() > 3 {
        return Err(TcHostError::Invalid);
    }
    let action = args[0].to_str().ok_or(TcHostError::Invalid)?;
    let stdin = args.len() == 3 && args[2] == "--stdin-shutdown";
    if !matches!(action, "check" | "migrate-fresh" | "run")
        || (args.len() == 3 && (!stdin || action != "run"))
    {
        return Err(TcHostError::Invalid);
    }
    let host = TcHost::load(&PathBuf::from(&args[1]))?;
    if action == "check" {
        return event("configuration_validated");
    }
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()
        .map_err(|_| TcHostError::Runtime)?;
    runtime.block_on(async {
        if action=="migrate-fresh" {host.migrate_fresh().await?;return event("schema_initialized");}
        let mut control=TcProcessControl::new(stdin)?;let (stop,receiver)=watch::channel(false);let (ready,mut started)=oneshot::channel();let running=host.run(receiver,ready);tokio::pin!(running);let mut published=false;
        loop {
            tokio::select!{biased;
                result=&mut running=>{result?;return event("stopped");}
                request=control.wait()=>{let _=stop.send(true);running.await?;request?;return event("stopped");}
                address=&mut started,if !published=>{published=true;if let Ok(address)=address {if emit(serde_json::json!({"schema_version":1,"event":"ready","pid":std::process::id(),"address":address.to_string()})).is_err(){let _=stop.send(true);running.await?;return Err(TcHostError::Io);}}}
            }
        }
    })
}
