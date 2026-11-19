"""Keep terminal capture results even if later numeric-report bookkeeping fails.

This records process evidence only. Native cleanup, source/pose audits and
qualification remain separate checks. There is no implicit capture retry.
"""
from pathlib import Path
import subprocess
import time

from . import numeric_evidence_destination_2000947_v1 as large


def run_capture(command, observation, metadata, save, *, runner=None, pin=None):
    runner = subprocess.run if runner is None else runner
    pin = large.pin if pin is None else pin
    result = dict(metadata, schema='durable-native-capture-attempt.v1',
                  command=list(command), observation_path=str(observation),
                  state='capture_running', started_at_unix_ns=time.time_ns(),
                  conversion_qualified=False)
    save(result)
    try:
        process = runner(command, capture_output=True, text=True, timeout=600)
    except BaseException as error:
        result.update(state='capture_runner_failed', error=str(error),
                      finished_at_unix_ns=time.time_ns())
        save(result)
        raise
    result.update(state='capture_returned', capture_python_exit_code=process.returncode,
                  stdout=process.stdout[-10000:], stderr=process.stderr[-10000:],
                  finished_at_unix_ns=time.time_ns())
    # Persist the real child status BEFORE any report hashing or parsing.
    save(result)
    try:
        if Path(observation).is_file():
            result['observation'] = pin(observation)
        result['state'] = 'capture_returned_metadata_checked'
        save(result)
    except BaseException as error:
        result.update(state='capture_returned_metadata_failed', metadata_error=str(error))
        save(result)
        raise
    return result
