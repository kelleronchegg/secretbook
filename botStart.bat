@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Запускаю бота...
echo.
python bot.py
echo.
echo Код завершения: %errorlevel%
echo.
pause
