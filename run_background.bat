@echo off
where pythonw.exe >nul 2>&1 && (
    start "" pythonw.exe "%~dp0music_rgb.py" --hidden
) || (
    start "" pyw "%~dp0music_rgb.py" --hidden
)
