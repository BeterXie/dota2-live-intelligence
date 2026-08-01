from __future__ import annotations

import uvicorn

from app.api import create_app

app = create_app()


def main() -> None:
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
