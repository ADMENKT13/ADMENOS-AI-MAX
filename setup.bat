@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3 не найден. Установи Python с https://www.python.org/downloads/
  echo Во время установки включи Add Python to PATH.
  pause
  exit /b 1
)
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
if errorlevel 1 (
  echo Не удалось установить зависимости. Проверь Python и повтори запуск.
  pause
  exit /b 1
)
echo Установка завершена. Запусти start.bat
pause
