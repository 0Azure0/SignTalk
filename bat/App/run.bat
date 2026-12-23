@echo off
setlocal
cd /d "%~dp0..\.."

if not exist ".venv\Scripts\python.exe" (
    echo [LOI] Khong tim thay Python trong moi truong ao .venv.
    echo Hay tao moi truong .venv va cai requirements.txt truoc.
    pause
    exit /b 1
)

echo.
echo Kiem tra tai khoan admin. Lan dau chay se tao admin; lan sau nhan Enter de bo qua hoac nhap mat khau moi de doi.
".venv\Scripts\python.exe" scripts\admin_setup.py
if errorlevel 1 (
    echo.
    echo [LOI] Khong the hoan tat cau hinh tai khoan admin.
    pause
    exit /b 1
)

echo Dang khoi dong SignTalk (Waitress WSGI). Model va VietQR duoc quan ly trong trang admin.
if defined SIGNTALK_TEMPORAL_MODEL_PATH (
    echo Su dung Model 2 tu SIGNTALK_TEMPORAL_MODEL_PATH: %SIGNTALK_TEMPORAL_MODEL_PATH%
)
echo Mo http://127.0.0.1:5000 sau khi may chu san sang.
echo.
".venv\Scripts\python.exe" -c "import waitress, flask_limiter" >nul 2>nul
if errorlevel 1 (
    echo [LOI] Thieu thu vien waitress hoac Flask-Limiter trong .venv.
    echo Hay chay: .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)
".venv\Scripts\python.exe" main.py

echo.
echo SignTalk da dung hoac gap loi.
pause
