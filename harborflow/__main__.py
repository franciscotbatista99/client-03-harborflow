from __future__ import annotations
import argparse, os, uvicorn

def main() -> None:
    parser = argparse.ArgumentParser(description="Run HarborFlow API server")
    parser.add_argument("--host", default=os.environ.get("HARBORFLOW_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("HARBORFLOW_PORT") or os.environ.get("PORT") or "8000"))
    args = parser.parse_args()
    uvicorn.run("harborflow.app:app", host=args.host, port=args.port, reload=False)

if __name__ == "__main__":
    main()
