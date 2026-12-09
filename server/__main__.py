"""Run the Umamusume JP Private Server via `python -m server`."""

import uvicorn

from server.config import get_settings


def main() -> None:
    cfg = get_settings()
    uvicorn.run("server.main:app", host=cfg.host, port=cfg.port, reload=False)


if __name__ == "__main__":
    main()
