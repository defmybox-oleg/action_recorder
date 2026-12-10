@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
set "VENDOR=vendor\playwright\__init__.py"

if not exist "%PY%" goto no_venv
"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 goto broken_venv
"%PY%" -m action_recorder version >nul 2>nul
if not errorlevel 1 goto run

if exist "%VENDOR%" goto offline
echo Пакет не установлен в окружении. Ставлю заново, нужен интернет.
"%PY%" -m pip install -e .
if errorlevel 1 goto error
goto run

:no_venv
if exist "%VENDOR%" goto offline
goto create

:broken_venv
echo Окружение .venv не работает: его перенесли с другого компьютера.
if exist "%VENDOR%" goto offline
echo Переименую его и создам заново.
if exist ".venv_old" goto rename_twice
ren .venv ".venv_old"
goto create

:rename_twice
if exist ".venv_old2" goto rename_thrice
ren .venv ".venv_old2"
goto create

:rename_thrice
ren .venv ".venv_old3"
goto create

:offline
echo Запуск на зависимостях из папки vendor, без интернета.
python -c "import sys" >nul 2>nul
if errorlevel 1 goto no_python
python -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)" >nul 2>nul
if errorlevel 1 goto version_mismatch
set "PYTHONPATH=%~dp0src;%~dp0vendor"
python -m action_recorder gui %*
if errorlevel 1 goto error
exit /b 0

:version_mismatch
echo.
echo Внимание: офлайн-зависимости собраны под Python 3.12, а установлен другой.
echo Пришли вывод команды: py -0p
goto pause_error

:create
set "BASE="
where python >nul 2>nul
if errorlevel 1 goto try_py
python -c "import sys" >nul 2>nul
if errorlevel 1 goto try_py
set "BASE=python"
goto have_base

:try_py
py -3 -c "import sys" >nul 2>nul
if errorlevel 1 goto no_python
set "BASE=py -3"

:have_base
echo Создаю окружение: %BASE%
%BASE% -m venv .venv
if errorlevel 1 goto error

echo Ставлю зависимости. Для этого нужен интернет.
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 goto error
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto error
goto run

:run
"%PY%" -m action_recorder gui %*
if errorlevel 1 goto error
exit /b 0

:no_python
echo.
echo Python не найден в PATH.
echo Установи Python 3.12 или новее и при установке включи "Add Python to PATH".
goto pause_error

:error
echo.
echo Не удалось запустить. Код ошибки: %errorlevel%
echo Если ошибка при установке зависимостей, проверь интернет или прокси.

:pause_error
pause
exit /b 1
