@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" goto noenv

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name action_recorder ^
  --paths src ^
  --collect-all playwright ^
  --copy-metadata action-recorder ^
  --copy-metadata playwright ^
  --add-data "src/action_recorder/js;action_recorder/js" ^
  --hidden-import action_recorder.gui.app ^
  --hidden-import PIL.ImageGrab ^
  --hidden-import PIL.Image ^
  tools\exe_entry.py
if errorlevel 1 goto failed

echo.
echo Готово: dist\action_recorder.exe
exit /b 0

:noenv
echo Нет .venv. Сначала запусти start.bat или создай окружение.
exit /b 1

:failed
echo Сборка не удалась.
pause
exit /b 1
