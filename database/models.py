import sqlite3
from datetime import datetime
from typing import List, Optional, Dict
import json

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
                encrypted_private_key TEXT NOT NULL,
                encrypted_mnemonic TEXT NOT NULL,
                alias TEXT,
                client_name TEXT,
                balance_trx REAL DEFAULT 0,
                balance_usdt REAL DEFAULT 0,
                aml_risk_score INTEGER DEFAULT 0,
                aml_last_check TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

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

        conn.commit()
        conn.close()

    def add_wallet(self, address: str, encrypted_private_key: str,
                   encrypted_mnemonic: str, alias: str = None,
                   client_name: str = None) -> int:
        """Добавить новый кошелек"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO wallets
            (address, encrypted_private_key, encrypted_mnemonic, alias, client_name)
            VALUES (?, ?, ?, ?, ?)
        ''', (address, encrypted_private_key, encrypted_mnemonic, alias, client_name))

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
                   aml_last_check, created_at
            FROM wallets
            ORDER BY created_at DESC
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
        """Удалить кошелек и все связанные данные"""
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            # Удаляем транзакции кошелька
            cursor.execute('DELETE FROM transactions WHERE wallet_address = ?', (address,))

            # Удаляем сам кошелек
            cursor.execute('DELETE FROM wallets WHERE address = ?', (address,))

            conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    def add_transaction(self, wallet_address: str, tx_hash: str, tx_type: str,
                       amount: float, token: str, from_address: str, 
                       to_address: str, timestamp: float) -> int:
        """Добавить транзакцию"""
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute('''
                INSERT OR IGNORE INTO transactions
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

    def get_all_transactions(self, limit: int = 100) -> List[Dict]:
        """Получить все транзакции всех кошельков, отсортированные по дате"""
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT t.*, w.alias, w.client_name
            FROM transactions t
            LEFT JOIN wallets w ON t.wallet_address = w.address
            ORDER BY t.timestamp DESC
            LIMIT ?
        ''', (limit,))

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
