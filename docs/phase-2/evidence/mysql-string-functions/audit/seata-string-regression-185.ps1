$env:TEMP='D:/Temp'
$env:TMP='D:/Temp'
$env:CARGO_HOME='E:/workspaces/workspace-github-easy-4-rust/.seata-cargo-cache'
$env:CARGO_TARGET_DIR='E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug-185'
$env:CARGO_PROFILE_DEV_DEBUG='0'
$env:CARGO_PROFILE_TEST_DEBUG='0'
$env:CARGO_INCREMENTAL='0'
cargo +1.85.0 test --offline --locked -j 2 --workspace
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
cargo +1.85.0 clippy --offline --locked -j 2 -p seata-at -p seata-db-mysql -p seata-orm-rbatis -p seata-orm-seaorm --all-targets --all-features -- -D warnings
exit $LASTEXITCODE
