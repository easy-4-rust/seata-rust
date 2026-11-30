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
cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-mysql-rm-host --all-features --test live_tcc_host --test tcc_preflight --test tcc_mode --no-run --message-format=json > E:/codex-builds/tcc-dynamic-preparation-20261130/host-185.jsonl 2> E:/codex-builds/tcc-dynamic-preparation-20261130/host-185.stderr
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-db-mysql --features tcc --test live_tcc_binding --no-run --message-format=json > E:/codex-builds/tcc-dynamic-preparation-20261130/binding-185.jsonl 2> E:/codex-builds/tcc-dynamic-preparation-20261130/binding-185.stderr
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
cargo +1.85.0 clippy --offline --locked --target x86_64-unknown-linux-gnu -p seata-mysql-rm-host -p seata-db-mysql --all-features --all-targets -- -D warnings > E:/codex-builds/tcc-dynamic-preparation-20261130/clippy-185.log 2>&1
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
