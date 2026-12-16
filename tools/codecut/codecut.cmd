@echo off
setlocal
if defined CODECUT_PYTHON (
  "%CODECUT_PYTHON%" "%~dp0codecut.py" %*
) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%~dp0codecut.py" %*
) else (
  python "%~dp0codecut.py" %*
)
exit /b %errorlevel%
