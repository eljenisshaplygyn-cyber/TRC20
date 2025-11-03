from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from config.config import Config
from database.models import Database
from utils.wallet_manager import WalletManager
from utils.tron_api import TronAPI
from utils.encryption import EncryptionManager
from utils.aml_checker import AMLChecker
import logging
from datetime import datetime

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Инициализация Flask приложения
app = Flask(__name__)
app.config.from_object(Config)

# Инициализация компонентов
db = Database('wallets.db')
wallet_manager = WalletManager()
tron_api = TronAPI(Config.TRON_API_URL, Config.USDT_CONTRACT, Config.TRON_API_KEY)
encryption_manager = EncryptionManager(Config.ENCRYPTION_KEY)
aml_checker = AMLChecker(Config.AML_API_KEY)


@app.route('/')
def index():
    """Главная страница со списком кошельков и историей транзакций"""
    wallets = db.get_all_wallets()
    
    # Получаем транзакции всех кошельков
    transactions = db.get_all_transactions(limit=100)
    
    # Если транзакций нет в БД, пробуем получить их из блокчейна (только для первых 5 кошельков)
    if not transactions and wallets:
        try:
            # Получаем транзакции для каждого кошелька
            for wallet in wallets[:5]:  # Ограничиваем для производительности
                try:
                    txs = tron_api.get_transactions(wallet['address'], limit=20)
                    for tx in txs:
                        db.add_transaction(
                            wallet_address=wallet['address'],
                            tx_hash=tx.get('tx_hash', ''),
                            tx_type=tx.get('type', 'unknown'),
                            amount=tx.get('amount', 0),
                            token=tx.get('token', 'TRX'),
                            from_address=tx.get('from_address', ''),
                            to_address=tx.get('to_address', ''),
                            timestamp=tx.get('timestamp', 0)
                        )
                except Exception as e:
                    logger.error(f"Ошибка получения транзакций для {wallet['address']}: {e}")
            
            # Получаем обновленный список транзакций
            transactions = db.get_all_transactions(limit=100)
        except Exception as e:
            logger.error(f"Ошибка при загрузке транзакций: {e}")
    
    return render_template('index.html', wallets=wallets, transactions=transactions)


@app.route('/wallet/create', methods=['GET', 'POST'])
def create_wallet():
    """Создание нового кошелька"""
    if request.method == 'POST':
        try:
            alias = request.form.get('alias', '').strip()
            client_name = request.form.get('client_name', '').strip()

            # Генерируем новый кошелек
            wallet_data = wallet_manager.generate_wallet()

            # Шифруем приватный ключ и мнемонику
            encrypted_private_key = encryption_manager.encrypt(wallet_data['private_key'])
            encrypted_mnemonic = encryption_manager.encrypt(wallet_data['mnemonic'])

            # Сохраняем в БД
            wallet_id = db.add_wallet(
                address=wallet_data['address'],
                encrypted_private_key=encrypted_private_key,
                encrypted_mnemonic=encrypted_mnemonic,
                alias=alias if alias else None,
                client_name=client_name if client_name else None
            )

            logger.info(f"Создан новый кошелек: {wallet_data['address']}")

            flash(f'Кошелек успешно создан! Адрес: {wallet_data["address"]}', 'success')

            # Показываем мнемонику пользователю ОДИН РАЗ
            return render_template('wallet_created.html',
                                   address=wallet_data['address'],
                                   mnemonic=wallet_data['mnemonic'])

        except Exception as e:
            logger.error(f"Ошибка при создании кошелька: {e}")
            flash(f'Ошибка при создании кошелька: {str(e)}', 'danger')
            return redirect(url_for('create_wallet'))

    return render_template('create_wallet.html')


@app.route('/wallet/import', methods=['GET', 'POST'])
def import_wallet():
    """Импорт существующего кошелька по сид-фразе или приватному ключу"""
    if request.method == 'POST':
        try:
            import_method = request.form.get('import_method', 'mnemonic')
            alias = request.form.get('alias', '').strip()
            client_name = request.form.get('client_name', '').strip()

            # Восстанавливаем кошелек в зависимости от выбранного метода
            if import_method == 'mnemonic':
                mnemonic = request.form.get('mnemonic', '').strip()
                if not mnemonic:
                    flash('Введите сид-фразу', 'danger')
                    return redirect(url_for('import_wallet'))

                wallet_data = wallet_manager.recover_wallet_from_mnemonic(mnemonic)

            elif import_method == 'private_key':
                private_key = request.form.get('private_key', '').strip()
                if not private_key:
                    flash('Введите приватный ключ', 'danger')
                    return redirect(url_for('import_wallet'))

                wallet_data = wallet_manager.recover_wallet_from_private_key(private_key)

            else:
                flash('Неизвестный метод импорта', 'danger')
                return redirect(url_for('import_wallet'))

            # Проверяем, не существует ли уже такой кошелек
            existing_wallet = db.get_wallet_by_address(wallet_data['address'])
            if existing_wallet:
                flash(f'Кошелек с адресом {wallet_data["address"]} уже существует в системе!', 'warning')
                return redirect(url_for('wallet_details', address=wallet_data['address']))

            # Шифруем приватный ключ
            encrypted_private_key = encryption_manager.encrypt(wallet_data['private_key'])

            # Шифруем мнемонику (если есть)
            if wallet_data['mnemonic']:
                encrypted_mnemonic = encryption_manager.encrypt(wallet_data['mnemonic'])
            else:
                # Если мнемоники нет (импорт по ключу), сохраняем пустую строку
                encrypted_mnemonic = encryption_manager.encrypt('')

            # Сохраняем в БД
            wallet_id = db.add_wallet(
                address=wallet_data['address'],
                encrypted_private_key=encrypted_private_key,
                encrypted_mnemonic=encrypted_mnemonic,
                alias=alias if alias else None,
                client_name=client_name if client_name else None
            )

            method_name = 'сид-фразе' if import_method == 'mnemonic' else 'приватному ключу'
            logger.info(f"Импортирован кошелек по {method_name}: {wallet_data['address']}")

            flash(f'Кошелек успешно импортирован! Адрес: {wallet_data["address"]}', 'success')
            return redirect(url_for('wallet_details', address=wallet_data['address']))

        except ValueError as e:
            logger.error(f"Ошибка валидации: {e}")
            flash(f'Ошибка: {str(e)}', 'danger')
            return redirect(url_for('import_wallet'))
        except Exception as e:
            logger.error(f"Ошибка при импорте кошелька: {e}")
            flash(f'Ошибка при импорте кошелька: {str(e)}', 'danger')
            return redirect(url_for('import_wallet'))

    return render_template('import_wallet.html')


@app.route('/wallet/<address>')
def wallet_details(address):
    """Детальная информация о кошельке"""
    wallet = db.get_wallet_by_address(address)

    if not wallet:
        flash('Кошелек не найден', 'danger')
        return redirect(url_for('index'))

    return render_template('wallet_details.html', wallet=wallet)


@app.route('/wallet/<address>/update_balance', methods=['POST'])
def update_balance(address):
    """Обновление баланса кошелька"""
    try:
        wallet = db.get_wallet_by_address(address)

        if not wallet:
            return jsonify({'error': 'Кошелек не найден'}), 404

        # Получаем балансы из блокчейна
        balances = tron_api.get_balances(address)

        # Обновляем в БД
        db.update_balance(address, balances['trx'], balances['usdt'])

        logger.info(f"Обновлены балансы для {address}: TRX={balances['trx']}, USDT={balances['usdt']}")

        return jsonify({
            'success': True,
            'trx': balances['trx'],
            'usdt': balances['usdt']
        })

    except Exception as e:
        logger.error(f"Ошибка обновления баланса для {address}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/wallet/<address>/update_info', methods=['POST'])
def update_wallet_info(address):
    """Обновление информации о кошельке (алиас, клиент)"""
    try:
        alias = request.form.get('alias', '').strip()
        client_name = request.form.get('client_name', '').strip()

        db.update_wallet_info(
            address=address,
            alias=alias if alias else None,
            client_name=client_name if client_name else None
        )

        flash('Информация о кошельке обновлена', 'success')
        return redirect(url_for('wallet_details', address=address))

    except Exception as e:
        logger.error(f"Ошибка обновления информации для {address}: {e}")
        flash(f'Ошибка: {str(e)}', 'danger')
        return redirect(url_for('wallet_details', address=address))


@app.route('/wallet/<address>/delete', methods=['POST'])
def delete_wallet(address):
    """Удаление кошелька"""
    try:
        wallet = db.get_wallet_by_address(address)

        if not wallet:
            flash('Кошелек не найден', 'danger')
            return redirect(url_for('index'))

        # Удаляем кошелек из БД
        success = db.delete_wallet(address)

        if success:
            logger.info(f"Кошелек удален: {address}")
            flash(f'Кошелек {address[:10]}...{address[-8:]} успешно удален', 'success')
        else:
            flash('Ошибка при удалении кошелька', 'danger')

        return redirect(url_for('index'))

    except Exception as e:
        logger.error(f"Ошибка удаления кошелька {address}: {e}")
        flash(f'Ошибка: {str(e)}', 'danger')
        return redirect(url_for('wallet_details', address=address))


@app.route('/aml/check', methods=['GET', 'POST'])
def aml_check():
    """AML проверка стороннего адреса"""
    if request.method == 'POST':
        address = request.form.get('address', '').strip()

        if not wallet_manager.validate_address(address):
            flash('Некорректный TRON адрес', 'danger')
            return redirect(url_for('aml_check'))

        try:
            # Выполняем AML проверку
            result = aml_checker.check_address(address)

            return render_template('aml_result.html', result=result)

        except Exception as e:
            logger.error(f"Ошибка AML проверки для {address}: {e}")
            flash(f'Ошибка проверки: {str(e)}', 'danger')
            return redirect(url_for('aml_check'))

    return render_template('aml_check.html')


@app.route('/wallet/<address>/aml_check', methods=['POST'])
def wallet_aml_check(address):
    """AML проверка собственного кошелька"""
    try:
        wallet = db.get_wallet_by_address(address)

        if not wallet:
            return jsonify({'error': 'Кошелек не найден'}), 404

        # Выполняем AML проверку
        result = aml_checker.check_address(address)

        # Обновляем риск-скор в БД
        db.update_aml_score(address, result['risk_score'])

        logger.info(f"AML проверка для {address}: риск-скор = {result['risk_score']}")

        return jsonify({
            'success': True,
            'risk_score': result['risk_score'],
            'risk_level': result['risk_level'],
            'details': result['details']
        })

    except Exception as e:
        logger.error(f"Ошибка AML проверки для {address}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/update_all_balances', methods=['POST'])
def update_all_balances():
    """Обновить балансы всех кошельков"""
    try:
        wallets = db.get_all_wallets()
        updated_count = 0

        for wallet in wallets:
            try:
                balances = tron_api.get_balances(wallet['address'])
                db.update_balance(wallet['address'], balances['trx'], balances['usdt'])
                updated_count += 1
            except Exception as e:
                logger.error(f"Ошибка обновления баланса для {wallet['address']}: {e}")

        flash(f'Обновлено балансов: {updated_count} из {len(wallets)}', 'success')
        return redirect(url_for('index'))

    except Exception as e:
        logger.error(f"Ошибка массового обновления балансов: {e}")
        flash(f'Ошибка: {str(e)}', 'danger')
        return redirect(url_for('index'))


@app.template_filter('timestamp')
def timestamp_filter(value):
    """Преобразовать timestamp в дату"""
    try:
        if value:
            if isinstance(value, (int, float)):
                return datetime.fromtimestamp(float(value)).strftime('%d.%m.%Y %H:%M')
            elif isinstance(value, str):
                # Пытаемся преобразовать строку в timestamp
                try:
                    return datetime.fromtimestamp(float(value)).strftime('%d.%m.%Y %H:%M')
                except:
                    return value
        return value
    except:
        return value


@app.template_filter('format_number')
def format_number_filter(value, decimals=2):
    """Форматировать число с разделителями тысяч"""
    try:
        if value is None:
            return "0"
        num = float(value)
        # Форматируем с нужным количеством знаков после запятой
        formatted = f"{num:,.{decimals}f}"
        # Заменяем запятую на точку для десятичных знаков, но оставляем запятые для разделителей тысяч
        # Для этого используем более сложную логику
        parts = formatted.split('.')
        if len(parts) == 2:
            # Заменяем запятые в целой части на пробелы (для разделителей тысяч)
            integer_part = parts[0].replace(',', ' ')
            return f"{integer_part}.{parts[1]}"
        return formatted.replace(',', ' ')
    except:
        return str(value)


if __name__ == '__main__':
    logger.info("Запуск TRC-20 Wallet Manager...")
    app.run(debug=True, host='0.0.0.0', port=5001)
