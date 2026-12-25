"""Only for tests: Python loads this file when its folder is in PYTHONPATH, and it does nothing without TEST_AUDIT. It writes down each program
that `brain` starts, each connection and each file that it opens to write. The converter runs with `python -I`, so it is not covered here."""
import os
import sys

if os.environ.get("TEST_AUDIT"):
    import json
    log = os.open(os.environ["TEST_AUDIT"], os.O_WRONLY | os.O_APPEND | os.O_CREAT)

    def watch(event, args):
        if event == "subprocess.Popen":
            what = [str(a) for a in args[1]] if isinstance(args[1], (list, tuple)) else [str(args[1])]
        elif event == "socket.connect":
            what = [str(args[1])]
        elif event in ("os.system", "os.exec", "os.posix_spawn"):
            what = [str(args[0])]
        elif event == "open" and isinstance(args[2], int) and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
            what = [os.path.abspath(os.fsdecode(args[0]))] if isinstance(args[0], (str, bytes)) else []
        else:
            return
        if what:
            os.write(log, (json.dumps([event, what]) + "\n").encode())
    sys.addaudithook(watch)
