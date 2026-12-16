@echo off
setlocal
if defined CODECUT_PYTHON (
  "%CODECUT_PYTHON%" "%~dp0editor.py" %*
) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%~dp0editor.py" %*
) else (
  python "%~dp0editor.py" %*
)
exit /b %errorlevel%
