@echo off
setlocal

where python >nul 2>&1 && (set "PY=python") || (
    where py >nul 2>&1 && (set "PY=py -3") || (
        echo Python 3.10+ not found. Install Python from https://www.python.org first.
        pause
        exit /b 1
    )
)

%PY% -c "import hid, mss, numpy, pyaudiowpatch" >nul 2>&1
if errorlevel 1 (
    echo Installing required dependencies...
    %PY% -m pip install -r "%~dp0requirements.txt" || (pause & exit /b 1)
)

where pythonw.exe >nul 2>&1 && (
    start "" pythonw.exe "%~dp0music_rgb.py" --hidden
) || (
    start "" pyw "%~dp0music_rgb.py" --hidden
)
