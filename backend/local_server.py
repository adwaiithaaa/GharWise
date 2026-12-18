"""Local Python FastAPI dev server runner (also preserves GharWiseRequestHandler import)."""

import os
import uvicorn

from .lambda_handler import lambda_handler  # noqa: F401


def main() -> None:
    port = int(os.getenv("PORT", "8000"))
    print(f"GharWise FastAPI Backend running on http://127.0.0.1:{port}")
    uvicorn.run("backend.fastapi_app:app", host="127.0.0.1", port=port, reload=False)


if __name__ == "__main__":
    main()
