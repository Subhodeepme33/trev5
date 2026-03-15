@echo off
title TradeEdge Pro v3
echo.
echo  ================================================
echo    TradeEdge Pro v3 - Full Strategy Suite
echo    Intraday / BTST / Swing / F&O / Options Chain
echo  ================================================
echo.

cd /d "%~dp0"

echo  [1/2] Installing dependencies...
pip install flask kiteconnect anthropic -q --disable-pip-version-check
echo  Done.
echo.

echo  [2/2] Starting server...
echo.
echo  ================================================
echo    Open your browser at: http://localhost:5000
echo  ================================================
echo.

start "" http://localhost:5000
python app.py

pause
