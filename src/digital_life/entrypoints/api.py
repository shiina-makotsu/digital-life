import os

import uvicorn

from digital_life.api.app import create_app
from digital_life.config import Settings


def main() -> None:
    port = int(os.getenv("DL_PORT", "8765"))
    uvicorn.run(
        create_app(Settings.from_environment()), host="127.0.0.1", port=port, access_log=False
    )


if __name__ == "__main__":
    main()
