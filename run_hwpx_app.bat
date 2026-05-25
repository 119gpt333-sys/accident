@echo off
chcp 65001 >nul
title 사고상황보고서 HWPX 생성 도구
echo 사고상황보고서 HWPX 생성 도구를 시작합니다...
echo.
wsl bash -lc "cd /mnt/c/coding/accident-report-html && uv run --with fastapi --with uvicorn uvicorn app:app --host 0.0.0.0 --port 8766"
pause
