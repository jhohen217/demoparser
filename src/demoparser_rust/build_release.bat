@echo off
echo Building Demoparser Full Release Version...
echo.

if not exist "Cargo.toml" (
    echo Error: Cargo.toml not found in current directory
    echo Make sure you're running this script from the demoparser_rust directory
    pause
    exit /b 1
)

echo Current directory: %CD%
echo.

REM Clean existing build artifacts
echo Cleaning previous build artifacts...
cargo clean
if %ERRORLEVEL% neq 0 (
    echo Warning: Failed to clean previous build artifacts. Continuing anyway...
)
echo.

REM Create release directory if it doesn't exist
set RELEASE_DIR=%CD%\release
if not exist "%RELEASE_DIR%" (
    echo Creating release directory...
    mkdir "%RELEASE_DIR%"
)

REM Build all workspace components together (shares compiled dependencies)
echo Building all workspace components in release mode...
echo This may take several minutes...
echo.

echo Building entire workspace (optimized - dependencies compiled once)...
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
echo Step 3/4: Copying release files...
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
)

if not exist "%RELEASE_DIR%\CollectionBrowser.exe" (
    echo Warning: Failed to copy CollectionBrowser.exe to release directory
)

REM Verify build was successful
echo.
echo Step 4/4: Verifying build...
if exist "%RELEASE_DIR%\Demoparser.exe" (
    echo Demoparser.exe successfully built and copied to release directory
) else (
    echo.
    echo *** BUILD VERIFICATION FAILED ***
    echo Could not find Demoparser.exe in release directory
    pause
    exit /b 1
)

if exist "%RELEASE_DIR%\CollectionBrowser.exe" (
    echo CollectionBrowser.exe successfully built and copied to release directory
) else (
    echo.
    echo *** BUILD VERIFICATION FAILED ***
    echo Could not find CollectionBrowser.exe in release directory
    pause
    exit /b 1
)

echo.
echo *** FULL BUILD SUCCESSFUL ***
echo.
echo The release executable is located at:
echo %RELEASE_DIR%\Demoparser.exe
echo.
echo You can now run the demoparser with:
echo %RELEASE_DIR%\Demoparser.exe "path\to\demo\directory"
echo.

pause
