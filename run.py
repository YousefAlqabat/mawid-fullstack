"""Start the local MAWID server. Set environment variables before launch if needed."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run("backend.app:app", host="127.0.0.1", port=8000, workers=1)
