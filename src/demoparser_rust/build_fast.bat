@echo off
echo Building Demoparser (Fast/Incremental Build)...
echo.

if not exist "Cargo.toml" (
    echo Error: Cargo.toml not found in current directory
    echo Make sure you're running this script from the demoparser_rust directory
    pause
    exit /b 1
)

echo Current directory: %CD%
echo.
echo NOTE: This is an incremental build - it will only rebuild changed components
echo For a full clean build, use build_release.bat instead
echo.

REM Create release directory if it doesn't exist
set RELEASE_DIR=%CD%\release
if not exist "%RELEASE_DIR%" (
    echo Creating release directory...
    mkdir "%RELEASE_DIR%"
)

REM Build entire workspace with incremental compilation (no cargo clean)
echo Building entire workspace in release mode (incremental)...
echo This should be much faster than a full build...
echo Dependencies like DuckDB will only be built once and shared!
echo.

cargo build --release --workspace

if %ERRORLEVEL% neq 0 (
    echo.
    echo *** WORKSPACE BUILD FAILED ***
    echo Check the error messages above for details
    pause
    exit /b 1
)

REM Copy the executables and necessary files to release directory
echo.
echo Copying release files...
copy /Y "target\release\Demoparser.exe" "%RELEASE_DIR%\"
set "UPGRADER=%~dp0..\..\distribution\cs2-demo-upgrade\VersionUpgrade.exe"
if exist "%UPGRADER%" (
    copy /Y "%UPGRADER%" "%RELEASE_DIR%\" || exit /b 1
) else (
    echo Legacy conversion requires VersionUpgrade 2.x beside Demoparser or S2DVR_VERSION_UPGRADE.
)
copy /Y "target\release\CollectionBrowser.exe" "%RELEASE_DIR%\"
copy /Y "config.ini" "%RELEASE_DIR%\"

if not exist "%RELEASE_DIR%\Demoparser.exe" (
    echo Warning: Failed to copy Demoparser.exe to release directory
    pause
    exit /b 1
)

if not exist "%RELEASE_DIR%\CollectionBrowser.exe" (
    echo Warning: Failed to copy CollectionBrowser.exe to release directory
    pause
    exit /b 1
)

echo.
echo *** FAST BUILD SUCCESSFUL ***
echo.
echo The release executable is located at:
echo %RELEASE_DIR%\Demoparser.exe
echo.
echo Build time saved by using incremental compilation!
echo (Dependencies like duckdb were not rebuilt)
echo.

pause
