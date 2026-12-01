"""Re-read original marker after observing a potentially slow Docker exit state."""
import json
import time


def wait_json(path,process,seconds=60):
    deadline=time.monotonic()+seconds
    while True:
        try:return json.loads(path.read_bytes())
        except (FileNotFoundError,PermissionError,json.JSONDecodeError):pass
        if process.poll() is not None:
            try:return json.loads(path.read_bytes())
            except (FileNotFoundError,PermissionError,json.JSONDecodeError) as error:raise RuntimeError('Client stopped before complete '+path.name) from error
        if time.monotonic()>=deadline:raise TimeoutError('Complete JSON marker deadline '+path.name)
        time.sleep(.01)
