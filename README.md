# Кинотека (Movie Library)

Учебный клиент-серверный проект для просмотра и управления каталогом фильмов. Frontend реализован на HTML, CSS и JavaScript, Backend — на **Python/FastAPI** с базой данных **PostgreSQL**. Backend и база данных запускаются через **Docker Compose**.

## Содержание

- [Возможности](#возможности)
- [Технологии](#технологии)
- [Структура проекта](#структура-проекта)
- [Требования](#требования)
- [Настройка перед первым запуском](#настройка-перед-первым-запуском)
- [Запуск через Docker](#запуск-через-docker)
- [Проверка работы](#проверка-работы)
- [API](#api)
- [Авторизация](#авторизация)
- [Остановка проекта](#остановка-проекта)
- [Запуск Backend без Docker](#запуск-backend-без-docker)
- [Важно о данных базы](#важно-о-данных-базы)

## Возможности

В проекте реализованы:

- просмотр каталога фильмов, поиск, фильтрация и сортировка;
- создание, изменение и удаление фильмов;
- получение списка жанров и жанра по ID;
- создание и удаление жанров;
- регистрация пользователя;
- вход пользователя по email и паролю;
- выдача JWT-токена;
- просмотр и изменение профиля, включая смену пароля;
- личные оценки фильмов и список избранного;
- предварительное заполнение каталога демонстрационными фильмами;
- проверка подключения к PostgreSQL.

Пароли пользователей сохраняются в виде хеша Argon2, а не в открытом виде.

## Технологии

- Python 3.12
- FastAPI
- Uvicorn
- PostgreSQL 18
- SQLAlchemy
- Alembic
- Pydantic
- JWT (Bearer authentication)
- Argon2
- Docker и Docker Compose
- Swagger UI

## Структура проекта

```text
Movie-Library/
├── install.py
├── uninstall.py
├── Кинотека.docx
├── .env
├── src/
│   ├── backend/
│   │   ├── app/
│   │   │   ├── main.py
│   │   │   ├── database.py
│   │   │   ├── models.py
│   │   │   ├── schemas.py
│   │   │   ├── security.py
│   │   │   ├── seed.py
│   │   │   └── ...
│   │   ├── alembic/
│   │   ├── requirements.txt
│   │   └── Dockerfile
│   ├── frontend/
│   │   ├── index.html
│   │   ├── css/
│   │   ├── js/app.js
│   │   └── images/
│   ├── docker-compose.yml
│   └── .env.example
└── README.md
```

Файлы `.env` содержат настройки и секреты. Их не следует добавлять в GitHub или отправлять другим людям.

## Frontend — дизайн-прототип

В `src/frontend/` находится адаптивный интерфейс Cinema Premium на HTML, CSS и JavaScript без сборщика. Интерфейс подключён к реальному FastAPI Backend: используются каталог и жанры, JWT-регистрация и вход, профиль и смена пароля, избранное и личные оценки.

Обычный запуск всего проекта выполняется установщиком из корневой папки:

```bash
python3 install.py
```

На Windows:

```powershell
py -3 install.py
```

Установщик запускает Docker Desktop при необходимости, создаёт настройки, базы и frontend/backend-сервисы. После запуска откройте <http://127.0.0.1:5500>.

## Требования

Для запуска через Docker нужны:

- Git;
- Docker Desktop с установленным Docker Compose;
- Python 3.9 или новее для установщика;
- доступ к GitHub для клонирования репозитория.

## Настройка перед первым запуском

### 1. Скачать проект

Откройте терминал (macOS/Linux) или PowerShell (Windows) и выполните:

```bash
git clone https://github.com/koll777/Movie-Library.git
cd Movie-Library
```

### 2. Установить и запустить проект

Из корневой папки проекта запустите один установщик. Он подготовит и запустит приложение полностью:

- запустит Docker Desktop, если он ещё не запущен;
- запросит пароль PostgreSQL при первом запуске;
- создаст `.env` и сгенерирует JWT-секрет;
- проверит Docker Compose и создаст Docker Volume;
- запустит PostgreSQL;
- синхронизирует пароль базы с `.env`;
- соберёт и запустит backend;
- запустит frontend-сервер;
- откроет приложение в браузере.

**macOS / Linux:**

```bash
python3 install.py
```

**Windows PowerShell:**

```powershell
py -3 install.py
```

Запускайте команду из корневой папки проекта, где находится `install.py`. При первом запуске установщик попросит придумать и подтвердить пароль PostgreSQL длиной не менее 10 символов. При вводе пароль **не отображается** в консоли — это нормально.

Установщик создаёт `.env` с параметрами:

```env
DB_HOST=localhost
DB_PORT=5433
DB_NAME=kinoteka
DB_USER=postgres
POSTGRES_PASSWORD=<введённый пароль>
JWT_SECRET_KEY=<сгенерированный секрет>
ADMIN_EMAIL=<email для роли администратора>
OMDB_API_KEY=<необязательный ключ OMDb>
OMDB_TIMEOUT=8
OMDB_RETRIES=2
```

Установщик попросит email аккаунта администратора. Email можно оставить пустым и указать позже.
При регистрации аккаунта с указанным email Backend сразу назначит ему роль `admin`.
Если пользователь с таким email уже существует, роль назначится при следующем входе или запуске Backend.
Ключ OMDb необязателен: его ввод скрыт, пустое значение пропускает внешние рейтинги и загрузку
постеров из этого источника. При повторном запуске пустой ответ сохраняет ранее заданные значения.

Не публикуйте `.env`, пароль PostgreSQL, JWT-секрет или ключ OMDb. Файлы `.env` внутри папок исходного кода не используются.

## Запуск через Docker

Повторный запуск установщика обновит backend и запустит отсутствующие сервисы:

```bash
python3 install.py
```
При запуске Backend автоматически создаёт отсутствующие таблицы в PostgreSQL.

Проверить состояние контейнеров:

```bash
docker compose --env-file .env -f src/docker-compose.yml ps
```

Контейнер базы данных должен перейти в состояние `healthy`, а Backend — быть запущен.

Посмотреть логи Backend:

```bash
docker compose --env-file .env -f src/docker-compose.yml logs backend
```

Посмотреть логи базы данных:

```bash
docker compose --env-file .env -f src/docker-compose.yml logs db
```

## Проверка работы

После запуска откройте в браузере:

| Назначение | Адрес |
|---|---|
| Swagger UI | http://127.0.0.1:8000/docs |
| OpenAPI JSON | http://127.0.0.1:8000/openapi.json |
| Корневой маршрут | http://127.0.0.1:8000/ |
| Проверка PostgreSQL | http://127.0.0.1:8000/db-check |

В Swagger UI можно раскрывать маршруты, указывать данные запросов и нажимать **Try it out** для проверки API.

Успешная проверка `/db-check` возвращает сообщение:

```json
{
  "message": "PostgreSQL подключен успешно!"
}
```

Если браузер показывает `{"detail":"Not Found"}`, проверьте, что адрес введён точно: `http://127.0.0.1:8000/docs` — без лишних символов после `docs`.

## API

Базовый адрес Backend:

```text
http://127.0.0.1:8000
```

### Фильмы

| Метод | Endpoint | Назначение |
|---|---|---|
| GET | `/catalog` | Фильтрованный и сортируемый каталог с пагинацией (`search`, `genre`, `year`, `min_rating`, `sort`, `limit`, `offset`) |
| GET | `/movies` | Получить список фильмов |
| GET | `/movies/{movie_id}` | Получить фильм по ID |
| POST | `/movies` | Создать фильм |
| PUT | `/movies/{movie_id}` | Обновить фильм |
| DELETE | `/movies/{movie_id}` | Удалить фильм |

Для создания фильма пример тела запроса:

```json
{
  "title": "Пример фильма",
  "description": "Описание фильма",
  "release_year": 2024,
  "director": "Имя режиссёра",
  "poster_url": "https://example.com/poster.jpg",
  "genre_ids": [1]
}
```

Фактическая схема запроса отображается в Swagger UI.

### Жанры

| Метод | Endpoint | Назначение |
|---|---|---|
| GET | `/genres` | Получить список жанров |
| GET | `/genres/{genre_id}` | Получить жанр по ID |
| POST | `/genres` | Создать жанр |
| DELETE | `/genres/{genre_id}` | Удалить жанр |

### Пользователи

| Метод | Endpoint | Назначение |
|---|---|---|
| POST | `/users/register` | Регистрация |
| POST | `/users/login` | Вход и получение JWT |
| GET | `/users/me` | Профиль текущего пользователя |
| PUT | `/users/me/password` | Смена пароля текущего пользователя (требуется JWT) |

### Служебные маршруты

| Метод | Endpoint | Назначение |
|---|---|---|
| GET | `/` | Проверка доступности Backend |
| GET | `/db-check` | Проверка соединения с PostgreSQL |

## Авторизация

1. В Swagger UI выполните `POST /users/register`, передав имя пользователя, email и пароль.
2. Выполните `POST /users/login` с теми же email и паролем.
3. Скопируйте значение `access_token` из ответа.
4. Нажмите **Authorize** в Swagger UI.
5. Введите токен в формате `Bearer ВАШ_ACCESS_TOKEN` (если Swagger показывает поле для самого Bearer-токена, следуйте подсказке интерфейса).
6. Выполните `GET /users/me`.

При успешной авторизации сервер вернёт данные пользователя. Хеш пароля в ответ не включается.

Для смены пароля выполните `PUT /users/me/password` с JWT и JSON-телом:

```json
{
  "current_password": "текущий_пароль",
  "new_password": "новый_пароль_от_8_до_128_символов"
}
```

Новый пароль должен содержать от 8 до 128 символов и отличаться от текущего.

## Административный Backend

Пользователи имеют роли `user` и `admin`. Новая регистрация всегда создаёт роль `user`;
роли нельзя назначить в теле регистрации или изменить из собственного профиля.

Для назначения первого администратора введите email при запуске установщика либо укажите в
корневом `.env` значение `ADMIN_EMAIL`. Зарегистрируйте через Frontend аккаунт с тем же email:
роль администратора будет назначена сразу при регистрации. Если аккаунт с этим адресом уже
существует, войдите в него после применения настройки:

```env
ADMIN_EMAIL=admin@example.com
```

При входе указанного пользователя или запуске Backend ему будет назначена роль `admin`.
Повторное назначение безопасно. Другие пользователи при регистрации получают роль `user`;
публичного маршрута для произвольной регистрации администратора нет.

Чтобы заполнить/обновить внешние оценки IMDb и доступные постеры из OMDb, задайте
`OMDB_API_KEY` при установке или вручную в корневом `.env`, перезапустите Backend и в админ-панели
откройте **Фильмы → Обновить оценки и постеры**. Постеры затем отображаются в карточках каталога;
если изображение недоступно, карточка показывает безопасную текстовую заглушку.
Для нового фильма сначала сохраните его, затем нажмите **Обновить оценку и постер** в его строке.
Если название в каталоге переведено, укажите в форме фильма оригинальное название или IMDb ID
(например, `tt33764258`), чтобы OMDb нашёл точную запись. OMDb должен содержать этот фильм.

Применение миграций выполняется автоматически при запуске Backend-контейнера:

```bash
docker compose --env-file .env -f src/docker-compose.yml exec backend alembic upgrade head
```

Для отката одной миграции можно выполнить:

```bash
docker compose --env-file .env -f src/docker-compose.yml exec backend alembic downgrade -1
```

Все маршруты группы `/admin` требуют JWT действующего администратора. В Swagger UI нажмите
**Authorize**, введите полученный токен в формате `Bearer ВАШ_ACCESS_TOKEN`, затем используйте
маршруты раздела `Admin`.

Основные административные маршруты:

| Метод | Endpoint | Назначение |
|---|---|---|
| GET | `/admin/dashboard` | Сводная статистика |
| GET/PATCH/DELETE | `/admin/users/{user_id}` | Просмотр, изменение и удаление пользователя |
| PATCH | `/admin/users/{user_id}/role` | Изменение роли |
| PATCH | `/admin/users/{user_id}/status` | Блокировка или разблокировка |
| GET/POST/PUT/DELETE | `/admin/movies` и `/admin/movies/{movie_id}` | Управление фильмами |
| GET/POST/PUT/DELETE | `/admin/genres` и `/admin/genres/{genre_id}` | Управление жанрами |
| GET/DELETE | `/admin/ratings` и `/admin/ratings/{rating_id}` | Просмотр и удаление оценок |
| GET | `/admin/favorites` | Просмотр избранного |
| GET | `/admin/favorites/statistics` | Статистика избранного |
| GET | `/admin/analytics/*` | Аналитические распределения |
| GET | `/admin/audit-logs` | Журнал действий администратора |

## Остановка проекта

Чтобы остановить контейнеры, не удаляя данные базы:

```bash
docker compose --env-file .env -f src/docker-compose.yml stop
```

Чтобы снова запустить уже созданные контейнеры:

```bash
docker compose --env-file .env -f src/docker-compose.yml start
```

Чтобы остановить и удалить контейнеры и сеть Compose, сохранив постоянный Volume базы данных:

```bash
docker compose --env-file .env -f src/docker-compose.yml down
```

Frontend-сервер запускается установщиком в отдельном процессе. На macOS остановить его можно так:

```bash
lsof -nP -iTCP:5500 -sTCP:LISTEN
kill <PID>
```

**Не используйте `docker compose --env-file .env -f src/docker-compose.yml down -v` и не удаляйте Volume `kinoteka_postgres_data`, если хотите сохранить данные PostgreSQL.**

## Полное удаление

Удалить всё, что создал установщик проекта, можно одним скриптом:

```bash
python3 uninstall.py
```

На Windows:

```powershell
py -3 uninstall.py
```

Для удаления без интерактивного подтверждения:

```bash
python3 uninstall.py --yes
```

Удалитель останавливает frontend-сервер проекта, удаляет контейнеры и сеть Docker Compose, удаляет persistent Volume `kinoteka_postgres_data`, локальный Docker-образ backend и файлы `.env`, `frontend.log`, `frontend.pid`. Исходники проекта остаются.

## Запуск Backend без Docker

Этот способ предназначен для локального запуска Python-приложения. Для него PostgreSQL должен быть доступен с компьютера, а параметры подключения в корневом `.env` должны указывать на локальный адрес и опубликованный порт базы:

```env
DB_HOST=localhost
DB_PORT=5433
```

Параметры `DB_NAME`, `DB_USER`, `POSTGRES_PASSWORD` и `JWT_SECRET_KEY` берутся из корневого `.env`. Отдельный `src/backend/.env` не нужен.

Из корневой папки проекта:

```bash
cd src/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Для Windows PowerShell активация виртуального окружения:

```powershell
cd src/backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

После запуска документация API будет доступна по адресу http://127.0.0.1:8000/docs.

При локальном запуске Backend контейнер PostgreSQL должен быть запущен. Если порт `5433` занят другим процессом или контейнером, сначала необходимо разобраться, какой сервис его использует, а не удалять контейнер или Volume с данными.

## Важно о данных базы

PostgreSQL хранит данные в Docker Volume `kinoteka_postgres_data`. Контейнер можно пересоздать, не удаляя Volume: данные останутся в нём.

- Не удаляйте Volume, если в базе есть нужные данные.
- Не используйте `docker compose --env-file .env -f src/docker-compose.yml down -v` для обычной остановки проекта.
- Не меняйте пароль существующей базы простым изменением `.env`: переменная `POSTGRES_PASSWORD` применяется при первоначальной инициализации хранилища и сама по себе не меняет пароль уже созданного пользователя PostgreSQL.
- Для подключения Backend к БД внутри Compose используются `DB_HOST=db` и `DB_PORT=5432`; для локального запуска Python на компьютере — `DB_HOST=localhost` и `DB_PORT=5433`.
