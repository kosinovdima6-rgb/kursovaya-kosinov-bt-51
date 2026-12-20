# NIGHTSHIFT — система управления автосервисом

## Требования
- Python 3.11+
- PostgreSQL 16+
- `psycopg2-binary`
- `.env` с `DATABASE_URL`, `FLASK_SECRET_KEY`, `FERNET_KEY`

## 1. Создать PostgreSQL заранее
Создайте базу `autoservice` и пользователя `autoservice_app` через pgAdmin
или выполните команды из `sql/postgresql_setup.sql` от имени администратора PostgreSQL.
Замените демонстрационный пароль на собственный.

## 2. Настроить окружение
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
В `.env` установите:
- `DATABASE_URL=postgresql+psycopg2://autoservice_app:ВАШ_ПАРОЛЬ@127.0.0.1:5432/autoservice\n- `POSTGRES_PASSWORD` — пароль для Docker Compose (можно тот же, что у роли)`
- `FLASK_SECRET_KEY` — длинная случайная строка;
- `FERNET_KEY` — сгенерированный Fernet ключ;
- `COOKIE_SECURE=false` только для локального HTTP; для HTTPS включить `true`.

Сгенерировать ключи:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
Не меняйте `FERNET_KEY` после сохранения зашифрованных телефонов/VIN без процедуры
перешифрования: старые значения иначе нельзя будет расшифровать.

## 3. Создать таблицы ДО запуска Flask
```powershell
python scripts/init_db.py
```
Этот скрипт создаёт структуру PostgreSQL. `create_app()` больше не создаёт таблицы
автоматически при старте веб-сервера.

## 4. Добавить демонстрационные данные
```powershell
python scripts/seed.py
```
Скрипт добавляет не менее 5000 записей в основную таблицу `service_requests`,
а также связанные автомобили и демонстрационные учётные записи.

Демо-учётные записи:
- admin / ChangeMe_Admin_2026!
- master / ChangeMe_Master_2026!
- mechanic / ChangeMe_Mechanic_2026!
- client / ChangeMe_Client_2026!

Это только локальные тестовые пароли. Поменяйте их перед показом/развёртыванием.

## 5. Запустить Flask
```powershell
python run.py
```
- сайт: http://127.0.0.1:5000/
- административная панель: http://127.0.0.1:5000/admin
- пользователи: http://127.0.0.1:5000/admin/users

## 6. DataLens
Выполните `sql/datalens_readonly.sql` от владельца БД.
Подключите Yandex DataLens к PostgreSQL с read-only пользователем `datalens_reader`.
Используйте представления `datalens_request_status` и `datalens_monthly_requests`.
Не предоставляйте DataLens доступ к `users.phone_encrypted` и `vehicles.vin_encrypted`.

## 7. Docker
Заполните `.env` и `POSTGRES_PASSWORD`, затем:
```bash
docker compose up --build
```
Контейнер web выполняет `init_db.py`, затем `seed.py`, и только после этого запускает Gunicorn.

## Важно
База данных PostgreSQL должна быть доступна до запуска `scripts/init_db.py`.
Веб-сервер не создаёт БД сам.
Подробный контрольный список — `docs/Перед_сдачей.md`.

Проверить количество:
```sql
SELECT COUNT(*) FROM service_requests;
```
Ожидаемое условие после seed: результат не меньше 5000.
