"""Same-origin React and aggregate API service. Run from the repository root."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.main import app as analytics
from src.bootstrap import ProvisioningError, ensure_database
from src.config import PROJECT_ROOT
from src.evidence import DOWNLOADS, download_path, read_evidence
from src.experiment_view import load_experiment

DIST = PROJECT_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not (DIST / "index.html").is_file():
        raise RuntimeError("Build the frontend before starting the service.")
    read_evidence()
    if not all(download_path(key).is_file() for key in DOWNLOADS):
        raise RuntimeError("Restore the complete submission directory.")
    try:
        ensure_database()
    except ProvisioningError as exc:
        raise RuntimeError(str(exc)) from None
    load_experiment()
    yield


app = FastAPI(lifespan=lifespan, openapi_url=None)


@app.get("/")
def index():
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


# React uses hash navigation. Only the compiled assets directory needs a static route.
app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
app.mount("/", analytics)
