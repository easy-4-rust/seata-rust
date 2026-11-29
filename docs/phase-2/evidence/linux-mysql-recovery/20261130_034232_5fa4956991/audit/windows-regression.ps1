$taskRoot='E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation'
$state=Get-Content D:/Temp/seata-linux-mysql-state.json -Raw | ConvertFrom-Json
$env:CARGO_HOME='E:/workspaces/workspace-github-easy-4-rust/.seata-cargo-cache'
$env:TEMP='D:/Temp';$env:TMP='D:/Temp';$env:CARGO_PROFILE_DEV_DEBUG='0';$env:CARGO_PROFILE_TEST_DEBUG='0';$env:CARGO_INCREMENTAL='0';$env:CARGO_BUILD_JOBS='2'
foreach($version in @('1.99.0','1.85.0')) {
 $env:CARGO_TARGET_DIR=if($version -eq '1.85.0'){'E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug-185'}else{'E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug'}
 & cargo "+$version" test --offline --locked -p seata-db-mysql --all-features --lib --test live_rm_recovery --test live_undo_store --test live_linux_checksum 1> "$($state.evidence)/windows-$version-tests.log" 2> "$($state.evidence)/windows-$version-tests.stderr.log"
 if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
 & cargo "+$version" clippy --offline --locked -p seata-db-mysql --all-features --test live_rm_recovery --test live_undo_store --test live_linux_checksum -- -D warnings 1> "$($state.evidence)/windows-$version-clippy.log" 2> "$($state.evidence)/windows-$version-clippy.stderr.log"
 if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
 Write-Output "$version targeted tests and strict Clippy passed"
}
