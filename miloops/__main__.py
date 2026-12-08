import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Start MiloOps on this machine.")
    parser.add_argument("--port", type=int, default=8040)
    args = parser.parse_args()
    uvicorn.run("miloops.app:app", host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
