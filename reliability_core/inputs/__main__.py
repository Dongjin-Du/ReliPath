"""Start the local editor with python -m reliability_core.inputs."""

import argparse
import threading

from .web import launch


def main():
    parser = argparse.ArgumentParser(description="relipath · 本地可靠性工作台")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    editor = launch(port=args.port, open_browser=not args.no_browser)
    print("relipath", editor.url, "  Ctrl+C 退出", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        editor.close()


if __name__ == "__main__":
    main()
