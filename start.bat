@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto run

echo Первый запуск: создаю окружение, это займёт пару минут.
python -m venv .venv 2>nul
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if not exist ".venv\Scripts\python.exe" goto error

".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 goto error
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto error

:run
".venv\Scripts\python.exe" -m action_recorder gui %*
if errorlevel 1 goto error
exit /b 0

:error
echo.
echo Не удалось запустить. Код ошибки: %errorlevel%
pause
exit /b 1
