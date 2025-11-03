import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # Flask
    SECRET_KEY = os.getenv('FLASK_SECRET_KEY', 'dev-secret-key-change-in-production')

    # Database
    SQLALCHEMY_DATABASE_URI = 'sqlite:///wallets.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Encryption
    ENCRYPTION_KEY = os.getenv('ENCRYPTION_KEY', 'default-encryption-key-CHANGE-ME')

    # TRON API
    TRON_API_URL = 'https://api.trongrid.io'
    TRON_API_KEY = os.getenv('TRON_API_KEY', '')  # API ключ TronGrid
    USDT_CONTRACT = 'TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t'  # USDT TRC-20 contract

    # Telegram (для будущего)
    TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '')
    TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '')

    # AML API (для будущего)
    AML_API_KEY = os.getenv('AML_API_KEY', '')
