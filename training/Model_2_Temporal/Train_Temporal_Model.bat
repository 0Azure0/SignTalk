@echo off
setlocal

set "ROOT=%~dp0..\..\"
set "PYTHON=%ROOT%.venv\Scripts\python.exe"
set "MODEL=%ROOT%models\vsl_temporal_model.pkl"
set "TRAINER=%ROOT%training\Model_2_Temporal\train_temporal_model.py"
set "VIDEOS=%ROOT%Videos_Train"
set "CACHE=%ROOT%processed\temporal_video_cache"

cd /d "%ROOT%" || goto failed

if not exist "%PYTHON%" (
    echo [LOI] Khong tim thay Python trong .venv.
    echo Hay tao moi truong .venv va cai requirements.txt truoc.
    goto failed
)

if not exist "%VIDEOS%\" (
    echo [LOI] Khong tim thay thu muc Videos_Train.
    goto failed
)

if not exist "%TRAINER%" (
    echo [LOI] Khong tim thay training\Model_2_Temporal\train_temporal_model.py.
    goto failed
)

if not exist "%CACHE%\manifest.json" (
    echo [LOI] Chua co cache du lieu model 2.
    echo Hay chay training\Model_2_Temporal\Prepare_Temporal_Data.bat truoc.
    goto failed
)

if exist "%MODEL%" goto confirm_overwrite
goto train

:confirm_overwrite
echo Model hien tai se duoc sao luu truoc khi train lai.
set "CONFIRM=N"
set /p "CONFIRM=Ban muon tiep tuc? (Y/N, mac dinh N): "
if /i not "%CONFIRM%"=="Y" goto cancelled

for /f "delims=" %%T in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "STAMP=%%T"
if not defined STAMP (
    echo [LOI] Khong tao duoc timestamp de sao luu model.
    goto failed
)

if not exist "%ROOT%models\backups\" mkdir "%ROOT%models\backups"
copy /y "%MODEL%" "%ROOT%models\backups\vsl_temporal_model_%STAMP%.pkl" >nul
if errorlevel 1 (
    echo [LOI] Khong sao luu duoc model hien tai; dung train de tranh mat model.
    goto failed
)
echo Da sao luu model cu vao models\backups\vsl_temporal_model_%STAMP%.pkl

:train
echo.
echo Model 2 se train tu cache processed\temporal_video_cache\.
echo Trainer se kiem tra cache co khop voi Videos_Train\ hay khong.
echo Lenh nay khong doc lai video.
echo.
"%PYTHON%" "%TRAINER%" --overwrite
if errorlevel 1 goto failed

echo.
echo Train model 2 thanh cong.
echo Model: models\vsl_temporal_model.pkl
echo Bao cao: models\vsl_temporal_model_report.txt
pause
exit /b 0

:cancelled
echo Da huy; model hien tai duoc giu nguyen.
pause
exit /b 0

:failed
echo.
echo Train that bai. Kiem tra log phia tren.
pause
exit /b 1
