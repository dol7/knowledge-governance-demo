"""Knowledge Hub API. Every governance rule is enforced here, never in the UI."""
from fastapi import FastAPI

app = FastAPI(title="Knowledge Hub API", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "knowledge-hub-api"}
