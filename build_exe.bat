@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
where py >nul 2>nul || (echo Установи Python 3.11 x64 и включи Add Python to PATH.& pause & exit /b 1)
py -3.11 -m pip install --upgrade pip || goto fail
py -3.11 -m pip install -r requirements.txt || goto fail
py -3.11 -m PyInstaller --noconfirm --clean --windowed --onefile --name ADMENOS_AI_MAX_2_0 --collect-all speech_recognition --collect-all pyaudio --collect-all pyttsx3 assistant.py || goto fail
echo Готово: dist\ADMENOS_AI_MAX_2_0.exe
pause
exit /b 0
:fail
echo Сборка завершилась с ошибкой. Скопируй сообщение выше.
pause
exit /b 1
