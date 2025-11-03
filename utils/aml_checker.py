import random
from typing import Dict
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class AMLChecker:
    """Заглушка для AML проверки (будет заменена на реальный API)"""

    def __init__(self, api_key: str = None):
        """
        Инициализация AML checker

        Args:
            api_key: API ключ для AML сервиса (пока не используется)
        """
        self.api_key = api_key

    def check_address(self, address: str) -> Dict:
        """
        Проверить адрес на AML риски

        Args:
            address: TRON адрес для проверки

        Returns:
            Dict с результатами проверки:
            - risk_score: от 0 до 100 (0 = низкий риск, 100 = высокий риск)
            - risk_level: "low", "medium", "high"
            - details: описание рисков
            - sources: источники средств (заглушка)
        """
        # ЗАГЛУШКА: генерируем случайный риск-скор
        # В реальной реализации здесь будет запрос к API
        risk_score = random.randint(0, 100)

        # Определяем уровень риска
        if risk_score < 30:
            risk_level = "low"
            details = "Низкий риск. Адрес не связан с подозрительной активностью."
        elif risk_score < 70:
            risk_level = "medium"
            details = "Средний риск. Обнаружены некоторые связи с миксерами или биржами."
        else:
            risk_level = "high"
            details = "Высокий риск! Адрес связан с подозрительной активностью."

        logger.info(f"AML проверка для {address}: риск-скор = {risk_score}")

        return {
            'address': address,
            'risk_score': risk_score,
            'risk_level': risk_level,
            'details': details,
            'sources': self._get_mock_sources(risk_score),
            'checked_at': None  # Будет заполнено текущим временем
        }

    def _get_mock_sources(self, risk_score: int) -> list:
        """Генерирует mock данные об источниках средств"""
        if risk_score < 30:
            return [
                {"type": "exchange", "name": "Binance", "percentage": 60},
                {"type": "personal", "name": "Личный кошелек", "percentage": 40}
            ]
        elif risk_score < 70:
            return [
                {"type": "exchange", "name": "Unknown Exchange", "percentage": 50},
                {"type": "mixer", "name": "Mixer Service", "percentage": 30},
                {"type": "personal", "name": "Личный кошелек", "percentage": 20}
            ]
        else:
            return [
                {"type": "darknet", "name": "Darknet Market", "percentage": 40},
                {"type": "mixer", "name": "Mixer Service", "percentage": 35},
                {"type": "ransomware", "name": "Подозрительная активность", "percentage": 25}
            ]

    def bulk_check(self, addresses: list) -> Dict[str, Dict]:
        """
        Проверить несколько адресов сразу

        Args:
            addresses: список TRON адресов

        Returns:
            Dict с результатами для каждого адреса
        """
        results = {}
        for address in addresses:
            results[address] = self.check_address(address)

        return results
