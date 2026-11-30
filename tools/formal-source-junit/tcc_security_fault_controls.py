"""Run both fault and security semantic controls against the combined verifier."""
import json
from pathlib import Path
import tcc_report_loss_host_controls as fault_controls
from tcc_security_controls import run as security_controls
from verify_linux_tcc_security import verify


def run(out):
    original=fault_controls.verify
    try:
        fault_controls.verify=verify
        faults=fault_controls.run(out,control_root=Path('D:/codex-builds'))
    finally:fault_controls.verify=original
    security=security_controls(out)
    return dict(faults=faults,security=security,rejected=faults['rejected']+security['rejected'])
