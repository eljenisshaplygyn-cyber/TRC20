from mnemonic import Mnemonic
from tronpy import Tron
from tronpy.keys import PrivateKey
from typing import Dict


class WalletManager:
    """Менеджер для создания и управления TRC-20 кошельками"""

    def __init__(self):
        self.mnemo = Mnemonic("english")

    def generate_wallet(self) -> Dict[str, str]:
        """
        Генерирует новый кошелек с сид-фразой

        Returns:
            Dict с ключами: address, private_key, mnemonic
        """
        # Генерируем мнемоническую фразу (12 слов)
        mnemonic = self.mnemo.generate(strength=128)

        # Получаем seed из мнемоники
        seed = self.mnemo.to_seed(mnemonic)

        # Создаем приватный ключ из первых 32 байт seed
        private_key_bytes = seed[:32]

        # Создаем объект приватного ключа
        private_key = PrivateKey(private_key_bytes)

        # Получаем публичный адрес
        address = private_key.public_key.to_base58check_address()

        return {
            'address': address,
            'private_key': private_key.hex(),
            'mnemonic': mnemonic
        }

    def validate_address(self, address: str) -> bool:
        """Проверяет валидность TRON адреса"""
        try:
            # TRON адреса начинаются с 'T' и имеют длину 34 символа
            if not address or len(address) != 34 or not address.startswith('T'):
                return False
            return True
        except:
            return False

    def recover_wallet_from_mnemonic(self, mnemonic: str) -> Dict[str, str]:
        """
        Восстанавливает кошелек из мнемонической фразы

        Args:
            mnemonic: сид-фраза (12 слов)

        Returns:
            Dict с ключами: address, private_key, mnemonic
        """
        # Проверяем валидность мнемоники
        if not self.mnemo.check(mnemonic):
            raise ValueError("Недействительная мнемоническая фраза")

        # Получаем seed
        seed = self.mnemo.to_seed(mnemonic)

        # Создаем приватный ключ
        private_key_bytes = seed[:32]
        private_key = PrivateKey(private_key_bytes)

        # Получаем адрес
        address = private_key.public_key.to_base58check_address()

        return {
            'address': address,
            'private_key': private_key.hex(),
            'mnemonic': mnemonic
        }

    def recover_wallet_from_private_key(self, private_key_hex: str) -> Dict[str, str]:
        """
        Восстанавливает кошелек из приватного ключа

        Args:
            private_key_hex: приватный ключ в hex формате

        Returns:
            Dict с ключами: address, private_key, mnemonic (mnemonic будет None)
        """
        try:
            # Убираем пробелы и префикс 0x если есть
            private_key_hex = private_key_hex.strip()
            if private_key_hex.startswith('0x'):
                private_key_hex = private_key_hex[2:]

            # Проверяем длину (должно быть 64 hex символа = 32 байта)
            if len(private_key_hex) != 64:
                raise ValueError("Приватный ключ должен содержать 64 hex символа (32 байта)")

            # Создаем объект приватного ключа
            private_key = PrivateKey(bytes.fromhex(private_key_hex))

            # Получаем публичный адрес
            address = private_key.public_key.to_base58check_address()

            return {
                'address': address,
                'private_key': private_key.hex(),
                'mnemonic': None  # При импорте по ключу мнемоники нет
            }
        except ValueError as e:
            raise ValueError(f"Недействительный приватный ключ: {str(e)}")
        except Exception as e:
            raise ValueError(f"Ошибка при восстановлении кошелька: {str(e)}")
