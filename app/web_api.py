from __future__ import annotations

import csv
import io
import logging
import re
import threading
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.web_schemas import OptimizeRequest, StopInput
from app.services import optimizer_adapter as adapter
from app.services.optimizer_adapter import DashboardInputError

LOGGER = logging.getLogger("logplus.web")
STATIC_DIR = Path(__file__).resolve().parent / "static"
RUN_LOCK = threading.Lock()

app = FastAPI(
    title="4-1 LOGPLUS Route Intelligence",
    version="1.0.0",
    description="Simulation-only Bekasi Pilot dashboard backed by the Phase 14G/14H OR-Tools optimizer.",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    try:
        import importlib.util
        ortools_ready = importlib.util.find_spec("ortools") is not None
    except (ImportError, ValueError):
        ortools_ready = False
    return {
        "status": "ok",
        "service": "4-1 LOGPLUS Route Intelligence",
        "optimizer": "Phase 14G OR-Tools RoutingModel",
        "ortools_available": ortools_ready,
        "dataset_available": adapter.INPUT_ROOT.is_dir(),
        "report_label": "SIMULATION ONLY",
    }


@app.get("/api/sessions")
def sessions() -> dict[str, Any]:
    try:
        return {"items": adapter.get_sessions(), "report_label": "SIMULATION ONLY"}
    except DashboardInputError as exc:
        raise HTTPException(status_code=500, detail={"type": "dataset_error", "message": str(exc)}) from exc


@app.get("/api/sessions/{session_id}")
def session_detail(session_id: str) -> dict[str, Any]:
    try:
        return adapter.get_session(session_id)
    except DashboardInputError as exc:
        raise HTTPException(status_code=404, detail={"type": "session_not_found", "message": str(exc)}) from exc


@app.get("/api/sessions/{session_id}/stops/template.csv")
def stop_template(session_id: str) -> Response:
    try:
        content = adapter.stop_template_csv(session_id)
    except DashboardInputError as exc:
        raise HTTPException(status_code=404, detail={"type": "session_not_found", "message": str(exc)}) from exc
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{session_id}_stops_template.csv"'},
    )


@app.post("/api/sessions/{session_id}/stops/upload")
async def upload_stops(session_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail={"type": "upload_error", "message": "Upload harus berupa file CSV."})
    content = await file.read(2_000_001)
    if len(content) > 2_000_000:
        raise HTTPException(status_code=413, detail={"type": "upload_error", "message": "Ukuran CSV maksimum 2 MB."})
    try:
        items = adapter.parse_uploaded_stops_csv(content, session_id)
        # Validate using the same request schema used by the optimizer.
        validated = [StopInput.model_validate(item).model_dump() for item in items]
        return {"session_id": session_id, "rows": len(validated), "stops": validated, "message": "CSV tervalidasi. Perubahan masih berada di editor browser sampai Run Optimization dijalankan."}
    except DashboardInputError as exc:
        raise HTTPException(status_code=422, detail={"type": "csv_validation", "message": str(exc)}) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail={"type": "csv_validation", "message": str(exc)}) from exc


@app.post("/api/optimize")
def run_optimization(payload: OptimizeRequest) -> JSONResponse:
    if not RUN_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=429, detail={"type": "optimizer_busy", "message": "Optimizer sedang menjalankan sesi lain. Coba lagi setelah proses selesai."})
    try:
        enabled = set(payload.enabled_vehicle_ids)
        if len(enabled) != len(payload.enabled_vehicle_ids):
            raise HTTPException(status_code=422, detail={"type": "input_validation", "message": "Vehicle ID duplikat."})
        request_dict = payload.model_dump(exclude={"stress_test"})
        request_dict.update(payload.stress_test.model_dump())
        if payload.stops is not None:
            request_dict["stops"] = [item.model_dump() for item in payload.stops]
        response = adapter.optimize(request_dict)
        return JSONResponse(response)
    except DashboardInputError as exc:
        message = str(exc)
        if message.startswith("{"):
            try:
                detail = __import__("json").loads(message)
            except ValueError:
                detail = {"type": "input_validation", "code": "INVALID_INPUT", "message": message}
        else:
            detail = {"type": "input_validation", "code": "INVALID_INPUT", "message": message}
        raise HTTPException(status_code=422, detail=detail) from exc
    except RuntimeError as exc:
        request_id = uuid.uuid4().hex[:10]
        LOGGER.exception("Optimizer runtime dependency failure request_id=%s", request_id)
        raise HTTPException(status_code=503, detail={"type": "service_unavailable", "code": "OPTIMIZER_UNAVAILABLE", "message": str(exc), "request_id": request_id}) from exc
    except HTTPException:
        raise
    except Exception as exc:
        request_id = uuid.uuid4().hex[:10]
        LOGGER.exception("Unexpected optimization error request_id=%s", request_id)
        raise HTTPException(status_code=500, detail={"type": "internal_error", "code": "OPTIMIZATION_ERROR", "message": "Terjadi kesalahan internal saat menjalankan optimasi. Periksa log server menggunakan request_id.", "request_id": request_id}) from exc
    finally:
        RUN_LOCK.release()


@app.get("/api/runs/{run_id}")
def run_result(run_id: str) -> dict[str, Any]:
    result = adapter.get_run(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail={"type": "run_not_found", "message": "Hasil optimasi tidak ditemukan atau sudah tidak tersedia."})
    return result


@app.get("/api/runs/{run_id}/route.csv")
def export_route(run_id: str) -> FileResponse:
    if not re.fullmatch(r"[a-f0-9]{12}", run_id):
        raise HTTPException(status_code=404, detail={"type": "run_not_found", "message": "Run ID tidak valid."})
    path = adapter.RUNS_ROOT / run_id / "phase14g_route_plan.csv"
    if not path.is_file():
        raise HTTPException(status_code=404, detail={"type": "export_not_found", "message": "Route plan belum tersedia."})
    return FileResponse(path, media_type="text/csv", filename=f"{run_id}_route_plan.csv")
