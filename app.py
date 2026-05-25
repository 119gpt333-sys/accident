from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from generator import generate_hwpx

ROOT = Path(__file__).resolve().parent
IS_VERCEL = bool(os.environ.get("VERCEL"))
INDEX = ROOT / "index.html"
OUTPUT = Path("/tmp/accident-report-html-output") if IS_VERCEL else ROOT / "output"
ASSETS = ROOT / "assets"
APP_VERSION = "2026-05-25-1825-github-vercel-ready"

app = FastAPI(title="사고상황보고서 HWPX 생성 도구")
app.mount("/output", StaticFiles(directory=str(OUTPUT)), name="output") if OUTPUT.exists() else None
app.mount("/assets", StaticFiles(directory=str(ASSETS)), name="assets") if ASSETS.exists() else None


def _load_env_key(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    for env_path in [ROOT / ".env", Path.home() / ".hermes" / ".env"]:
        if not env_path.exists():
            continue
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip().strip('"').strip("'")
    return ""


def _extract_json_object(text: str) -> dict[str, Any]:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise
        obj = json.loads(match.group(0))
    if not isinstance(obj, dict):
        raise ValueError("OCR response is not a JSON object")
    return obj


def _normalize_timeline_rows(rows: Any) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    if not isinstance(rows, list):
        return normalized
    for row in rows:
        if not isinstance(row, dict):
            continue
        time = str(row.get("time") or "").strip()
        action = str(row.get("action") or "").strip()
        if not time and not action:
            continue
        normalized.append({"time": time, "action": action})
    return normalized


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html = INDEX.read_text(encoding="utf-8").replace("__APP_VERSION__", APP_VERSION)
    return HTMLResponse(html, headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"})


@app.get("/index.html", response_class=HTMLResponse)
def index_html() -> HTMLResponse:
    return index()


@app.post("/generate-hwpx")
async def generate(request: Request) -> FileResponse:
    try:
        data: dict[str, Any] = await request.json()
        out = generate_hwpx(data)
        return FileResponse(
            path=str(out),
            media_type="application/octet-stream",
            filename=out.name,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/ocr-timeline")
async def ocr_timeline(request: Request) -> JSONResponse:
    """Extract timeline rows from an uploaded image data URL using OpenAI vision."""
    try:
        data: dict[str, Any] = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="요청 JSON을 읽을 수 없습니다.") from exc

    image_data = str(data.get("imageData") or "").strip()
    if not image_data.startswith("data:image/"):
        raise HTTPException(status_code=400, detail="이미지 파일만 OCR로 불러올 수 있습니다.")

    api_key = _load_env_key("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY가 없어 사진 OCR을 실행할 수 없습니다.")

    prompt = """
너는 대한민국 소방 사고상황보고서의 '시간대별 조치사항' 표를 OCR로 정리하는 도우미다.
이미지에서 시간과 조치사항을 읽어 JSON만 반환해라.
규칙:
- 출력 형식은 반드시 {"timeline":[{"time":"HH:MM","action":"..."}],"reviewRequired":true} 형태다.
- 날짜는 버리고 시각만 HH:MM 형식으로 정규화한다. 예: 0:53, 00.53, 00시53분 -> 00:53.
- 한 조치사항이 여러 줄이면 자연스럽게 한 문장으로 합친다.
- 표 제목, 쪽번호, 불필요한 머리말은 제외한다.
- 읽기 애매한 글자는 추측하지 말고 가능한 범위만 쓰고 reviewRequired를 true로 둔다.
- JSON 외 설명 문장은 절대 쓰지 마라.
""".strip()

    payload = {
        "model": os.environ.get("TIMELINE_OCR_MODEL", "gpt-4o-mini"),
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "You extract Korean fire-service timeline tables from images and return strict JSON."},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_data}},
                ],
            },
        ],
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:500]
        raise HTTPException(status_code=500, detail=f"사진 OCR API 오류: {detail}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"사진 OCR 실행 실패: {exc}") from exc

    try:
        result = json.loads(raw)
        content = result["choices"][0]["message"]["content"]
        parsed = _extract_json_object(content)
        rows = _normalize_timeline_rows(parsed.get("timeline"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"사진 OCR 결과를 해석할 수 없습니다: {exc}") from exc

    return JSONResponse({"timeline": rows, "reviewRequired": bool(parsed.get("reviewRequired", True))})


@app.get("/health")
def health() -> JSONResponse:
    return JSONResponse({"ok": True, "app": "accident-report-hwpx", "version": APP_VERSION})
