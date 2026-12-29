@echo off
rem Trial on this computer only, with sample data. Double-click to start.
rem Works by itself: it downloads the program and its own copy of Python into
rem one folder. It needs no administrator rights and changes nothing else.
setlocal
title Office Server
set "PYVER=3.13.17"
set "CODE=https://github.com/airegndb-dotcom/AIR-project/archive/refs/heads/feature/all-tabs-on-server.zip"
set "PYURL=https://api.nuget.org/v3-flatcontainer/python/%PYVER%/python.%PYVER%.nupkg"
set "APP=%~dp0"
if exist "%APP%manage.py" goto haveapp

set "BASE=%LOCALAPPDATA%\AirOfficeServer"
set "APP=%BASE%\server\"
if exist "%APP%manage.py" goto haveapp
echo [1 of 3] Downloading the program...
if not exist "%BASE%" mkdir "%BASE%"
curl.exe -fL --retry 3 -o "%BASE%\code.zip" "%CODE%"
if errorlevel 1 goto nodownload
tar.exe -xf "%BASE%\code.zip" -C "%BASE%" --strip-components=1
if errorlevel 1 goto failed
del "%BASE%\code.zip"

:haveapp
cd /d "%APP%"
if errorlevel 1 goto failed
set "PY=%APP%python\tools\python.exe"
set APP_DEV=1
if exist ready.txt goto run

if exist "%PY%" goto havepython
echo [2 of 3] Downloading Python...
if not exist python mkdir python
curl.exe -fL --retry 3 -o python.zip "%PYURL%"
if errorlevel 1 goto nodownload
tar.exe -xf python.zip -C python
if errorlevel 1 goto failed
del python.zip

:havepython
echo [3 of 3] Installing. This can take a few minutes...
"%PY%" -m pip install -q --disable-pip-version-check --no-warn-script-location -r requirements.txt
if errorlevel 1 goto nodownload
"%PY%" manage.py migrate -v0
if errorlevel 1 goto failed
rem Optional: without it, scans are read in English only until it can be downloaded.
"%PY%" manage.py get_reader
echo ready> ready.txt

:run
"%PY%" manage.py migrate -v0
if errorlevel 1 goto failed
echo.
"%PY%" manage.py create_demo
if errorlevel 1 goto failed
echo.
echo Password = demo- and then the username, unless you changed it.
echo Your browser will open http://localhost:8000 in a few seconds.
echo Keep this window open while you work. Close it to stop.
start "" /min cmd /c "ping -n 6 127.0.0.1 >nul & start http://localhost:8000"
"%PY%" manage.py runserver 8000 --noreload
goto end

:nodownload
echo.
echo The download or installation did not finish. Check the internet connection and try again.
echo Some office networks block downloads. Then ask your IT person.
goto end

:failed
echo.
echo Something went wrong. Please send a photo of this window.

:end
pause
