@echo off
rem Starts the Strings Separator. On the first run uv fetches Python and the packages (pyproject.toml,
rem uv.lock); nothing else has to be installed.
rem   run.bat                      the page in the browser, on the usual port (5959, or the next free one when that is taken)
rem   run.bat 5960                 the page on that port
rem   run.bat piece.mid            the page with that file open (a port may follow: run.bat piece.mid 5960)
rem   run.bat list piece.mid       a command of the program (list, render): whatever is written goes to it
rem kill.bat ends the servers that are running, whatever their ports.
rem
rem (No line here that holds %* stands inside parentheses: a word such as piece(1).mid would end
rem the block there.)
where uv >nul 2>nul
if errorlevel 1 goto nouv
if /i "%~1"=="list" goto command
if /i "%~1"=="render" goto command
if "%~1"=="" goto page
uv run --project "%~dp0." strings-separator %*
goto after

:page
uv run --project "%~dp0." strings-separator serve

:after
rem When it could not be started (the port is taken, say) the window stays open, so that what was
rem said can be read after a double click. The program's exit code is given back all the same.
set "CODE=%errorlevel%"
if not "%CODE%"=="0" pause
exit /b %CODE%

:command
uv run --project "%~dp0." strings-separator %*
exit /b %errorlevel%

:nouv
echo uv was not found. Install it once (https://docs.astral.sh/uv/):
echo   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
echo and run this file again.
pause
exit /b 1
