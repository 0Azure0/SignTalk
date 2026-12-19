@echo off
setlocal

set "ROOT=%~dp0..\..\"
set "PYTHON=%ROOT%.venv\Scripts\python.exe"
set "PREPARER=%ROOT%training\Model_2_Temporal\prepare_temporal_data.py"
set "VIDEOS=%ROOT%Videos_Train"
set "CACHE=%ROOT%processed\temporal_video_cache"
set "VALIDATION_VIDEOS=%ROOT%Videos_Validation"
set "VALIDATION_CACHE=%CACHE%\validation"
set "TEST_VIDEOS=%ROOT%Videos_Test"
set "TEST_CACHE=%CACHE%\test"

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

if not exist "%PREPARER%" (
    echo [LOI] Khong tim thay training\Model_2_Temporal\prepare_temporal_data.py.
    goto failed
)

echo Dang kiem tra cache. Video moi hoac da thay doi se duoc xu ly lai.
echo Video khong thay doi se duoc bo qua.
echo.
"%PYTHON%" "%PREPARER%" --video-dir "%VIDEOS%" --cache-dir "%CACHE%"
if errorlevel 1 goto failed

if exist "%VALIDATION_VIDEOS%\" (
    echo.
    echo Dang chuan bi cache cho Videos_Validation...
    "%PYTHON%" "%PREPARER%" --video-dir "%VALIDATION_VIDEOS%" --cache-dir "%VALIDATION_CACHE%"
    if errorlevel 1 goto failed
)

if exist "%TEST_VIDEOS%\" (
    echo.
    echo Dang chuan bi cache cho Videos_Test...
    "%PYTHON%" "%PREPARER%" --video-dir "%TEST_VIDEOS%" --cache-dir "%TEST_CACHE%"
    if errorlevel 1 goto failed
)

echo.
echo Da chuan bi cache train, validation va test neu cac thu muc ton tai.
echo Chay Train_Temporal_Model.bat de huan luyen model.
pause
exit /b 0

:failed
echo.
echo Chuan bi du lieu that bai. Kiem tra log phia tren.
pause
exit /b 1
