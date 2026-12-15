@echo off
rem Ends the Strings Separator servers that are running on this computer (the page's server, started
rem by run.bat), on whatever port they were started.
rem   kill.bat            every Strings Separator server that is running
rem   kill.bat 5960       only the one on that port (several ports may be written)
rem   kill.bat list       only says which are running: nothing is ended
rem They are found by asking: every program that listens on this computer's own address
rem (127.0.0.1) is asked who it is, and only one that answers as a Strings Separator is ended.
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
rem Only the server itself: a browser it opened may be its child, and is not ours to close.
taskkill /PID %2 /F >NUL 2>NUL
if errorlevel 1 (
  echo The Strings Separator server on port %1 ^(process %2^) could not be ended.
  set /a FAILED+=1
) else (
  echo Ended the Strings Separator server on port %1 ^(process %2^).
)
exit /b 0
