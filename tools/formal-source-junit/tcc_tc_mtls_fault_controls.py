"""Combine exact report semantics, actual TLS identities and reviewed reconnect controls."""
from pathlib import Path
from tcc_tc_mtls_review_controls import run as tls_controls
from tcc_report_loss_host_controls import run as report_controls
from verify_tcc_tc_mtls_fault_runtime import verify


def run(out):
    tls=tls_controls(out,verifier=verify)
    report=report_controls(out,control_root=Path('D:/codex-builds'),verifier=verify)
    return dict(tls=tls,report=report,rejected=tls['rejected']+report['rejected'])
