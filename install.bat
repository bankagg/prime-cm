@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python Launcher не найден. Установи Python 3.12 с python.org.
  pause
  exit /b 1
)
py -3.12 -m venv .venv
if errorlevel 1 goto error
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist .env copy .env.example .env
if errorlevel 1 goto error
echo.
echo Установка завершена. Заполни VK_TOKEN в файле .env, затем запусти start.bat.
pause
exit /b 0
:error
echo Ошибка установки. Проверь Python и подключение к интернету.
pause
exit /b 1
