@echo off
rem Ends the Strings Separator servers that are running on this computer (the page's server, started
rem by run.bat), on whatever port they were started.
rem   kill.bat            every Strings Separator server that is running
rem   kill.bat 5960       only the one on that port (several ports may be written)
rem   kill.bat list       only says which are running: nothing is ended
rem They are found by asking: every program that listens on this computer's own address
rem (127.0.0.1) is asked who it is, and only one that answers as a Strings Separator is ended.
rem It is asked to end itself, as Ctrl+C would end it, so that the window run.bat started closes
rem by itself; one that does not end is ended outright.
rem Other programs are left alone. Nothing is lost by it but what was not saved in the page.
setlocal enabledelayedexpansion
set "ONLY="
set "LIST="
:words
rem An empty word ("%PORT%" with PORT not set) is passed over: only the end of the words ends them.
if [%1]==[] goto look
if "%~1"=="" (
  shift
  goto words
)
if /i "%~1"=="list" (set "LIST=1") else (set "ONLY=!ONLY! %~1 ")
shift
goto words

:look
set /a FOUND=0, FAILED=0
rem The lines of netstat for what listens on 127.0.0.1: the address with its port, and the process.
for /f "tokens=2,5" %%a in ('netstat -ano -p TCP ^| findstr /c:"127.0.0.1:" ^| findstr /c:"0.0.0.0:0"') do (
  for /f "tokens=2 delims=:" %%p in ("%%a") do call :ask %%p %%b
)
if %FOUND%==0 (
  if defined ONLY (echo No Strings Separator server is running on port%ONLY%) else (echo No Strings Separator server is running.)
)
if %FAILED% gtr 0 exit /b 1
exit /b 0

:ask
rem %1: a port somebody listens on; %2: the process that does.
rem It is asked directly, whatever proxy the computer is set to use.
if defined ONLY (
  echo "%ONLY%" | findstr /c:" %1 " >NUL
  if errorlevel 1 exit /b 0
)
curl -s -m 1 --noproxy "*" -D - -o NUL http://127.0.0.1:%1/api/status 2>NUL | findstr /i /b /c:"Server: strings-separator/" >NUL
if errorlevel 1 exit /b 0
set /a FOUND+=1
if defined LIST (
  echo A Strings Separator server is running on port %1 ^(process %2^).
  exit /b 0
)
rem First it is asked to end itself (POST /api/quit): it answers, then ends as Ctrl+C would end it,
rem and the program ends well, so that run.bat does not wait for a key. Its process is looked for
rem once a second (ping waits a second, with a keyboard or without), ten times at most; its number
rem stands between spaces in the line tasklist gives for it, whatever the system's language.
curl -s -m 2 --noproxy "*" -X POST -H "Content-Type: application/json" --data "{}" http://127.0.0.1:%1/api/quit 2>NUL | findstr /l /c:"\"ending\": true" >NUL
if errorlevel 1 goto outright
set /a WAITED=0
:waiting
ping -n 2 127.0.0.1 >NUL
tasklist /FI "PID eq %2" /NH 2>NUL | findstr /c:" %2 " >NUL
if errorlevel 1 (
  echo Ended the Strings Separator server on port %1 ^(process %2^).
  exit /b 0
)
set /a WAITED+=1
if %WAITED% lss 10 goto waiting
rem Its number still there, it may since have been given to another program, the server having ended: it is
rem ended outright only while that process still listens on the port it was found on.
set "LISTENS="
for /f "tokens=2,5" %%a in ('netstat -ano -p TCP ^| findstr /c:"0.0.0.0:0"') do if "%%a %%b"=="127.0.0.1:%1 %2" set "LISTENS=1"
if not defined LISTENS (
  echo Ended the Strings Separator server on port %1 ^(process %2^).
  exit /b 0
)
:outright
rem One that did not say it ends, or did not end, is ended outright. Only the server itself: a
rem browser it opened may be its child, and is not ours to close.
taskkill /PID %2 /F >NUL 2>NUL
if errorlevel 1 (
  echo The Strings Separator server on port %1 ^(process %2^) could not be ended.
  set /a FAILED+=1
) else (
  echo Ended the Strings Separator server on port %1 ^(process %2^).
)
exit /b 0
