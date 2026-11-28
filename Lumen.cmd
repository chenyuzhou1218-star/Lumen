@echo off
rem Start Lumen: with the Python inside this folder (the portable download) or the .venv setup.ps1 makes.
set "PYW=%~dp0python\pythonw.exe"
if not exist "%PYW%" set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYW%" (echo Run setup.ps1 first. & pause & exit /b 1)
start "" /D "%~dp0" "%PYW%" -m codedoctor.desktop.app
