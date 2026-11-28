@echo off
setlocal
set "SCRIPT=%~dp0copy-signing-keystore-secret.ps1"

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%"
set "RESULT=%ERRORLEVEL%"

echo.
if not "%RESULT%"=="0" (
    echo Copying the keystore secret failed. Read the error above.
)

pause
exit /b %RESULT%
