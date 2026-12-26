@echo off
chcp 65001 >nul
setlocal
cd /d %~dp0

rem 用法:
rem   build_exe.bat   构建精简版 dist\gongxueyun_lite.exe
rem                   内置 ddddocr 检测+OCR 识别，不打包 OpenCV / beta 模型

where py >nul 2>nul
if %errorlevel%==0 (set PY=py) else (set PY=python)

echo [1/3] 安装构建依赖...
%PY% -m pip install --upgrade pyinstaller pycryptodome numpy pillow onnxruntime
if errorlevel 1 goto fail
%PY% -m pip install --upgrade --no-deps "ddddocr>=1.6,<1.7"
if errorlevel 1 goto fail

echo [2/3] 打包精简版（ddddocr 识别）...
%PY% scripts\build_exe.py
if errorlevel 1 goto fail
set OUT=dist\gongxueyun_lite.exe

echo [3/3] 校验值:
certutil -hashfile %OUT% SHA256
echo.
echo 构建完成: %OUT%
echo 把 exe 和 config.json 放同一目录即可运行；发布时请同步更新 release\SHA256SUMS.txt。
pause
exit /b 0

:fail
echo.
echo 构建失败，请看上面的报错。
pause
exit /b 1
