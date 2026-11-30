$env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS='--sysroot=E:/workspaces/workspace-github-easy-4-rust/.seata-linux-185-sysroot'
$env:RUSTDOCFLAGS='--sysroot=E:/workspaces/workspace-github-easy-4-rust/.seata-linux-185-sysroot'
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
cargo +1.85.0 test --offline --locked --target x86_64-unknown-linux-gnu -p seata-at --test mysql_string_functions --test mysql_numeric_functions --test mysql_scalar_functions --test mysql_case_expressions --test mysql_dml_selection --no-run --message-format=json > D:/Temp/seata-string-gnu-185.jsonl 2> D:/Temp/seata-string-gnu-185-build.stderr
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
cargo +1.85.0 clippy --offline --locked --target x86_64-unknown-linux-gnu -p seata-at -p seata-db-mysql -p seata-orm-rbatis -p seata-orm-seaorm --all-targets --all-features -- -D warnings
exit $LASTEXITCODE
