@echo off
echo Building radar_egui_test (release build)...
cargo build --release --bin radar_test
echo.
echo Copying executable to project root...
copy /Y target\release\radar_test.exe radar_test.exe
echo.
echo Build complete! Run with: radar_test.exe
