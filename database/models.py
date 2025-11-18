import sqlite3
from datetime import datetime
from typing import List, Optional, Dict
import json
import logging

logger = logging.getLogger(__name__)

class Database:
    """Класс для работы с базой данных SQLite"""

    def __init__(self, db_path: str = 'wallets.db'):
        self.db_path = db_path
        self.init_db()

    def get_connection(self):
        """Получить соединение с БД"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self):
        """Инициализация базы данных"""
        conn = self.get_connection()
        cursor = conn.cursor()

        # Таблица кошельков
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS wallets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                address TEXT UNIQUE NOT NULL,
                encrypted_private_key TEXT,
                encrypted_mnemonic TEXT,
                alias TEXT,
                client_name TEXT,
                balance_trx REAL DEFAULT 0,
                balance_usdt REAL DEFAULT 0,
                aml_risk_score INTEGER DEFAULT 0,
                aml_last_check TIMESTAMP,
                sort_order INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Миграция для существующих БД: делаем поля nullable
        try:
            # Проверяем, есть ли ограничение NOT NULL на encrypted_private_key
            cursor.execute("PRAGMA table_info(wallets)")
            columns = cursor.fetchall()
            private_key_col = next((col for col in columns if col[1] == 'encrypted_private_key'), None)
            
            # Если таблица существует и поля NOT NULL, нужно мигрировать
            # SQLite не поддерживает ALTER COLUMN, поэтому создаем новую таблицу
            if private_key_col and int(private_key_col[3]) == 1:  # 1 означает NOT NULL
                logger.info("Migrating wallets table to support monitored wallets...")
                # Создаем временную таблицу с новой схемой
                cursor.execute('''
                    CREATE TABLE wallets_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        address TEXT UNIQUE NOT NULL,
                        encrypted_private_key TEXT,
                        encrypted_mnemonic TEXT,
                        alias TEXT,
                        client_name TEXT,
                        balance_trx REAL DEFAULT 0,
                        balance_usdt REAL DEFAULT 0,
                        aml_risk_score INTEGER DEFAULT 0,
                        aml_last_check TIMESTAMP,
                        sort_order INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                # Копируем данные
                cursor.execute('''
                    INSERT INTO wallets_new 
                    SELECT * FROM wallets
                ''')
                # Удаляем старую таблицу
                cursor.execute('DROP TABLE wallets')
                # Переименовываем новую таблицу
                cursor.execute('ALTER TABLE wallets_new RENAME TO wallets')
                conn.commit()
        except (sqlite3.OperationalError, TypeError, ValueError) as e:
            # Если ошибка - возможно таблица уже имеет правильную схему
            conn.rollback()
            pass
        
        # Добавляем колонку sort_order если её нет (для существующих БД)
        try:
            cursor.execute('ALTER TABLE wallets ADD COLUMN sort_order INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass  # Колонка уже существует

        # Таблица для истории транзакций (для будущего)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                wallet_address TEXT NOT NULL,
                tx_hash TEXT UNIQUE,
                type TEXT,
                amount REAL,
                token TEXT,
                from_address TEXT,
                to_address TEXT,
                timestamp TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (wallet_address) REFERENCES wallets (address)
            )
        ''')

        # Таблица адресной книги
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS address_book (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                address TEXT UNIQUE NOT NULL,
                nickname TEXT,
                manager TEXT,
                total_usdt_amount REAL DEFAULT 0,
                total_usdt_in REAL DEFAULT 0,
                total_usdt_out REAL DEFAULT 0,
                transaction_count INTEGER DEFAULT 0,
                first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Миграция: добавляем колонки total_usdt_in и total_usdt_out если их нет
        try:
            cursor.execute('ALTER TABLE address_book ADD COLUMN total_usdt_in REAL DEFAULT 0')
        except sqlite3.OperationalError:
            pass  # Колонка уже существует
        
        try:
            cursor.execute('ALTER TABLE address_book ADD COLUMN total_usdt_out REAL DEFAULT 0')
        except sqlite3.OperationalError:
            pass  # Колонка уже существует

        conn.commit()
        conn.close()

    def add_wallet(self, address: str, encrypted_private_key: str,
                   encrypted_mnemonic: str, alias: str = None,
                   client_name: str = None) -> int:
        """Добавить новый кошелек"""
        conn = self.get_connection()
        cursor = conn.cursor()

        # Получаем максимальный sort_order для установки нового кошелька в конец
        cursor.execute('SELECT COALESCE(MAX(sort_order), -1) FROM wallets')
        result = cursor.fetchone()
        
        # Безопасное извлечение значения с проверкой типа
        if result and result[0] is not None:
            try:
                max_order = int(result[0])
            except (ValueError, TypeError):
                max_order = -1
        else:
            max_order = -1
        
        new_order = max_order + 1

        cursor.execute('''
            INSERT INTO wallets
            (address, encrypted_private_key, encrypted_mnemonic, alias, client_name, sort_order)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (address, encrypted_private_key, encrypted_mnemonic, alias, client_name, new_order))

        wallet_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return wallet_id

    def add_monitored_wallet(self, address: str, alias: str = None,
                            client_name: str = None) -> int:
        """Добавить кошелек для мониторинга (только адрес, без приватного ключа)"""
        conn = self.get_connection()
        cursor = conn.cursor()

        # Получаем максимальный sort_order для установки нового кошелька в конец
        cursor.execute('SELECT COALESCE(MAX(sort_order), -1) FROM wallets')
        result = cursor.fetchone()
        
        # Безопасное извлечение значения с проверкой типа
        if result and result[0] is not None:
            try:
                max_order = int(result[0])
            except (ValueError, TypeError):
                max_order = -1
        else:
            max_order = -1
        
        new_order = max_order + 1

        cursor.execute('''
            INSERT INTO wallets
            (address, encrypted_private_key, encrypted_mnemonic, alias, client_name, sort_order)
            VALUES (?, NULL, NULL, ?, ?, ?)
        ''', (address, alias, client_name, new_order))

        wallet_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return wallet_id

    def get_all_wallets(self) -> List[Dict]:
        """Получить все кошельки"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, address, alias, client_name,
                   balance_trx, balance_usdt, aml_risk_score,
                   aml_last_check, sort_order, created_at
            FROM wallets
            ORDER BY sort_order ASC, created_at DESC
        ''')

        wallets = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return wallets

    def get_wallet_by_address(self, address: str) -> Optional[Dict]:
        """Получить кошелек по адресу"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM wallets WHERE address = ?
        ''', (address,))

        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    def update_balance(self, address: str, balance_trx: float, balance_usdt: float):
        """Обновить балансы кошелька"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE wallets
            SET balance_trx = ?, balance_usdt = ?, updated_at = CURRENT_TIMESTAMP
            WHERE address = ?
        ''', (balance_trx, balance_usdt, address))

        conn.commit()
        conn.close()

    def update_wallet_info(self, address: str, alias: str = None, client_name: str = None):
        """Обновить информацию о кошельке"""
        conn = self.get_connection()
        cursor = conn.cursor()

        updates = []
        params = []

        if alias is not None:
            updates.append("alias = ?")
            params.append(alias)

        if client_name is not None:
            updates.append("client_name = ?")
            params.append(client_name)

        if updates:
            updates.append("updated_at = CURRENT_TIMESTAMP")
            params.append(address)

            query = f"UPDATE wallets SET {', '.join(updates)} WHERE address = ?"
            cursor.execute(query, params)
            conn.commit()

        conn.close()

    def update_aml_score(self, address: str, risk_score: int):
        """Обновить AML риск-скор"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE wallets
            SET aml_risk_score = ?, aml_last_check = CURRENT_TIMESTAMP
            WHERE address = ?
        ''', (risk_score, address))

        conn.commit()
        conn.close()

    def delete_wallet(self, address: str) -> bool:
        """Удалить кошелек и все связанные данные
        
        Удаляет:
        - Кошелек из таблицы wallets (включая encrypted_private_key и encrypted_mnemonic)
        - Все транзакции этого кошелька из таблицы transactions
        
        Обновляет:
        - Пересчитывает суммы в адресной книге для адресов, связанных с удаленными транзакциями
        
        НЕ удаляет:
        - Записи из адресной книги (address_book) - но обнуляет суммы если транзакций больше нет
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            # Получаем список адресов, которые были связаны с транзакциями этого кошелька
            # Это нужно для последующего обновления адресной книги
            cursor.execute('''
                SELECT DISTINCT from_address, to_address 
                FROM transactions 
                WHERE wallet_address = ? AND token = 'USDT' AND amount > 1.0
            ''', (address,))
            
            related_addresses = set()
            for row in cursor.fetchall():
                if row[0]:  # from_address
                    related_addresses.add(row[0])
                if row[1]:  # to_address
                    related_addresses.add(row[1])
            
            # Удаляем все транзакции кошелька (как входящие, так и исходящие)
            # Удаляем транзакции где кошелек является wallet_address
            cursor.execute('DELETE FROM transactions WHERE wallet_address = ?', (address,))
            deleted_transactions = cursor.rowcount
            
            # Удаляем сам кошелек (это автоматически удалит encrypted_private_key и encrypted_mnemonic)
            cursor.execute('DELETE FROM wallets WHERE address = ?', (address,))
            deleted_wallet = cursor.rowcount

            conn.commit()
            
            # Пересчитываем суммы в адресной книге для всех связанных адресов
            # Исключаем сам удаляемый кошелек из списка
            related_addresses.discard(address)
            
            for addr in related_addresses:
                try:
                    # Пересчитываем суммы из оставшихся транзакций
                    # Если транзакций больше нет, суммы обнулятся
                    self.add_or_update_address_book(addr)
                except Exception as e:
                    logger.warning(f"Ошибка обновления адресной книги для {addr} после удаления кошелька: {e}")
            
            logger.info(f"Удален кошелек {address}: удалено {deleted_transactions} транзакций, обновлено {len(related_addresses)} адресов в адресной книге")
            return deleted_wallet > 0
        except Exception as e:
            conn.rollback()
            logger.error(f"Ошибка удаления кошелька {address}: {e}")
            raise e
        finally:
            conn.close()

    def add_transaction(self, wallet_address: str, tx_hash: str, tx_type: str,
                       amount: float, token: str, from_address: str, 
                       to_address: str, timestamp: float) -> int:
        """Добавить транзакцию (обновляет существующую если есть)"""
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            # Используем INSERT OR REPLACE для обновления существующих транзакций
            cursor.execute('''
                INSERT OR REPLACE INTO transactions
                (wallet_address, tx_hash, type, amount, token, from_address, to_address, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (wallet_address, tx_hash, tx_type, amount, token, from_address, to_address, timestamp))

            transaction_id = cursor.lastrowid
            conn.commit()
            return transaction_id
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    def update_transaction_token(self, tx_hash: str, token: str):
        """Обновить токен транзакции"""
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute('''
                UPDATE transactions
                SET token = ?
                WHERE tx_hash = ?
            ''', (token, tx_hash))

            conn.commit()
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    def fix_usdt_transactions(self, usdt_contract: str):
        """Исправить транзакции с токеном TRC20 на USDT для контракта USDT"""
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            # Получаем все транзакции с токеном TRC20 и типом trc20_transfer
            cursor.execute('''
                SELECT tx_hash, from_address, to_address
                FROM transactions
                WHERE token = 'TRC20' AND type = 'trc20_transfer'
            ''')
            
            transactions = cursor.fetchall()
            updated_count = 0
            
            # Нормализуем адрес контракта USDT для сравнения
            usdt_contract_normalized = usdt_contract.strip().upper()
            
            for tx in transactions:
                tx_hash = tx[0]
                from_addr = tx[1] or ''
                to_addr = tx[2] or ''
                
                # Проверяем, является ли это транзакцией USDT
                # Для этого нужно проверить адреса контрактов, но у нас нет этого поля
                # Поэтому обновим все TRC20 транзакции на USDT, так как в основном это USDT
                # В будущем можно добавить поле contract_address в таблицу транзакций
                
                # Пока что обновим все TRC20 транзакции на USDT
                cursor.execute('''
                    UPDATE transactions
                    SET token = 'USDT'
                    WHERE tx_hash = ? AND token = 'TRC20'
                ''', (tx_hash,))
                updated_count += cursor.rowcount
            
            conn.commit()
            logger.info(f"Обновлено {updated_count} транзакций с TRC20 на USDT")
            return updated_count
        except Exception as e:
            conn.rollback()
            logger.error(f"Ошибка при исправлении транзакций USDT: {e}")
            raise e
        finally:
            conn.close()

    def get_all_transactions(self, limit: int = None, filters: Dict = None, 
                            sort_by: str = 'timestamp', sort_order: str = 'DESC') -> List[Dict]:
        """
        Получить все транзакции всех кошельков с фильтрами и сортировкой
        
        Args:
            limit: Максимальное количество транзакций
            filters: Словарь с фильтрами (type, token, wallet_address, from_address, to_address, min_amount, max_amount)
            sort_by: Поле для сортировки (timestamp, amount, type, token, wallet_address)
            sort_order: Порядок сортировки (ASC или DESC)
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        # Базовый запрос
        query = '''
            SELECT t.*, w.alias, w.client_name
            FROM transactions t
            LEFT JOIN wallets w ON t.wallet_address = w.address
        '''
        
        # Добавляем условия фильтрации
        conditions = []
        params = []
        
        if filters:
            if filters.get('type'):
                conditions.append('t.type = ?')
                params.append(filters['type'])
            
            if filters.get('token'):
                conditions.append('t.token = ?')
                params.append(filters['token'])
            
            if filters.get('wallet_address'):
                conditions.append('t.wallet_address = ?')
                params.append(filters['wallet_address'])
            
            if filters.get('from_address'):
                conditions.append('t.from_address LIKE ?')
                params.append(f"%{filters['from_address']}%")
            
            if filters.get('to_address'):
                conditions.append('t.to_address LIKE ?')
                params.append(f"%{filters['to_address']}%")
            
            if filters.get('address'):
                conditions.append('(t.from_address LIKE ? OR t.to_address LIKE ?)')
                params.append(f"%{filters['address']}%")
                params.append(f"%{filters['address']}%")
            
            if filters.get('min_amount') is not None:
                conditions.append('t.amount >= ?')
                params.append(float(filters['min_amount']))
            
            if filters.get('max_amount') is not None:
                conditions.append('t.amount <= ?')
                params.append(float(filters['max_amount']))
        
        # Добавляем WHERE если есть условия
        if conditions:
            query += ' WHERE ' + ' AND '.join(conditions)
        
        # Валидация и добавление сортировки
        valid_sort_fields = ['timestamp', 'amount', 'type', 'token', 'wallet_address', 'from_address', 'to_address']
        if sort_by not in valid_sort_fields:
            sort_by = 'timestamp'
        
        if sort_order.upper() not in ['ASC', 'DESC']:
            sort_order = 'DESC'
        
        query += f' ORDER BY t.{sort_by} {sort_order}'
        
        # Добавляем лимит
        if limit:
            query += ' LIMIT ?'
            params.append(limit)
        
        cursor.execute(query, params)
        transactions = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return transactions

    def get_wallet_transactions(self, wallet_address: str, limit: int = 50) -> List[Dict]:
        """Получить транзакции конкретного кошелька"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM transactions
            WHERE wallet_address = ?
            ORDER BY timestamp DESC
            LIMIT ?
        ''', (wallet_address, limit))

        transactions = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return transactions

    def get_transaction_by_hash(self, tx_hash: str) -> Optional[Dict]:
        """Получить транзакцию по хешу"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM transactions
            WHERE tx_hash = ?
            LIMIT 1
        ''', (tx_hash,))

        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    def update_wallet_order(self, wallet_orders: List[tuple]) -> bool:
        """Обновить порядок кошельков
        
        Args:
            wallet_orders: Список кортежей (address, sort_order)
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            for address, sort_order in wallet_orders:
                cursor.execute('''
                    UPDATE wallets
                    SET sort_order = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE address = ?
                ''', (sort_order, address))

            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    # Методы для работы с адресной книгой
    def add_or_update_address_book(self, address: str, usdt_amount_in: float = 0, 
                                   usdt_amount_out: float = 0, transaction_count: int = None) -> int:
        """Добавить или обновить адрес в адресной книге
        
        Не добавляет собственные кошельки (импортированные и для мониторинга).
        
        Args:
            address: Адрес для добавления/обновления
            usdt_amount_in: Сумма USDT входящих транзакций
            usdt_amount_out: Сумма USDT исходящих транзакций
            transaction_count: Количество транзакций (если None, будет пересчитано автоматически)
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            # Проверяем, является ли адрес одним из наших кошельков
            cursor.execute('SELECT id FROM wallets WHERE address = ?', (address,))
            is_our_wallet = cursor.fetchone() is not None
            
            # Если это наш кошелек, не добавляем его в адресную книгу
            if is_our_wallet:
                # Если запись уже существует, удаляем её
                cursor.execute('DELETE FROM address_book WHERE address = ?', (address,))
                conn.commit()
                conn.close()
                return 0
            
            # Пересчитываем суммы IN и OUT из транзакций (всегда используем актуальные данные из БД)
            # IN = расход (когда адрес отправляет деньги - from_address)
            # OUT = доход (когда адрес получает деньги - to_address)
            cursor.execute('''
                SELECT 
                    COALESCE(SUM(CASE WHEN from_address = ? THEN amount ELSE 0 END), 0) as total_in,
                    COALESCE(SUM(CASE WHEN to_address = ? THEN amount ELSE 0 END), 0) as total_out,
                    COUNT(*) as tx_count
                FROM transactions
                WHERE (from_address = ? OR to_address = ?) AND token = 'USDT' AND amount > 1.0
            ''', (address, address, address, address))
            
            result = cursor.fetchone()
            total_in = result[0] if result and result[0] else 0
            total_out = result[1] if result and result[1] else 0
            calculated_tx_count = result[2] if result and result[2] else 0
            
            # Используем переданное количество транзакций или пересчитанное
            if transaction_count is None:
                transaction_count = calculated_tx_count
            
            total_amount = total_in + total_out
            
            # Проверяем, существует ли адрес
            cursor.execute('SELECT id FROM address_book WHERE address = ?', (address,))
            existing = cursor.fetchone()

            if existing:
                # Обновляем существующий адрес
                cursor.execute('''
                    UPDATE address_book
                    SET total_usdt_amount = ?, total_usdt_in = ?, total_usdt_out = ?, 
                        transaction_count = ?, last_seen = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                    WHERE address = ?
                ''', (total_amount, total_in, total_out, transaction_count, address))
                address_id = existing[0]
            else:
                # Добавляем новый адрес
                cursor.execute('''
                    INSERT INTO address_book (address, total_usdt_amount, total_usdt_in, total_usdt_out, transaction_count)
                    VALUES (?, ?, ?, ?, ?)
                ''', (address, total_amount, total_in, total_out, transaction_count))
                address_id = cursor.lastrowid

            conn.commit()
            return address_id
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    def update_address_book_info(self, address: str, nickname: str = None, manager: str = None):
        """Обновить информацию об адресе в адресной книге (никнейм, менеджер)"""
        conn = self.get_connection()
        cursor = conn.cursor()

        updates = []
        params = []

        if nickname is not None:
            updates.append("nickname = ?")
            params.append(nickname)

        if manager is not None:
            updates.append("manager = ?")
            params.append(manager)

        if updates:
            updates.append("updated_at = CURRENT_TIMESTAMP")
            params.append(address)

            query = f"UPDATE address_book SET {', '.join(updates)} WHERE address = ?"
            cursor.execute(query, params)
            conn.commit()

        conn.close()

    def get_address_book_entry(self, address: str) -> Optional[Dict]:
        """Получить запись из адресной книги по адресу"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM address_book WHERE address = ?
        ''', (address,))

        row = cursor.fetchone()
        conn.close()

        return dict(row) if row else None

    def get_all_address_book(self, min_usdt: float = 1.0, sort_by: str = 'total_usdt_amount', 
                             sort_order: str = 'DESC') -> List[Dict]:
        """Получить все адреса из адресной книги с минимальной суммой USDT
        
        Исключает собственные кошельки (импортированные и для мониторинга).
        
        Args:
            min_usdt: Минимальная сумма USDT для фильтрации
            sort_by: Поле для сортировки (address, nickname, manager, total_usdt_amount, 
                    total_usdt_in, total_usdt_out, transaction_count, first_seen, last_seen)
            sort_order: Порядок сортировки (ASC или DESC)
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        # Валидация поля сортировки
        valid_sort_fields = ['address', 'nickname', 'manager', 'total_usdt_amount', 
                            'total_usdt_in', 'total_usdt_out', 'transaction_count', 
                            'first_seen', 'last_seen']
        if sort_by not in valid_sort_fields:
            sort_by = 'total_usdt_amount'
        
        if sort_order.upper() not in ['ASC', 'DESC']:
            sort_order = 'DESC'

        query = '''
            SELECT ab.* FROM address_book ab
            LEFT JOIN wallets w ON ab.address = w.address
            WHERE ab.total_usdt_amount >= ? AND w.address IS NULL
            ORDER BY {} {}
        '''.format(sort_by, sort_order)

        cursor.execute(query, (min_usdt,))

        addresses = [dict(row) for row in cursor.fetchall()]
        conn.close()

        return addresses

    def get_address_book_grouped_by_nickname(self, min_usdt: float = 1.0, sort_by: str = 'total_usdt_amount', 
                                             sort_order: str = 'DESC') -> Dict[str, List[Dict]]:
        """Получить адреса из адресной книги, сгруппированные по nickname
        
        Returns:
            Словарь где ключ - nickname (или 'No Nickname'), значение - список адресов
            Кошельки без никнейма всегда в конце
        """
        addresses = self.get_all_address_book(min_usdt=min_usdt, sort_by=sort_by, sort_order=sort_order)
        
        grouped = {}
        for addr in addresses:
            nickname = addr.get('nickname') or 'No Nickname'
            if nickname not in grouped:
                grouped[nickname] = []
            grouped[nickname].append(addr)
        
        # Сортируем группы: сначала все с никнеймами, потом "No Nickname" в конце
        sorted_groups = {}
        no_nickname_key = 'No Nickname'
        
        # Сначала добавляем все группы с никнеймами
        for nickname in sorted(grouped.keys()):
            if nickname != no_nickname_key:
                sorted_groups[nickname] = grouped[nickname]
        
        # Затем добавляем "No Nickname" в конец
        if no_nickname_key in grouped:
            sorted_groups[no_nickname_key] = grouped[no_nickname_key]
        
        return sorted_groups

    def delete_address_book_entry(self, address: str) -> bool:
        """Удалить запись из адресной книги"""
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute('DELETE FROM address_book WHERE address = ?', (address,))
            conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    def get_address_book_for_transactions(self) -> Dict[str, Dict]:
        """Получить все записи адресной книги в виде словаря для быстрого доступа
        
        Исключает собственные кошельки (импортированные и для мониторинга).
        """
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT ab.address, ab.nickname, ab.manager 
            FROM address_book ab
            LEFT JOIN wallets w ON ab.address = w.address
            WHERE w.address IS NULL
        ''')

        result = {}
        for row in cursor.fetchall():
            result[row[0]] = {
                'nickname': row[1],
                'manager': row[2]
            }

        conn.close()
        return result
