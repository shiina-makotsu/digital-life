@echo off
if defined DIGITAL_LIFE_PYTHON (
  "%DIGITAL_LIFE_PYTHON%" "%~dp0launcher.py" %*
) else (
  py -3.12 "%~dp0launcher.py" %*
)
exit /b %errorlevel%
