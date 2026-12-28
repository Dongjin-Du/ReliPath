"""Entry point for the bundled Windows interpreter. Child processes never run main."""

import os
import sys
import threading
import traceback


def main():
    import ctypes
    import msvcrt
    from ctypes import wintypes

    # One inherited write handle for startup, one manual-reset event for exit.
    write_handle, stop_handle = map(int, sys.argv[1:])
    fd = msvcrt.open_osfhandle(write_handle, os.O_WRONLY | os.O_BINARY)
    with os.fdopen(fd, "wb", buffering=0) as startup:
        try:
            from reliability_core.inputs import launch

            wait = ctypes.WinDLL("kernel32", use_last_error=True).WaitForSingleObject
            wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            wait.restype = wintypes.DWORD
            close_requested = threading.Event()
            server = launch(open_browser=False, on_exit=close_requested.set)
            startup.write(f"{server.server_port}\n".encode("ascii"))
        except Exception:
            startup.write(("ERROR " + traceback.format_exc()[-2800:]).encode("utf-8")[:3400])
            raise
    try:
        while not close_requested.is_set():
            result = wait(stop_handle, 200)
            if result == 0:
                break
            if result != 258:  # WAIT_TIMEOUT
                raise ctypes.WinError(ctypes.get_last_error())
    finally:
        server.close()


if __name__ == "__main__":
    main()
