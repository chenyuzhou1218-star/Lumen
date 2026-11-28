@echo off
rem Start CodeTools on its own (it also opens inside Lumen with @CodeTools).
set "PYW=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if not exist "%PYW%" set "PYW=pythonw"
rem Lumen's own .venv, when setup.ps1 put the tools' libraries there
if exist "%~dp0..\.venv\Lib\site-packages\playwright" set "PYW=%~dp0..\.venv\Scripts\pythonw.exe"
rem the Python inside the Lumen folder (the portable download)
if exist "%~dp0..\python\pythonw.exe" set "PYW=%~dp0..\python\pythonw.exe"
start "" /D "%~dp0..\tools\codetools" "%PYW%" "%~dp0..\tools\codetools\editor.py"
