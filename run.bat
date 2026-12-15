@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [LOI] Khong tim thay Python trong moi truong ao .venv.
    echo Hay tao moi truong .venv va cai requirements.txt truoc.
    pause
    exit /b 1
)

rem Doc lai cac gia tri da luu truoc neu terminal khong ke thua bien moi truong.
echo Dang kiem tra tai khoan VietQR da luu...
if "%SIGNTALK_VIETQR_BANK_ID%"=="" for /f "tokens=2,*" %%A in ('reg query "HKCU\Environment" /v SIGNTALK_VIETQR_BANK_ID 2^>nul') do if "%%A"=="REG_SZ" set "SIGNTALK_VIETQR_BANK_ID=%%B"
if "%SIGNTALK_VIETQR_ACCOUNT_NO%"=="" for /f "tokens=2,*" %%A in ('reg query "HKCU\Environment" /v SIGNTALK_VIETQR_ACCOUNT_NO 2^>nul') do if "%%A"=="REG_SZ" set "SIGNTALK_VIETQR_ACCOUNT_NO=%%B"
if "%SIGNTALK_VIETQR_ACCOUNT_NAME%"=="" for /f "tokens=2,*" %%A in ('reg query "HKCU\Environment" /v SIGNTALK_VIETQR_ACCOUNT_NAME 2^>nul') do if "%%A"=="REG_SZ" set "SIGNTALK_VIETQR_ACCOUNT_NAME=%%B"

if "%SIGNTALK_VIETQR_BANK_ID%"=="" goto nhap_bien_vietqr
if "%SIGNTALK_VIETQR_ACCOUNT_NO%"=="" goto nhap_bien_vietqr
if "%SIGNTALK_VIETQR_ACCOUNT_NAME%"=="" goto nhap_bien_vietqr

set "DOI_TAI_KHOAN=N"
set /p "DOI_TAI_KHOAN=Da luu tai khoan VietQR. Ban co muon doi tai khoan? (Y/N, mac dinh N): "
if /i "%DOI_TAI_KHOAN%"=="Y" goto nhap_bien_vietqr
goto kiem_tra_bien_vietqr

:nhap_bien_vietqr
set "SIGNTALK_VIETQR_BANK_ID="
set "SIGNTALK_VIETQR_ACCOUNT_NO="
set "SIGNTALK_VIETQR_ACCOUNT_NAME="

:nhap_ma_ngan_hang
set /p "SIGNTALK_VIETQR_BANK_ID=Nhap ma ngan hang VietQR (vi du VCB): "
if "%SIGNTALK_VIETQR_BANK_ID%"=="" echo Ma ngan hang khong duoc de trong.&goto nhap_ma_ngan_hang

:nhap_so_tai_khoan
set /p "SIGNTALK_VIETQR_ACCOUNT_NO=Nhap so tai khoan nhan tien: "
if "%SIGNTALK_VIETQR_ACCOUNT_NO%"=="" echo So tai khoan khong duoc de trong.&goto nhap_so_tai_khoan

:nhap_ten_chu_tai_khoan
set /p "SIGNTALK_VIETQR_ACCOUNT_NAME=Nhap ten chu tai khoan: "
if "%SIGNTALK_VIETQR_ACCOUNT_NAME%"=="" echo Ten chu tai khoan khong duoc de trong.&goto nhap_ten_chu_tai_khoan

echo Dang luu cau hinh tai khoan...
if not "%SIGNTALK_VIETQR_BANK_ID%"=="" setx SIGNTALK_VIETQR_BANK_ID "%SIGNTALK_VIETQR_BANK_ID%" >nul
if not "%SIGNTALK_VIETQR_ACCOUNT_NO%"=="" setx SIGNTALK_VIETQR_ACCOUNT_NO "%SIGNTALK_VIETQR_ACCOUNT_NO%" >nul
if not "%SIGNTALK_VIETQR_ACCOUNT_NAME%"=="" setx SIGNTALK_VIETQR_ACCOUNT_NAME "%SIGNTALK_VIETQR_ACCOUNT_NAME%" >nul
echo Da luu tai khoan cho lan chay sau.

:kiem_tra_bien_vietqr

echo.
echo [VIETQR] Da cau hinh day du ba bien.
echo [1/2] Dang tai Flask, MediaPipe va TensorFlow...
echo [2/2] Lan dau co the mat khoang 20-60 giay. Hay doi o terminal nay.
echo Khi thay dong "Running on" hoac "Running on http://127.0.0.1:5000", mo:
echo http://127.0.0.1:5000
echo.
".venv\Scripts\python.exe" main.py

echo.
echo SignTalk da dung hoac gap loi.
pause