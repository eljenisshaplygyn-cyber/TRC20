from tronpy import Tron
from tronpy.providers import HTTPProvider
from typing import Dict, Optional, List
import logging
import time
import httpx

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class TronAPI:
    """Класс для взаимодействия с TRON blockchain с поддержкой нескольких провайдеров"""

    # Список альтернативных API провайдеров
    PROVIDERS = [
        'https://api.trongrid.io',
        'https://api.tronstack.io',
        'https://api.shasta.trongrid.io',  # Testnet, но может работать для mainnet запросов
    ]

    def __init__(self, api_url: str = 'https://api.trongrid.io',
                 usdt_contract: str = 'TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t',
                 api_key: str = ''):
        """
        Инициализация TRON API клиента

        Args:
            api_url: URL TRON API (по умолчанию публичный TronGrid)
            usdt_contract: адрес контракта USDT TRC-20
            api_key: API ключ TronGrid для увеличения лимитов
        """
        self.primary_url = api_url
        self.usdt_contract = usdt_contract
        self.api_key = api_key
        self.current_provider_index = 0

        # Инициализируем основной клиент
        self._init_client(api_url, api_key)

    def _init_client(self, api_url: str, api_key: str = ''):
        """Инициализация клиента с указанным провайдером"""
        try:
            provider = HTTPProvider(api_url, api_key=api_key if api_key else None)
            self.client = Tron(provider)
            logger.info(f"Подключен к TRON API: {api_url}")
        except Exception as e:
            logger.error(f"Ошибка подключения к {api_url}: {e}")
            raise

    def _try_next_provider(self):
        """Переключение на следующий провайдер при ошибке"""
        self.current_provider_index = (self.current_provider_index + 1) % len(self.PROVIDERS)
        next_url = self.PROVIDERS[self.current_provider_index]
        logger.warning(f"Переключаемся на альтернативный провайдер: {next_url}")
        self._init_client(next_url, '')

    def get_trx_balance(self, address: str, retry_count: int = 3) -> float:
        """
        Получить баланс TRX с автоматическим retry и переключением провайдеров

        Args:
            address: TRON адрес кошелька
            retry_count: количество попыток

        Returns:
            Баланс в TRX
        """
        for attempt in range(retry_count):
            try:
                account = self.client.get_account(address)
                balance_sun = account.get('balance', 0)
                # Конвертируем из sun в TRX (1 TRX = 1,000,000 sun)
                balance_trx = balance_sun / 1_000_000
                return balance_trx
            except Exception as e:
                error_msg = str(e)

                # Если это ошибка 429 или таймаут - пробуем другой провайдер
                if '429' in error_msg or 'timeout' in error_msg.lower() or '401' in error_msg:
                    if attempt < retry_count - 1:
                        logger.warning(f"Попытка {attempt + 1}/{retry_count} не удалась для {address}: {e}")
                        self._try_next_provider()
                        time.sleep(0.5)  # Небольшая задержка перед следующей попыткой
                        continue

                logger.error(f"Ошибка получения баланса TRX для {address}: {e}")
                return 0.0

        return 0.0

    def get_usdt_balance(self, address: str, retry_count: int = 3) -> float:
        """
        Получить баланс USDT (TRC-20) с автоматическим retry и переключением провайдеров

        Args:
            address: TRON адрес кошелька
            retry_count: количество попыток

        Returns:
            Баланс в USDT
        """
        for attempt in range(retry_count):
            try:
                contract = self.client.get_contract(self.usdt_contract)

                # Вызываем функцию balanceOf контракта
                balance = contract.functions.balanceOf(address)

                # USDT имеет 6 десятичных знаков
                balance_usdt = balance / 1_000_000
                return balance_usdt
            except Exception as e:
                error_msg = str(e)

                # Если это ошибка 429 или таймаут - пробуем другой провайдер
                if '429' in error_msg or 'timeout' in error_msg.lower() or '401' in error_msg:
                    if attempt < retry_count - 1:
                        logger.warning(f"Попытка {attempt + 1}/{retry_count} не удалась для USDT {address}: {e}")
                        self._try_next_provider()
                        time.sleep(0.5)  # Небольшая задержка перед следующей попыткой
                        continue

                logger.error(f"Ошибка получения баланса USDT для {address}: {e}")
                return 0.0

        return 0.0

    def get_balances(self, address: str) -> Dict[str, float]:
        """
        Получить оба баланса (TRX и USDT)

        Args:
            address: TRON адрес кошелька

        Returns:
            Dict с ключами 'trx' и 'usdt'
        """
        return {
            'trx': self.get_trx_balance(address),
            'usdt': self.get_usdt_balance(address)
        }

    def get_account_info(self, address: str) -> Optional[Dict]:
        """
        Получить информацию об аккаунте

        Args:
            address: TRON адрес

        Returns:
            Информация об аккаунте или None
        """
        try:
            account = self.client.get_account(address)
            return account
        except Exception as e:
            logger.error(f"Ошибка получения информации об аккаунте {address}: {e}")
            return None

    def get_transactions(self, address: str, limit: int = 50) -> List[Dict]:
        """
        Получить историю транзакций для адреса
        
        Args:
            address: TRON адрес
            limit: Максимальное количество транзакций (0 = все транзакции)
        
        Returns:
            Список транзакций
        """
        transactions = []
        
        try:
            headers = {}
            if self.api_key:
                headers['TRON-PRO-API-KEY'] = self.api_key
            
            with httpx.Client(timeout=30.0) as client:
                # Получаем TRX транзакции с пагинацией
                api_url = f"{self.primary_url}/v1/accounts/{address}/transactions"
                params = {
                    'limit': 200,  # Максимальный лимит на страницу
                    'only_confirmed': True
                }
                
                fingerprint = None
                max_pages = 50  # Ограничение на количество страниц для безопасности
                
                for page in range(max_pages):
                    if fingerprint:
                        params['fingerprint'] = fingerprint
                    
                    try:
                        response = client.get(api_url, params=params, headers=headers)
                        response.raise_for_status()
                        data = response.json()
                        
                        if 'data' not in data or not data['data']:
                            break
                        
                        for tx in data['data']:
                            tx_hash = tx.get('txID', '')
                            if not tx_hash:
                                continue
                                
                            timestamp = tx.get('block_timestamp', 0) / 1000
                            
                            # Получаем данные из raw_data
                            raw_data = tx.get('raw_data', {})
                            contract = raw_data.get('contract', [])
                            
                            tx_type = 'unknown'
                            amount = 0.0
                            token = 'TRX'
                            from_addr = ''
                            to_addr = ''
                            
                            if contract:
                                contract_type = contract[0].get('type', '')
                                parameter = contract[0].get('parameter', {}).get('value', {})
                                
                                if contract_type == 'TransferContract':
                                    tx_type = 'transfer'
                                    amount = parameter.get('amount', 0) / 1_000_000
                                    from_addr = parameter.get('owner_address', '')
                                    to_addr = parameter.get('to_address', '')
                                    
                                    try:
                                        from_addr = self.client.to_base58check_address(from_addr)
                                    except:
                                        from_addr = ''
                                    try:
                                        to_addr = self.client.to_base58check_address(to_addr)
                                    except:
                                        to_addr = ''
                                    
                                    if (from_addr or to_addr) and amount > 0:
                                        transactions.append({
                                            'tx_hash': tx_hash,
                                            'type': tx_type,
                                            'amount': amount,
                                            'token': token,
                                            'from_address': from_addr,
                                            'to_address': to_addr,
                                            'timestamp': timestamp
                                        })
                        
                        # Проверяем наличие следующей страницы
                        meta = data.get('meta', {})
                        fingerprint = meta.get('fingerprint')
                        if not fingerprint:
                            break
                        
                        # Если указан лимит и мы уже получили достаточно транзакций
                        if limit > 0 and len(transactions) >= limit:
                            break
                            
                    except Exception as e:
                        logger.warning(f"Ошибка получения страницы {page + 1} TRX транзакций: {e}")
                        break
                
                # Получаем TRC-20 транзакции с пагинацией
                trc20_url = f"{self.primary_url}/v1/accounts/{address}/transactions/trc20"
                trc20_params = {
                    'limit': 200,
                    'only_confirmed': True
                }
                
                fingerprint = None
                
                for page in range(max_pages):
                    if fingerprint:
                        trc20_params['fingerprint'] = fingerprint
                    
                    try:
                        trc20_response = client.get(trc20_url, params=trc20_params, headers=headers)
                        trc20_response.raise_for_status()
                        trc20_data = trc20_response.json()
                        
                        if 'data' not in trc20_data or not trc20_data['data']:
                            break
                        
                        for tx in trc20_data['data']:
                            tx_hash = tx.get('transaction_id', '')
                            if not tx_hash:
                                continue
                                
                            timestamp = tx.get('block_timestamp', 0) / 1000
                            from_addr = tx.get('from', '')
                            to_addr = tx.get('to', '')
                            value = tx.get('value', '0')
                            contract_addr = tx.get('contract_address', '')
                            
                            # Определяем токен: по умолчанию TRC20, если это USDT контракт - меняем на USDT
                            token = 'TRC20'
                            if contract_addr:
                                try:
                                    # Пытаемся конвертировать адрес контракта в base58, если он в hex формате
                                    if len(contract_addr) == 42 and contract_addr.startswith('41'):
                                        # Это hex формат адреса, конвертируем в base58
                                        contract_addr = self.client.to_base58check_address(contract_addr)
                                except:
                                    # Если конвертация не удалась, используем адрес как есть
                                    pass
                                
                                # Нормализуем адреса для сравнения (приводим к верхнему регистру и убираем пробелы)
                                contract_addr_normalized = contract_addr.strip().upper()
                                usdt_contract_normalized = self.usdt_contract.strip().upper()
                                
                                if contract_addr_normalized == usdt_contract_normalized:
                                    token = 'USDT'
                            
                            try:
                                amount = int(value) / 1_000_000
                            except:
                                amount = 0.0
                            
                            if from_addr and to_addr and amount > 0:
                                transactions.append({
                                    'tx_hash': tx_hash,
                                    'type': 'trc20_transfer',
                                    'amount': amount,
                                    'token': token,
                                    'from_address': from_addr,
                                    'to_address': to_addr,
                                    'timestamp': timestamp
                                })
                        
                        # Проверяем наличие следующей страницы
                        meta = trc20_data.get('meta', {})
                        fingerprint = meta.get('fingerprint')
                        if not fingerprint:
                            break
                        
                        # Если указан лимит и мы уже получили достаточно транзакций
                        if limit > 0 and len(transactions) >= limit:
                            break
                            
                    except Exception as e:
                        logger.warning(f"Ошибка получения страницы {page + 1} TRC-20 транзакций: {e}")
                        break
                    
        except Exception as e:
            logger.error(f"Ошибка получения транзакций для {address}: {e}")
        
        # Сортируем по дате (новые первыми) и удаляем дубликаты по tx_hash
        seen_hashes = set()
        unique_transactions = []
        for tx in sorted(transactions, key=lambda x: x.get('timestamp', 0), reverse=True):
            if tx['tx_hash'] and tx['tx_hash'] not in seen_hashes:
                seen_hashes.add(tx['tx_hash'])
                unique_transactions.append(tx)
        
        # Применяем лимит только в конце
        if limit > 0:
            return unique_transactions[:limit]
        return unique_transactions
