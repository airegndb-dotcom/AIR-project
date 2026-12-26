@echo off
rem Trial on this computer only, with sample data. Double-click to start.
cd /d "%~dp0"
py -3 --version >nul 2>&1
if errorlevel 1 (
  echo Python is not installed. Install it from python.org, then try again.
  goto end
)
set APP_DEV=1
if not exist .venv\ready.txt (
  echo First start: preparing. This needs the internet and takes a few minutes.
  py -3 -m venv .venv || goto end
  .venv\Scripts\python -m pip install -q -r requirements.txt || goto end
  .venv\Scripts\python manage.py migrate -v0 || goto end
  .venv\Scripts\python manage.py create_admin admin || goto end
  echo ready> .venv\ready.txt
  echo.
  echo WRITE DOWN the temporary password above.
  pause
)
.venv\Scripts\python manage.py migrate -v0 || goto end
echo Open http://localhost:8000 and keep this window open while you work.
start "" http://localhost:8000
.venv\Scripts\python manage.py runserver
:end
pause
