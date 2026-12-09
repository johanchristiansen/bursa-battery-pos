@echo off
title BURSA BATTERY POS LAUNCHER
color 0B
cd /d "%~dp0"
echo ============================================================
echo           BURSA BATTERY - SISTEM KASIR POINT OF SALE
echo ============================================================
echo.
python run_pos.py
pause
