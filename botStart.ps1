# Запуск бота «книжного Тайного Санты».
# Секреты (BOT_TOKEN, ADMIN_ID) бот читает из файла .env при старте.

# Переходим в папку, где лежит этот скрипт, чтобы корректно найти bot.py и .env
Set-Location -LiteralPath $PSScriptRoot

# Проверяем, что Python доступен
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "ОШИБКА: python не найден в PATH." -ForegroundColor Red
    Write-Host "Установите Python и добавьте его в PATH (у вас это D:\PY\python.exe)." -ForegroundColor Red
    Read-Host "Нажмите Enter, чтобы закрыть окно"
    exit 1
}

Write-Host "Запускаю бота..." -ForegroundColor Cyan

python bot.py

$code = $LASTEXITCODE
Write-Host ""
if ($code -ne 0) {
    Write-Host "Бот завершился с ошибкой (код $code)." -ForegroundColor Red
} else {
    Write-Host "Бот остановлен." -ForegroundColor Yellow
}

# Держим окно открытым, чтобы можно было прочитать сообщения
Read-Host "Нажмите Enter, чтобы закрыть окно"
