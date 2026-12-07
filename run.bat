@echo off
rem TTS Local - double click de chay app. Dong cua so nay = tat app.
chcp 65001 >nul
title TTS Local
cd /d "%~dp0"
set URL=http://127.0.0.1:8000

rem --- App dang chay roi thi chi mo trinh duyet
netstat -ano | findstr /R /C:"127.0.0.1:8000 .*LISTENING" >nul
if not errorlevel 1 (
  echo App dang chay san, mo trinh duyet...
  start "" %URL%
  exit /b 0
)

rem --- Backend: tao moi truong Python lan dau / cap nhat thu vien khi requirements.txt doi
if not exist "backend\.venv\Scripts\python.exe" (
  echo [1/3] Tao moi truong Python lan dau...
  python -m venv backend\.venv || goto :nopython
)
powershell -NoProfile -Command "$m='backend\.venv\.req-ok'; if ((Test-Path $m) -and ((Get-Item $m).LastWriteTime -ge (Get-Item 'backend\requirements.txt').LastWriteTime)) { exit 0 } else { exit 1 }"
if errorlevel 1 (
  echo [1/3] Cai thu vien Python...
  backend\.venv\Scripts\python -m pip install -q --disable-pip-version-check -r backend\requirements.txt || goto :fail
  type nul > backend\.venv\.req-ok
)

rem --- Frontend: cai node_modules lan dau, build lai khi ma nguon doi
if not exist "frontend\node_modules" (
  echo [2/3] Cai thu vien giao dien...
  pushd frontend
  call npm install --no-fund --no-audit || (popd & goto :fail)
  popd
)
powershell -NoProfile -Command "$d='frontend\dist\index.html'; if (-not (Test-Path $d)) { exit 1 }; $t=(Get-Item $d).LastWriteTime; $n=Get-ChildItem frontend\src,frontend\index.html,frontend\package.json -Recurse -File | Where-Object { $_.LastWriteTime -gt $t } | Select-Object -First 1; if ($n) { exit 1 } else { exit 0 }"
if errorlevel 1 (
  echo [2/3] Build giao dien...
  pushd frontend
  call npm run build || (popd & goto :fail)
  popd
)

backend\.venv\Scripts\python -c "import sys; sys.path.insert(0, 'backend'); import media; sys.exit(0 if media.find() else 1)" 2>nul || echo Luu y: chua thay ffmpeg trong PATH. Tao phu de va long tieng video can: winget install Gyan.FFmpeg

rem --- Mo trinh duyet khi server san sang
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i=0; $i -lt 60; $i++) { try { Invoke-WebRequest '%URL%/api/status' -UseBasicParsing -TimeoutSec 2 | Out-Null; Start-Process '%URL%'; break } catch { Start-Sleep -Milliseconds 500 } }"

echo [3/3] Dang chay TTS Local tai %URL%
echo       Dong cua so nay de tat app.
echo.
cd backend
.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8000
echo.
echo App da dung.
pause
exit /b 0

:nopython
echo Khong tim thay Python. Cai Python 3.12+ tu https://www.python.org/downloads/ (tick "Add to PATH") roi chay lai.
pause
exit /b 1

:fail
echo Co loi khi cai dat - xem thong bao phia tren.
pause
exit /b 1
