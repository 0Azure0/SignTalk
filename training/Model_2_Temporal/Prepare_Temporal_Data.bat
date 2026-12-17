@echo off
setlocal

set "ROOT=%~dp0..\..\"
set "PYTHON=%ROOT%.venv\Scripts\python.exe"
set "PREPARER=%ROOT%training\Model_2_Temporal\prepare_temporal_data.py"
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

if not exist "%PREPARER%" (
    echo [LOI] Khong tim thay training\Model_2_Temporal\prepare_temporal_data.py.
    goto failed
)

echo Dang kiem tra cache. Video moi hoac da thay doi se duoc xu ly lai.
echo Video khong thay doi se duoc bo qua.
echo.
"%PYTHON%" "%PREPARER%" --video-dir "%VIDEOS%" --cache-dir "%CACHE%"
if errorlevel 1 goto failed

echo.
echo Da chuan bi du lieu model 2.
echo Chay Train_Temporal_Model.bat de huan luyen model.
pause
exit /b 0

:failed
echo.
echo Chuan bi du lieu that bai. Kiem tra log phia tren.
pause
exit /b 1
