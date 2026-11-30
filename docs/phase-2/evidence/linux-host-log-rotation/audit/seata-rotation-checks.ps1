$env:CARGO_HOME='E:/workspaces/workspace-github-easy-4-rust/.seata-cargo-cache'
$env:TEMP='D:/Temp';$env:TMP='D:/Temp';$env:CARGO_PROFILE_DEV_DEBUG='0';$env:CARGO_PROFILE_TEST_DEBUG='0';$env:CARGO_INCREMENTAL='0';$env:CARGO_BUILD_JOBS='2'
foreach($version in @('1.99.0','1.85.0')) {
 $env:CARGO_TARGET_DIR=if($version -eq '1.85.0'){'E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug-185'}else{'E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug'}
 cargo "+$version" test --offline --locked -p seata-observability --features structured_log_file,structured_log_layer,client_readiness,mysql > "D:/Temp/seata-rotation-$version-observability-tests.stdout" 2> "D:/Temp/seata-rotation-$version-observability-tests.stderr"
 if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
 cargo "+$version" test --offline --locked -p seata-mysql-rm-host > "D:/Temp/seata-rotation-$version-host-tests.stdout" 2> "D:/Temp/seata-rotation-$version-host-tests.stderr"
 if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
 cargo "+$version" clippy --offline --locked -p seata-observability --features structured_log_file,structured_log_layer,client_readiness,mysql --all-targets -- -D warnings > "D:/Temp/seata-rotation-$version-observability-clippy.stdout" 2> "D:/Temp/seata-rotation-$version-observability-clippy.stderr"
 if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
 cargo "+$version" clippy --offline --locked -p seata-mysql-rm-host --all-targets -- -D warnings > "D:/Temp/seata-rotation-$version-host-clippy.stdout" 2> "D:/Temp/seata-rotation-$version-host-clippy.stderr"
 if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
}
