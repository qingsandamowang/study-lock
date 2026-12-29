"""Run the planner from a source checkout, no installation needed."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from study_lock.studio import serve

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Study Lock Studio")
    parser.add_argument("--workspace", type=Path, default=Path.home() / ".study-lock")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    serve(args.workspace, args.port, not args.no_browser)
