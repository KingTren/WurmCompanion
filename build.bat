@echo off
rem Build Wurm Companion as one exe: dist\WurmCompanion.exe
setlocal
cd /d "%~dp0"
set WC_MUTE=1
if not exist .venv\Scripts\python.exe (
  python -m venv .venv || exit /b 1
  .venv\Scripts\python -m pip install -r requirements-dev.txt || exit /b 1
)
.venv\Scripts\python -m pytest -q tests || exit /b 1
.venv\Scripts\python -m PyInstaller --clean --noconfirm --distpath dist --workpath build wurmcompanion.spec || exit /b 1
start "" /wait dist\WurmCompanion.exe --selftest build\selftest.txt || exit /b 1
type build\selftest.txt
findstr /x /c:"RESULT OK" build\selftest.txt >nul || exit /b 1
endlocal
