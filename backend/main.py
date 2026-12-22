from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.analyzer import analyze_stock, run_screener, search_symbols

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(title="PulseDesk — NSE/BSE Auto-Marked Stock Analyzer", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "app": "PulseDesk NSE/BSE Analyzer"}


@app.get("/api/search")
def api_search(q: str = Query("", description="Stock name or ticker")):
    return {"results": search_symbols(q)}


@app.get("/api/analyze")
def api_analyze(
    symbol: str = Query("RELIANCE.NS", description="Stock ticker e.g. RELIANCE, TCS.NS, INFY.BO"),
    period: str = Query("1y", description="5d, 1mo, 3mo, 6mo, 1y, 2y, 5y"),
    exchange: str = Query("NS", description="NS, BO, or US"),
    force: bool = Query(False),
):
    try:
        return analyze_stock(symbol, period=period, exchange=exchange, force=force)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")


@app.get("/api/screener")
def api_screener(force: bool = Query(False)):
    try:
        rows = run_screener(force=force)
        return {"stocks": rows, "count": len(rows)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Screener failed: {str(e)}")


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index():
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend not found")
    return FileResponse(str(index_path))


@app.head("/")
def head_index():
    return Response(status_code=200)


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)
