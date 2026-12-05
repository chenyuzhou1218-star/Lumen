@echo off
rem Lumen in any terminal: put this folder on PATH, then run `codedoctor fix "..."` in your project folder.
rem The portable download has its own Python in ..\python; the setup.ps1 install has ..\.venv (as Lumen.cmd).
setlocal
set "LUMEN_PY=%~dp0..\python\python.exe"
if exist "%LUMEN_PY%" goto portable
set "LUMEN_EXE=%~dp0..\.venv\Scripts\codedoctor.exe"
if exist "%LUMEN_EXE%" goto venv
echo Lumen's Python was not found next to this folder: unpack the whole portable download, or run setup.ps1 first. 1>&2
exit /b 1
:portable
"%LUMEN_PY%" -m codedoctor %*
exit /b %errorlevel%
:venv
"%LUMEN_EXE%" %*
exit /b %errorlevel%
