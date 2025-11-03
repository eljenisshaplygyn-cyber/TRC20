#!/bin/bash

# Скрипт быстрого запуска TRC-20 Wallet Manager

echo "🚀 Запуск TRC-20 Wallet Manager..."

# Проверка виртуального окружения
if [ ! -d "venv" ]; then
    echo "⚠️  Виртуальное окружение не найдено. Создаем..."
    python3 -m venv venv
fi

# Активация виртуального окружения
echo "📦 Активация виртуального окружения..."
source venv/bin/activate

# Установка зависимостей
echo "📥 Установка зависимостей..."
pip install -r requirements.txt

# Проверка .env файла
if [ ! -f ".env" ]; then
    echo "⚙️  Файл .env не найден. Копируем из примера..."
    cp .env.example .env
    echo "⚠️  ВАЖНО: Отредактируйте файл .env и установите свои ключи!"
fi

# Запуск приложения
echo "✅ Запуск приложения..."
python app.py
