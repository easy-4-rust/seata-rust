$env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS='--sysroot=E:/workspaces/workspace-github-easy-4-rust/.seata-linux-185-sysroot'
$env:RUSTDOCFLAGS='--sysroot=E:/workspaces/workspace-github-easy-4-rust/.seata-linux-185-sysroot'
$env:CARGO_HOME='E:/workspaces/workspace-github-easy-4-rust/.seata-cargo-cache'
$env:CARGO_TARGET_DIR='E:/workspaces/workspace-github-easy-4-rust/.seata-linux-runtime-target-185'
$env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER='D:/Temp/seata-linux-cc.cmd'
$env:CC_x86_64_unknown_linux_gnu='D:/Temp/seata-linux-cc.cmd'
$env:AR_x86_64_unknown_linux_gnu='E:/workspaces/workspace-github-easy-4-rust/.seata-node-linux/zig-ar.cmd'
$env:ZIG_GLOBAL_CACHE_DIR='E:/workspaces/workspace-github-easy-4-rust/.seata-node-linux/zig-global'
$env:ZIG_LOCAL_CACHE_DIR='E:/workspaces/workspace-github-easy-4-rust/.seata-node-linux/zig-local'
$env:TEMP='E:/codex-builds/linux-xa-preparation-20261130/tmp'
$env:TMP='E:/codex-builds/linux-xa-preparation-20261130/tmp'
$env:CARGO_PROFILE_DEV_DEBUG='0'
$env:CARGO_PROFILE_TEST_DEBUG='0'
$env:CARGO_INCREMENTAL='0'
$env:CARGO_BUILD_JOBS='2'
cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-db-mysql --features xa,transport_tls --test live_xa_host_producer --test live_xa_binding --test live_xa_java --test live_xa_permissions --test live_xa_access --no-run --message-format=json > E:/codex-builds/xa-access-preparation-20261130/producer-185.jsonl 2> E:/codex-builds/xa-access-preparation-20261130/producer-185.stderr
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
cargo +1.85.0 build --offline --locked --target x86_64-unknown-linux-gnu -p seata-mysql-rm-host --features xa --message-format=json > E:/codex-builds/xa-access-preparation-20261130/host-185.jsonl 2> E:/codex-builds/xa-access-preparation-20261130/host-185.stderr
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
cargo +1.85.0 clippy --offline --locked --target x86_64-unknown-linux-gnu -p seata-db-mysql -p seata-mysql-rm-host --features seata-db-mysql/xa,seata-db-mysql/transport_tls,seata-mysql-rm-host/xa --all-targets -- -D warnings
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}

cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-transport --features tls --test live_tc_tls_sidecar --no-run --message-format=json > E:/codex-builds/xa-access-preparation-20261130/sidecar-185.jsonl 2> E:/codex-builds/xa-access-preparation-20261130/sidecar-185.stderr
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
