from cryptography.fernet import Fernet
import hashlib
import base64

class EncryptionManager:
    """Менеджер для шифрования и расшифровки приватных ключей и сид-фраз"""

    def __init__(self, encryption_key: str):
        # Преобразуем строку в 32-байтовый ключ для Fernet
        key = hashlib.sha256(encryption_key.encode()).digest()
        self.cipher = Fernet(base64.urlsafe_b64encode(key))

    def encrypt(self, data: str) -> str:
        """Шифрует данные"""
        if not data:
            return ""
        encrypted = self.cipher.encrypt(data.encode())
        return encrypted.decode()

    def decrypt(self, encrypted_data: str) -> str:
        """Расшифровывает данные"""
        if not encrypted_data:
            return ""
        decrypted = self.cipher.decrypt(encrypted_data.encode())
        return decrypted.decode()
