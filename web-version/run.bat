@echo off
cd /d "%~dp0"
echo Choose which Python to use:
echo 1 - .venv (new, has flask+numpy)
echo 2 - conda base (D:\Users\vjbli\anaconda3)
echo 3 - conda hunyuan3d
choice /c 123 /n /m "Select (1/2/3): "
if errorlevel 3 (
    D:\Users\vjbli\anaconda3\envs\hunyuan3d\python.exe app.py
) else if errorlevel 2 (
    D:\Users\vjbli\anaconda3\python.exe app.py
) else (
    .venv\Scripts\python app.py
)
pause
