"""Harmless executable stand-in for process-runner tests; never runs make."""

import json
import os
import sys

mode = os.environ.get("VELES_TEST_CHILD_MODE", "inspect")
if mode == "inspect":
    print(
        json.dumps(
            {
                "argv": sys.argv[1:],
                "cwd": os.getcwd(),
                "make_environment": {
                    key: os.environ.get(key)
                    for key in ("GNUMAKEFLAGS", "MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS")
                },
                "sentinel": os.environ.get("VELES_TEST_SENTINEL"),
            }
        )
    )
elif mode == "fail":
    print("child stdout", flush=True)
    print("child stderr", file=sys.stderr, flush=True)
    sys.exit(7)
elif mode == "output":
    for index in range(1024):
        print(f"{index:04d}:" + "x" * 128)
elif mode == "quiet":
    pass
else:
    raise ValueError(f"unexpected test mode: {mode}")
