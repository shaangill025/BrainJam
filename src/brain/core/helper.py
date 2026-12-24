"""Start a helper program apart from this one, so that Ctrl-C in the terminal does not stop it in the middle of its work."""
import signal
import subprocess

SIGNALS = {-signal.SIGINT, -signal.SIGTERM, -signal.SIGHUP}


def run_apart(command: list[str], **options) -> subprocess.CompletedProcess:
    """The new program leaves the terminal group only after it started. A signal in that moment stops it before it did any work, so it runs once more."""
    r = subprocess.run(command, start_new_session=True, **options)
    return subprocess.run(command, start_new_session=True, **options) if r.returncode in SIGNALS else r
