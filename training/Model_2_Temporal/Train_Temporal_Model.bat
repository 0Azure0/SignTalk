@echo off
setlocal

set "ROOT=%~dp0..\..\"
set "PYTHON=%ROOT%.venv\Scripts\python.exe"
set "TRAINER=%ROOT%training\Model_2_Temporal\train_temporal_model.py"
cd /d "%ROOT%" || goto failed

echo Chon tap du lieu can train:
echo   1. Tap cu - Videos_Train
echo   2. DatasetSignTalk moi - DatasetSignTalk\train
set "DATASET_CHOICE="
set /p "DATASET_CHOICE=Nhap lua chon (1 hoac 2): "

if "%DATASET_CHOICE%"=="1" goto train_old
if "%DATASET_CHOICE%"=="2" goto train_new
echo [LOI] Lua chon khong hop le. Chi nhap 1 hoac 2.
goto failed

:train_old
set "MODEL=%ROOT%models\vsl_temporal_model.pkl"
set "VIDEOS=%ROOT%Videos_Train"
set "CACHE=%ROOT%processed\temporal_video_cache"
set "VALIDATION_VIDEOS=%ROOT%Videos_Validation"
set "VALIDATION_CACHE=%CACHE%\validation"
set "TEST_VIDEOS=%ROOT%Videos_Test"
set "TEST_CACHE=%CACHE%\test"
set "INDEPENDENT_ARG="
goto train_start

:train_new
set "MODEL=%ROOT%models\vsl_temporal_model_datasetsigntalk.pkl"
set "VIDEOS=%ROOT%DatasetSignTalk\train"
set "CACHE=%ROOT%processed\datasetsigntalk_temporal_cache"
set "VALIDATION_VIDEOS="
set "VALIDATION_CACHE="
set "TEST_VIDEOS=%ROOT%DatasetSignTalk\test"
set "TEST_CACHE=%CACHE%\test"
set "INDEPENDENT_ARG=--allow-labels-outside-frame-model --lightweight"
goto train_start

:train_start

if not exist "%PYTHON%" (
    echo [LOI] Khong tim thay Python trong .venv.
    echo Hay tao moi truong .venv va cai requirements.txt truoc.
    goto failed
)

if not exist "%VIDEOS%\" (
    echo [LOI] Khong tim thay thu muc du lieu da chon: "%VIDEOS%"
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

if defined VALIDATION_VIDEOS if exist "%VALIDATION_VIDEOS%\" (
    if not exist "%VALIDATION_CACHE%\manifest.json" (
        echo [LOI] Chua co cache Videos_Validation.
        echo Hay chay training\Model_2_Temporal\Prepare_Temporal_Data.bat truoc.
        goto failed
    )
)

if exist "%TEST_VIDEOS%\" (
    if not exist "%TEST_CACHE%\manifest.json" (
        echo [LOI] Chua co cache Videos_Test.
        echo Hay chay training\Model_2_Temporal\Prepare_Temporal_Data.bat truoc.
        goto failed
    )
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
if "%DATASET_CHOICE%"=="2" goto backup_new
set "BACKUP_MODEL=vsl_temporal_model_%STAMP%.pkl"
copy /y "%MODEL%" "%ROOT%models\backups\vsl_temporal_model_%STAMP%.pkl" >nul
goto backup_done

:backup_new
set "BACKUP_MODEL=vsl_temporal_model_datasetsigntalk_%STAMP%.pkl"
copy /y "%MODEL%" "%ROOT%models\backups\vsl_temporal_model_datasetsigntalk_%STAMP%.pkl" >nul

:backup_done
if errorlevel 1 (
    echo [LOI] Khong sao luu duoc model hien tai; dung train de tranh mat model.
    goto failed
)
echo Da sao luu model cu vao models\backups\%BACKUP_MODEL%

:train
echo.
echo Model 2 se train tu tap da chon.
echo Tap validation neu co se bo sung vao model cuoi; tap test chi dung de danh gia.
echo Lenh nay khong doc lai video.
echo.
if "%DATASET_CHOICE%"=="2" goto train_dataset_new
goto train_old_now

:train_dataset_new
"%PYTHON%" "%TRAINER%" --cache-dir "%CACHE%" --video-dir "%VIDEOS%" --test-cache-dir "%TEST_CACHE%" --test-video-dir "%TEST_VIDEOS%" --output "%MODEL%" %INDEPENDENT_ARG% --overwrite
goto train_command_done

:train_old_now
"%PYTHON%" "%TRAINER%" --cache-dir "%CACHE%" --video-dir "%VIDEOS%" --validation-cache-dir "%VALIDATION_CACHE%" --validation-video-dir "%VALIDATION_VIDEOS%" --test-cache-dir "%TEST_CACHE%" --test-video-dir "%TEST_VIDEOS%" --output "%MODEL%" %INDEPENDENT_ARG% --overwrite

:train_command_done
if errorlevel 1 goto failed

echo.
echo Train model 2 thanh cong.
echo Model: %MODEL%
echo Bao cao: %MODEL:.pkl=_report.txt%
if "%DATASET_CHOICE%"=="2" (
    echo De chay he thong voi model DatasetSignTalk, dat bien moi truong:
    echo set SIGNTALK_TEMPORAL_MODEL_PATH=%MODEL%
)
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
