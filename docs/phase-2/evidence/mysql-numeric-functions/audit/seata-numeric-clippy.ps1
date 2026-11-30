$env:CARGO_HOME='E:/workspaces/workspace-github-easy-4-rust/.seata-cargo-cache'
$env:TEMP='D:/Temp';$env:TMP='D:/Temp';$env:CARGO_PROFILE_DEV_DEBUG='0';$env:CARGO_PROFILE_TEST_DEBUG='0';$env:CARGO_INCREMENTAL='0';$env:CARGO_BUILD_JOBS='2'
foreach($version in @('1.99.0','1.85.0')) {
$env:CARGO_TARGET_DIR=if($version -eq '1.85.0'){'E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug-185'}else{'E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug'}
cargo "+$version" clippy --offline --locked -p seata-at -p seata-db-mysql -p seata-orm-rbatis -p seata-orm-seaorm --all-targets -- -D warnings > "D:/Temp/seata-numeric-$version-clippy.stdout" 2> "D:/Temp/seata-numeric-$version-clippy.stderr"
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
}
