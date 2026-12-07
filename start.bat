@echo off
setlocal
rem ============================================================
rem  Khoi dong Cafe Manager - bam dup file nay de chay.
rem  Tham so them (vd: --dev) se duoc chuyen cho app\run.py
rem ============================================================
chcp 65001 >nul
cd /d "%~dp0"
title Cafe Manager

set "VPY=%~dp0.venv\Scripts\python.exe"

if exist "%VPY%" goto check_deps

echo [Cai dat] Tao moi truong Python .venv (chi lam lan dau)...
set "PYCMD="
where py >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD where python >nul 2>nul && set "PYCMD=python"
if not defined PYCMD goto no_python
%PYCMD% -m venv "%~dp0.venv"
if errorlevel 1 goto error_venv

:check_deps
"%VPY%" -c "import flask, flask_sqlalchemy, flask_socketio, simple_websocket, gevent, geventwebsocket, reportlab, qrcode, pymysql, dotenv" >nul 2>nul
if not errorlevel 1 goto run
echo [Cai dat] Dang cai thu vien con thieu...
"%VPY%" -m pip install --disable-pip-version-check -r "%~dp0requirements.txt"
if errorlevel 1 goto error_pip

:run
"%VPY%" "%~dp0app\run.py" %*
echo.
echo Server da dung. Bam phim bat ky de dong cua so.
pause >nul
exit /b 0

:no_python
echo.
echo [LOI] Khong tim thay Python. Cai Python 3.10+ tu https://www.python.org/downloads/
echo       (nho tick "Add python.exe to PATH" khi cai), sau do chay lai file nay.
goto fail

:error_venv
echo.
echo [LOI] Khong tao duoc moi truong .venv. Thu xoa thu muc .venv roi chay lai.
goto fail

:error_pip
echo.
echo [LOI] Cai thu vien that bai. Kiem tra ket noi Internet roi chay lai.
goto fail

:fail
echo.
pause
exit /b 1
