@echo off
chcp 65001 >nul
setlocal
cd /d %~dp0

rem 用法:
rem   build_exe.bat        构建精简版 dist\gongxueyun_lite.exe（纯标准库验证码）
rem   build_exe.bat full   构建完整版 dist\gongxueyun.exe（含 ddddocr，体积大）

where py >nul 2>nul
if %errorlevel%==0 (set PY=py) else (set PY=python)

if /i "%~1"=="full" goto full

echo [1/3] 安装构建依赖（pyinstaller + pycryptodome）...
%PY% -m pip install --upgrade pyinstaller pycryptodome
if errorlevel 1 goto fail

echo [2/3] 打包精简版...
%PY% -m PyInstaller --noconfirm --clean --onefile --console --name gongxueyun_lite ^
  --exclude-module cv2 --exclude-module numpy --exclude-module PIL ^
  --exclude-module ddddocr --exclude-module onnxruntime --exclude-module scipy ^
  --exclude-module tkinter --exclude-module matplotlib --exclude-module PyQt5 ^
  --hidden-import Crypto.Cipher.AES --hidden-import Crypto.Util.Padding app.py
if errorlevel 1 goto fail
set OUT=dist\gongxueyun_lite.exe
goto done

:full
echo [1/3] 安装完整依赖...
%PY% -m pip install --upgrade pyinstaller -r requirements.txt
if errorlevel 1 goto fail

echo [2/3] 打包完整版...
%PY% -m PyInstaller --noconfirm --clean --onefile --console --name gongxueyun ^
  --collect-all ddddocr --collect-all onnxruntime --collect-all cv2 ^
  --hidden-import Crypto.Cipher.AES --hidden-import Crypto.Util.Padding ^
  --exclude-module tkinter --exclude-module matplotlib --exclude-module PyQt5 ^
  --exclude-module scipy app.py
if errorlevel 1 goto fail
set OUT=dist\gongxueyun.exe

:done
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
