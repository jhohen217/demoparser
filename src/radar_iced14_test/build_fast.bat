@echo off
echo Building Radar Test App (Fast/Incremental Build)...
echo.

if not exist "Cargo.toml" (
    echo Error: Cargo.toml not found in current directory
    echo Make sure you're running this script from the radar_iced14_test directory
    pause
    exit /b 1
)

echo Current directory: %CD%
echo.
echo NOTE: This is an incremental build - it will only rebuild changed components
echo.

REM Build in release mode for better performance
echo Building in release mode (incremental)...
echo.

cargo build --release

if %ERRORLEVEL% neq 0 (
    echo.
    echo *** BUILD FAILED ***
    echo Check the error messages above for details
    pause
    exit /b 1
)

echo.
echo *** BUILD SUCCESSFUL ***
echo.
echo The executable is located at:
echo %CD%\target\release\radar_test.exe
echo.
echo To run the app:
echo   target\release\radar_test.exe
echo.
echo Or just run: .\target\release\radar_test.exe
echo.

pause
