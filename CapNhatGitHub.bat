@echo off
setlocal
cd /d "%~dp0"

where git >nul 2>nul
if errorlevel 1 (
    echo [LOI] Khong tim thay Git. Hay cai Git va thu lai.
    pause
    exit /b 1
)

git rev-parse --show-toplevel >nul 2>nul
if errorlevel 1 (
    echo [LOI] Thu muc nay khong phai la Git repository.
    pause
    exit /b 1
)

rem Unstage excluded files too, so previously staged images/videos are not committed.
set "EXCLUDED_PATHS=":(icase,glob)**/*.mp4" ":(icase,glob)**/*.mov" ":(icase,glob)**/*.avi" ":(icase,glob)**/*.mkv" ":(icase,glob)**/*.webm" ":(icase,glob)**/*.wmv" ":(icase,glob)**/*.m4v" ":(icase,glob)**/*.mpg" ":(icase,glob)**/*.mpeg" ":(icase,glob)**/*.3gp" ":(icase,glob)**/*.flv" ":(icase,glob)**/*.ts" ":(icase,glob)**/*.mts" ":(icase,glob)**/*.m2ts" ":(icase,glob)**/*.vob" ":(icase,glob)**/*.ogv" ":(icase,glob)**/*.asf" ":(icase,glob)**/*.rm" ":(icase,glob)**/*.rmvb""
set "EXCLUDED_PATHS=%EXCLUDED_PATHS% ":(icase,glob)**/*.jpg" ":(icase,glob)**/*.jpeg" ":(icase,glob)**/*.jfif" ":(icase,glob)**/*.png" ":(icase,glob)**/*.gif" ":(icase,glob)**/*.bmp" ":(icase,glob)**/*.webp" ":(icase,glob)**/*.svg" ":(icase,glob)**/*.tif" ":(icase,glob)**/*.tiff" ":(icase,glob)**/*.ico" ":(icase,glob)**/*.heic" ":(icase,glob)**/*.heif" ":(icase,glob)**/*.avif" ":(icase,glob)**/*.raw" ":(icase,glob)**/*.cr2" ":(icase,glob)**/*.nef" ":(icase,glob)**/*.arw" ":(icase,glob)**/*.dng" ":(icase,glob)**/*.psd""
set "EXCLUDED_PATHS=%EXCLUDED_PATHS% ":(icase,glob)**/*thamkhao*" ":(icase,glob)**/*tham-khao*" ":(icase,glob)**/*tham_khao*""

git add -A -- .
if errorlevel 1 (
    echo [LOI] Khong the them cac thay doi vao Git.
    pause
    exit /b 1
)

git reset -q HEAD -- ":(icase,glob)DatasetSignTalk/**" >nul 2>&1
git reset -q HEAD -- %EXCLUDED_PATHS% >nul 2>&1

git diff --cached --quiet
if not errorlevel 1 (
    echo Khong co thay doi nao de commit.
    pause
    exit /b 0
)
if errorlevel 2 (
    echo [LOI] Khong the kiem tra cac thay doi da stage.
    pause
    exit /b 1
)

git commit -m "Update project files"
if errorlevel 1 (
    echo [LOI] Commit that bai. Cac thay doi van duoc giu tren may.
    pause
    exit /b 1
)

git push
if errorlevel 1 (
    echo [LOI] Push that bai. Commit van con tren may, hay kiem tra ket noi va quyen GitHub.
    pause
    exit /b 1
)

echo Cap nhat GitHub thanh cong.
pause
