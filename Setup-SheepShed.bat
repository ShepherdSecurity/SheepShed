@echo off
setlocal
title SheepShed setup
rem Run on MainServer. Safe to run again: it keeps your settings and your data.

rem Step 2 can update this very file, and Windows reads a .bat while it runs. So run from a copy.
if "%~1"=="copied" goto main
copy /y "%~f0" "%TEMP%\Setup-SheepShed-running.bat" >nul
if errorlevel 1 goto main
"%TEMP%\Setup-SheepShed-running.bat" copied
:main

set "CLONES=C:\Github Clones"
set "REPO=%CLONES%\SheepShed"
set "DOCKERDIR=%REPO%\deploy\docker"
set "ENVFILE=%DOCKERDIR%\sheepshed.env"

echo.
echo === 1 of 5: Checking Git and Docker ===
where git >nul 2>&1
if errorlevel 1 goto nogit
docker info >nul 2>&1
if errorlevel 1 goto nodocker
echo Both are ready.

echo.
echo === 2 of 5: Getting the code ===
if not exist "%CLONES%" mkdir "%CLONES%"
if exist "%REPO%\.git" goto pull
git clone https://github.com/ShepherdSecurity/SheepShed.git "%REPO%"
if errorlevel 1 goto nocode
goto havecode
:pull
git -C "%REPO%" pull --ff-only
if errorlevel 1 goto nocode
:havecode
if not exist "%DOCKERDIR%\sheepshed.env.example" goto nocode

echo.
echo === 3 of 5: Settings ===
if exist "%ENVFILE%" goto haveenv
copy "%DOCKERDIR%\sheepshed.env.example" "%ENVFILE%" >nul
if errorlevel 1 goto noenv
echo Made a new settings file.
:haveenv
rem Fill in SESSION_SECRET only if it is blank. It is never shown on screen.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=$env:ENVFILE; $t=[IO.File]::ReadAllText($p); $b=New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); $s=[Convert]::ToBase64String($b); $n=[regex]::Replace($t,'(?m)^SESSION_SECRET=[ \t]*(?=\r?$)','SESSION_SECRET='+$s); [IO.File]::WriteAllText($p,$n,(New-Object Text.UTF8Encoding $false))"
if errorlevel 1 goto noenv

:edit
echo.
echo Notepad is opening your settings. Fill these in from Keeper, with no quotes or spaces:
echo   GOOGLE_CLIENT_ID       same as SheepImages
echo   GOOGLE_CLIENT_SECRET   same as SheepImages
echo   ALLOWED_EMAILS         your shepherdsecurity.mn address
echo   GITHUB_TOKEN           the read-only SheepShed token, turns on automatic updates
echo   ANTHROPIC_API_KEY      the SheepShed AI key, can wait
echo SESSION_SECRET is already done. Leave it alone.
start "" notepad "%ENVFILE%"
echo.
echo Save the file in Notepad, then come back here.
pause

set "MISSING="
call :need GOOGLE_CLIENT_ID
call :need GOOGLE_CLIENT_SECRET
call :need ALLOWED_EMAILS
call :need SESSION_SECRET
if defined MISSING goto edit
findstr /r /c:"^GITHUB_TOKEN=[A-Za-z0-9]" "%ENVFILE%" >nul
if errorlevel 1 echo NOTE: GITHUB_TOKEN is blank, so SheepShed will NOT update itself.
findstr /r /c:"^ANTHROPIC_API_KEY=[A-Za-z0-9]" "%ENVFILE%" >nul
if errorlevel 1 echo NOTE: ANTHROPIC_API_KEY is blank, so the AI is off for now.

echo.
echo === 4 of 5: Building and starting (a few minutes the first time) ===
cd /d "%DOCKERDIR%"
docker compose up -d --build
if errorlevel 1 goto nostart

echo.
echo === 5 of 5: Waiting for it to be healthy ===
set /a TRIES=0
:wait
set "STATE="
for /f "delims=" %%s in ('docker inspect -f "{{.State.Health.Status}}" sheepshed 2^>nul') do set "STATE=%%s"
if "%STATE%"=="healthy" goto good
set /a TRIES+=1
if %TRIES% GEQ 30 goto sick
timeout /t 5 /nobreak >nul
goto wait

:good
echo.
echo SheepShed is running and healthy.
echo Opening https://sheepshed.fd-fantasy.com
echo If the page does not load, check the Cloudflare hostname: it should point to http://localhost:8093
start "" https://sheepshed.fd-fantasy.com
goto end

:need
findstr /r /c:"^%~1=[A-Za-z0-9+/]" "%ENVFILE%" >nul
if not errorlevel 1 exit /b 0
echo STILL BLANK: %~1
set "MISSING=1"
exit /b 0

:nogit
echo Git was not found. Install Git for Windows, then run this again.
goto end
:nodocker
echo Docker is not answering. Open Docker Desktop, wait until it says it is running, then run this again.
goto end
:nocode
echo Could not get the SheepShed code. The message above says why.
goto end
:noenv
echo Could not write the settings file: %ENVFILE%
goto end
:nostart
echo Docker could not build or start it. Copy the error above.
goto end
:sick
echo It started but is not healthy yet. Here is its log. Check it for keys before you share it.
docker logs --tail 60 sheepshed
goto end

:end
echo.
pause
