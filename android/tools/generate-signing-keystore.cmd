@echo off
setlocal
set "SCRIPT=%~dp0generate-signing-keystore.ps1"

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%"
set "RESULT=%ERRORLEVEL%"

echo.
if not "%RESULT%"=="0" (
    echo Keystore generation did not complete. Read the error above.
) else (
    echo Keystore generation completed.
)

pause
exit /b %RESULT%
