$env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS='--sysroot=E:/workspaces/workspace-github-easy-4-rust/.seata-linux-185-sysroot'
$env:CARGO_HOME='E:/workspaces/workspace-github-easy-4-rust/.seata-cargo-cache'
$env:CARGO_TARGET_DIR='E:/workspaces/workspace-github-easy-4-rust/.seata-linux-runtime-target-185'
$env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER='D:/Temp/seata-linux-cc.cmd'
$env:CC_x86_64_unknown_linux_gnu='D:/Temp/seata-linux-cc.cmd'
$env:AR_x86_64_unknown_linux_gnu='E:/workspaces/workspace-github-easy-4-rust/.seata-node-linux/zig-ar.cmd'
$env:ZIG_GLOBAL_CACHE_DIR='E:/workspaces/workspace-github-easy-4-rust/.seata-node-linux/zig-global'
$env:ZIG_LOCAL_CACHE_DIR='E:/workspaces/workspace-github-easy-4-rust/.seata-node-linux/zig-local'
$env:TEMP='D:/Temp'
$env:TMP='D:/Temp'
$env:CARGO_PROFILE_DEV_DEBUG='0'
$env:CARGO_PROFILE_TEST_DEBUG='0'
$env:CARGO_INCREMENTAL='0'
$env:CARGO_BUILD_JOBS='2'
cargo +1.85.0 build --offline --locked --target x86_64-unknown-linux-gnu -p seata-mysql-rm-host --message-format=json
if ($LASTEXITCODE -ne 0) {if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}}
cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-client --features experimental_changed_commit,tls --test live_rm_host_recovery --no-run --message-format=json
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}


cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-transport --features tls --test live_tc_tls_sidecar --no-run --message-format=json
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-mysql-rm-host --test startup_control --no-run --message-format=json
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-observability --features structured_log_file,structured_log_layer,client_readiness,mysql --test structured_log_rotation --lib --no-run --message-format=json
exit $LASTEXITCODE
