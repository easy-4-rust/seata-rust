$taskEvidence='E:/workspaces/workspace-github-easy-4-rust/seata-rust-phase09-validation/docs/phase-2/evidence/linux-tc-mtls/20261130_043856_ac7675cd'
$env:CARGO_HOME='E:/workspaces/workspace-github-easy-4-rust/.seata-cargo-cache';$env:TEMP='D:/Temp';$env:TMP='D:/Temp';$env:CARGO_PROFILE_DEV_DEBUG='0';$env:CARGO_PROFILE_TEST_DEBUG='0';$env:CARGO_INCREMENTAL='0';$env:CARGO_BUILD_JOBS='2'
foreach($version in @('1.99.0','1.85.0')) {
 $env:CARGO_TARGET_DIR=if($version -eq '1.85.0'){'E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug-185'}else{'E:/workspaces/workspace-github-easy-4-rust/.seata-target-nodebug'}
 & cargo "+$version" test --offline --locked -p seata-transport --features tls --test tls_transport --test live_tc_tls_sidecar 1> "$taskEvidence/windows-$version-tests.log" 2> "$taskEvidence/windows-$version-tests.stderr.log"
 if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
 & cargo "+$version" clippy --offline --locked -p seata-transport --features tls --test tls_transport --test live_tc_tls_sidecar -- -D warnings 1> "$taskEvidence/windows-$version-clippy.log" 2> "$taskEvidence/windows-$version-clippy.stderr.log"
 if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
 Write-Output "$version target tests and strict Clippy passed"
}

