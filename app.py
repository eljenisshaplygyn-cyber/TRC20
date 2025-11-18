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
    
    # Получаем параметры фильтрации и сортировки из запроса
    filters = {}
    if request.args.get('filter_type'):
        filters['type'] = request.args.get('filter_type')
    if request.args.get('filter_token'):
        filters['token'] = request.args.get('filter_token')
    if request.args.get('filter_wallet'):
        filters['wallet_address'] = request.args.get('filter_wallet')
    if request.args.get('filter_address'):
        filters['address'] = request.args.get('filter_address')
    if request.args.get('filter_min_amount'):
        try:
            filters['min_amount'] = float(request.args.get('filter_min_amount'))
        except ValueError:
            pass
    if request.args.get('filter_max_amount'):
        try:
            filters['max_amount'] = float(request.args.get('filter_max_amount'))
        except ValueError:
            pass
    
    # Параметры сортировки
    sort_by = request.args.get('sort_by', 'timestamp')
    sort_order = request.args.get('sort_order', 'DESC')
    
    # Получаем транзакции с фильтрами и сортировкой
    transactions = db.get_all_transactions(limit=500, filters=filters if filters else None, 
                                          sort_by=sort_by, sort_order=sort_order)
    
    # Получаем данные адресной книги для отображения в транзакциях
    address_book_data = db.get_address_book_for_transactions()
    
    return render_template('index.html', wallets=wallets, transactions=transactions,
                         filters=filters if filters else {}, sort_by=sort_by, sort_order=sort_order,
                         address_book=address_book_data)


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


@app.route('/wallet/add', methods=['GET', 'POST'])
def add_wallet():
    """Добавление кошелька для мониторинга по адресу"""
    if request.method == 'POST':
        try:
            address = request.form.get('address', '').strip()
            alias = request.form.get('alias', '').strip()
            client_name = request.form.get('client_name', '').strip()

            if not address:
                flash('Введите адрес кошелька', 'danger')
                return redirect(url_for('add_wallet'))

            # Проверяем валидность адреса
            if not wallet_manager.validate_address(address):
                flash('Некорректный TRON адрес', 'danger')
                return redirect(url_for('add_wallet'))

            # Проверяем, не существует ли уже такой кошелек
            existing_wallet = db.get_wallet_by_address(address)
            if existing_wallet:
                flash(f'Кошелек с адресом {address} уже существует в системе!', 'warning')
                return redirect(url_for('wallet_details', address=address))

            # Добавляем кошелек для мониторинга
            wallet_id = db.add_monitored_wallet(
                address=address,
                alias=alias if alias else None,
                client_name=client_name if client_name else None
            )

            # Получаем начальные балансы
            try:
                balances = tron_api.get_balances(address)
                db.update_balance(address, balances['trx'], balances['usdt'])
            except Exception as e:
                logger.warning(f"Не удалось получить балансы для {address}: {e}")

            logger.info(f"Добавлен кошелек для мониторинга: {address}")

            flash(f'Кошелек успешно добавлен для мониторинга! Адрес: {address}', 'success')
            return redirect(url_for('wallet_details', address=address))

        except Exception as e:
            logger.error(f"Ошибка при добавлении кошелька: {e}")
            flash(f'Ошибка при добавлении кошелька: {str(e)}', 'danger')
            return redirect(url_for('add_wallet'))

    return render_template('add_wallet.html')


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
    """Удаление кошелька
    
    Удаляет:
    - Кошелек из таблицы wallets (включая encrypted_private_key и encrypted_mnemonic)
    - Все транзакции этого кошелька из таблицы transactions
    
    НЕ удаляет:
    - Записи из адресной книги (address_book) - они остаются для истории
    """
    try:
        wallet = db.get_wallet_by_address(address)
        if not wallet:
            flash('Кошелек не найден', 'danger')
            return redirect(url_for('index'))
        
        # Проверяем, есть ли у кошелька приватный ключ (импортированный кошелек)
        has_private_key = wallet.get('encrypted_private_key') is not None
        
        success = db.delete_wallet(address)
        if success:
            if has_private_key:
                flash('Кошелек успешно удален. Все данные, включая сид-фразу, удалены из системы.', 'success')
            else:
                flash('Кошелек для мониторинга успешно удален. Все транзакции удалены.', 'success')
            logger.info(f"Удален кошелек {address} (импортированный: {has_private_key})")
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


@app.route('/update_all_transactions', methods=['POST'])
def update_all_transactions():
    """Обновить транзакции всех кошельков"""
    try:
        wallets = db.get_all_wallets()
        updated_count = 0
        total_transactions = 0
        new_transactions = 0

        for wallet in wallets:
            try:
                # Получаем все транзакции из блокчейна (limit=0 означает все транзакции)
                txs = tron_api.get_transactions(wallet['address'], limit=0)
                
                for tx in txs:
                    tx_hash = tx.get('tx_hash', '')
                    if not tx_hash:
                        continue
                    
                    # Проверяем, существует ли транзакция в БД
                    existing = db.get_transaction_by_hash(tx_hash)
                    if not existing:
                        new_transactions += 1
                    
                    tx_amount = tx.get('amount', 0)
                    tx_token = tx.get('token', 'TRX')
                    from_addr = tx.get('from_address', '')
                    to_addr = tx.get('to_address', '')
                    
                    # INSERT OR REPLACE обновит существующие транзакции с правильным токеном
                    db.add_transaction(
                        wallet_address=wallet['address'],
                        tx_hash=tx_hash,
                        tx_type=tx.get('type', 'unknown'),
                        amount=tx_amount,
                        token=tx_token,
                        from_address=from_addr,
                        to_address=to_addr,
                        timestamp=tx.get('timestamp', 0)
                    )
                    total_transactions += 1
                    
                    # Добавляем адреса в адресную книгу, если это USDT транзакция с суммой > 1 USDT
                    if tx_token == 'USDT' and tx_amount > 1.0:
                        # Определяем, является ли наш кошелек отправителем или получателем
                        is_sent = from_addr and from_addr.upper() == wallet['address'].upper()
                        
                        # Добавляем адрес отправителя (если это не наш кошелек)
                        if from_addr and from_addr.upper() != wallet['address'].upper():
                            try:
                                # Для отправителя это расход (IN) - адрес отправляет деньги
                                db.add_or_update_address_book(from_addr, usdt_amount_in=tx_amount, usdt_amount_out=0)
                            except Exception as e:
                                logger.warning(f"Ошибка добавления адреса {from_addr} в адресную книгу: {e}")
                        
                        # Добавляем адрес получателя (если это не наш кошелек)
                        if to_addr and to_addr.upper() != wallet['address'].upper():
                            try:
                                # Для получателя это доход (OUT) - адрес получает деньги
                                db.add_or_update_address_book(to_addr, usdt_amount_in=0, usdt_amount_out=tx_amount)
                            except Exception as e:
                                logger.warning(f"Ошибка добавления адреса {to_addr} в адресную книгу: {e}")
                
                updated_count += 1
            except Exception as e:
                logger.error(f"Ошибка получения транзакций для {wallet['address']}: {e}")

        # Исправляем существующие транзакции с TRC20 на USDT
        try:
            fixed_count = db.fix_usdt_transactions(Config.USDT_CONTRACT)
            logger.info(f"Исправлено {fixed_count} транзакций с TRC20 на USDT")
        except Exception as e:
            logger.warning(f"Не удалось исправить транзакции USDT: {e}")

        flash(f'Updated transactions for {updated_count} wallets. Processed {total_transactions} transactions ({new_transactions} new).', 'success')
        return redirect(url_for('index'))

    except Exception as e:
        logger.error(f"Ошибка массового обновления транзакций: {e}")
        flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('index'))


@app.route('/fix_usdt_transactions', methods=['POST'])
def fix_usdt_transactions():
    """Исправить существующие транзакции с TRC20 на USDT"""
    try:
        fixed_count = db.fix_usdt_transactions(Config.USDT_CONTRACT)
        flash(f'Исправлено {fixed_count} транзакций с TRC20 на USDT', 'success')
        logger.info(f"Исправлено {fixed_count} транзакций с TRC20 на USDT")
    except Exception as e:
        logger.error(f"Ошибка при исправлении транзакций USDT: {e}")
        flash(f'Ошибка: {str(e)}', 'danger')
    
    return redirect(url_for('index'))


@app.route('/address_book')
def address_book():
    """Страница адресной книги"""
    min_usdt = request.args.get('min_usdt', 1.0, type=float)
    
    # Параметры сортировки
    sort_by = request.args.get('sort_by', 'total_usdt_amount')
    sort_order = request.args.get('sort_order', 'DESC')
    
    # Получаем адреса, сгруппированные по nickname
    grouped_addresses = db.get_address_book_grouped_by_nickname(min_usdt=min_usdt, sort_by=sort_by, sort_order=sort_order)
    
    # Вычисляем итоговые суммы для каждой группы
    grouped_with_totals = {}
    for nickname, addresses_list in grouped_addresses.items():
        total_in = sum(addr.get('total_usdt_out', 0) or 0 for addr in addresses_list)
        total_out = sum(addr.get('total_usdt_in', 0) or 0 for addr in addresses_list)
        total_tx = sum(addr.get('transaction_count', 0) or 0 for addr in addresses_list)
        grouped_with_totals[nickname] = {
            'addresses': addresses_list,
            'total_in': total_in,
            'total_out': total_out,
            'total_tx': total_tx
        }
    
    return render_template('address_book.html', grouped_addresses=grouped_with_totals, min_usdt=min_usdt, 
                         sort_by=sort_by, sort_order=sort_order)


@app.route('/address_book/<address>/edit', methods=['GET', 'POST'])
def edit_address_book(address):
    """Редактирование записи в адресной книге"""
    if request.method == 'POST':
        try:
            nickname = request.form.get('nickname', '').strip() or None
            manager = request.form.get('manager', '').strip() or None

            db.update_address_book_info(address, nickname=nickname, manager=manager)
            flash('Информация об адресе обновлена', 'success')
            return redirect(url_for('address_book'))
        except Exception as e:
            logger.error(f"Ошибка обновления адреса {address}: {e}")
            flash(f'Ошибка: {str(e)}', 'danger')
            return redirect(url_for('address_book'))

    entry = db.get_address_book_entry(address)
    if not entry:
        flash('Адрес не найден в адресной книге', 'danger')
        return redirect(url_for('address_book'))

    return render_template('edit_address_book.html', entry=entry)


@app.route('/api/address_book/<address>/update', methods=['POST'])
def api_update_address_book(address):
    """API endpoint для обновления информации об адресе через AJAX"""
    try:
        data = request.get_json()
        nickname = data.get('nickname', '').strip() or None
        manager = data.get('manager', '').strip() or None

        db.update_address_book_info(address, nickname=nickname, manager=manager)
        
        # Получаем обновленную запись
        entry = db.get_address_book_entry(address)
        
        return jsonify({
            'success': True,
            'nickname': entry.get('nickname') or '',
            'manager': entry.get('manager') or ''
        })
    except Exception as e:
        logger.error(f"Ошибка обновления адреса {address}: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 400


@app.route('/api/address_book/update_nickname_group', methods=['POST'])
def api_update_nickname_group():
    """API endpoint для обновления nickname для группы адресов"""
    try:
        data = request.get_json()
        addresses = data.get('addresses', [])
        nickname = data.get('nickname', '').strip() or None

        if not addresses:
            return jsonify({
                'success': False,
                'error': 'No addresses provided'
            }), 400

        # Обновляем nickname для всех адресов в группе
        updated_count = 0
        for address in addresses:
            try:
                db.update_address_book_info(address, nickname=nickname)
                updated_count += 1
            except Exception as e:
                logger.warning(f"Ошибка обновления адреса {address}: {e}")

        return jsonify({
            'success': True,
            'nickname': nickname or '',
            'updated_count': updated_count
        })
    except Exception as e:
        logger.error(f"Ошибка обновления группы адресов: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 400


@app.route('/address_book/<address>/delete', methods=['POST'])
def delete_address_book(address):
    """Удаление записи из адресной книги"""
    try:
        success = db.delete_address_book_entry(address)
        if success:
            flash('Адрес удален из адресной книги', 'success')
        else:
            flash('Адрес не найден', 'danger')
    except Exception as e:
        logger.error(f"Ошибка удаления адреса {address}: {e}")
        flash(f'Ошибка: {str(e)}', 'danger')
    
    return redirect(url_for('address_book'))


@app.route('/address_book/populate', methods=['POST'])
def populate_address_book():
    """Заполнить адресную книгу из существующих транзакций"""
    try:
        # Удаляем все записи собственных кошельков из адресной книги
        wallets = db.get_all_wallets()
        wallet_addresses = {w['address'].upper() for w in wallets}
        
        conn = db.get_connection()
        cursor = conn.cursor()
        
        deleted_count = 0
        for wallet_addr in wallet_addresses:
            cursor.execute('DELETE FROM address_book WHERE address = ?', (wallet_addr,))
            if cursor.rowcount > 0:
                deleted_count += 1
        
        conn.commit()
        conn.close()
        
        # Получаем все USDT транзакции с суммой > 1.0 напрямую из БД
        conn = db.get_connection()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT from_address, to_address, amount
            FROM transactions
            WHERE token = 'USDT' AND amount > 1.0
        ''')
        
        transactions = cursor.fetchall()
        conn.close()
        
        # Собираем все уникальные адреса и разделяем их транзакции на IN и OUT
        address_data = {}  # {address: {'in': amount, 'out': amount}}
        
        for tx in transactions:
            tx_amount = float(tx[2]) if tx[2] else 0.0
            from_addr = tx[0] if tx[0] else ''
            to_addr = tx[1] if tx[1] else ''
            
            # Суммируем расходы (IN) для адреса отправителя (если это не наш кошелек)
            if from_addr and from_addr.upper() not in wallet_addresses:
                if from_addr not in address_data:
                    address_data[from_addr] = {'in': 0, 'out': 0}
                address_data[from_addr]['in'] += tx_amount
            
            # Суммируем доходы (OUT) для адреса получателя (если это не наш кошелек)
            if to_addr and to_addr.upper() not in wallet_addresses:
                if to_addr not in address_data:
                    address_data[to_addr] = {'in': 0, 'out': 0}
                address_data[to_addr]['out'] += tx_amount
        
        # Добавляем/обновляем адреса в адресной книге
        added_count = 0
        conn = db.get_connection()
        cursor = conn.cursor()
        
        for address, amounts in address_data.items():
            try:
                # Получаем количество транзакций для этого адреса
                cursor.execute('''
                    SELECT COUNT(*) FROM transactions
                    WHERE (from_address = ? OR to_address = ?) AND token = 'USDT' AND amount > 1.0
                ''', (address, address))
                tx_count = cursor.fetchone()[0]
                
                # Добавляем или обновляем адрес с разделением IN и OUT
                db.add_or_update_address_book(address, 
                                             usdt_amount_in=amounts['in'], 
                                             usdt_amount_out=amounts['out'],
                                             transaction_count=tx_count)
                added_count += 1
            except Exception as e:
                logger.warning(f"Ошибка добавления адреса {address} в адресную книгу: {e}")
        
        conn.close()
        
        flash(f'Обработано транзакций: {len(transactions)}. Добавлено/обновлено уникальных адресов: {added_count}. Удалено собственных кошельков: {deleted_count}', 'success')
        logger.info(f"Заполнена адресная книга: обработано {len(transactions)} транзакций, добавлено/обновлено {added_count} уникальных адресов, удалено {deleted_count} собственных кошельков")
    except Exception as e:
        logger.error(f"Ошибка заполнения адресной книги: {e}")
        flash(f'Ошибка: {str(e)}', 'danger')
    
    return redirect(url_for('address_book'))


@app.route('/api/wallets/reorder', methods=['POST'])
def reorder_wallets():
    """API endpoint для изменения порядка кошельков"""
    try:
        data = request.get_json()
        wallet_orders = data.get('orders', [])
        
        if not wallet_orders:
            return jsonify({'success': False, 'error': 'Не указан порядок кошельков'}), 400
        
        # Преобразуем список словарей в список кортежей (address, sort_order)
        orders = [(item['address'], item['order']) for item in wallet_orders]
        
        db.update_wallet_order(orders)
        
        logger.info(f"Обновлен порядок кошельков: {len(orders)} кошельков")
        
        return jsonify({'success': True})
    except Exception as e:
        logger.error(f"Ошибка при изменении порядка кошельков: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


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
