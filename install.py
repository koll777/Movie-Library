#!/usr/bin/env python3

import getpass
import os
import re
import socket
import secrets
import subprocess
import sys
import tempfile
import time
import webbrowser
from urllib.request import urlopen
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
COMPOSE_FILE = ROOT / "src" / "docker-compose.yml"
REQUIRED_ENV_VARS = (
    "DB_HOST",
    "DB_PORT",
    "DB_NAME",
    "DB_USER",
    "POSTGRES_PASSWORD",
    "JWT_SECRET_KEY",
)
OPTIONAL_ENV_VARS = ("ADMIN_EMAIL", "OMDB_API_KEY")
DEFAULT_ENV_VALUES = {
    "DB_HOST": "localhost",
    "DB_PORT": "5433",
    "DB_NAME": "kinoteka",
    "DB_USER": "postgres",
}


class SetupError(Exception):
    pass


def _quote_env_value(value: str) -> str:
    escaped_value = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped_value}'"


def _format_env_entry(key: str, value: str) -> str:
    if value and key in ("POSTGRES_PASSWORD", "JWT_SECRET_KEY", "OMDB_API_KEY"):
        value = _quote_env_value(value)
    return f"{key}={value}\n"


def _write_new_env_file(path: Path, values: dict[str, str]) -> None:
    contents = "".join(_format_env_entry(key, value) for key, value in values.items())
    created = False
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as env_file:
            env_file.write(contents)
            env_file.flush()
            os.fsync(env_file.fileno())
    except OSError:
        if created and path.exists():
            path.unlink()
        raise


def _update_existing_env(path: Path, values: dict[str, str]) -> None:
    try:
        original_lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    except (OSError, UnicodeError) as error:
        raise SetupError("Не удалось прочитать существующий .env.") from error

    lines_by_key = {}
    for index, line in enumerate(original_lines):
        stripped_line = line.strip()
        if not stripped_line or stripped_line.startswith("#") or "=" not in stripped_line:
            continue
        key = stripped_line.split("=", 1)[0].strip()
        if key in values:
            lines_by_key.setdefault(key, []).append(index)

    duplicates = [key for key, indexes in lines_by_key.items() if len(indexes) > 1]
    if duplicates:
        raise SetupError(
            "В существующем .env повторяются параметры "
            f"{', '.join(duplicates)}. Исправьте дубликаты и запустите установщик снова."
        )

    replacement_lines = {}
    for key, value in values.items():
        indexes = lines_by_key.get(key)
        if indexes:
            replacement_lines[indexes[0]] = _format_env_entry(key, value)
        else:
            if original_lines and not original_lines[-1].endswith(("\n", "\r")):
                original_lines[-1] += "\n"
            original_lines.append(_format_env_entry(key, value))

    updated_lines = [
        replacement_lines.get(index, line)
        for index, line in enumerate(original_lines)
    ]
    temporary_path = None
    try:
        descriptor, temporary_path = tempfile.mkstemp(
            prefix=".env.", suffix=".tmp", dir=path.parent
        )
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as env_file:
            env_file.writelines(updated_lines)
            env_file.flush()
            os.fsync(env_file.fileno())
        if os.name != "nt":
            os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, path)
    except OSError as error:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass
        raise SetupError("Не удалось обновить настройки в корневом .env.") from error


def _read_env_values(path: Path) -> tuple[dict[str, str], set[str]]:
    values = {}
    present = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key in present and key in REQUIRED_ENV_VARS + OPTIONAL_ENV_VARS:
            raise SetupError(f"В существующем .env повторяется параметр {key}.")
        present.add(key)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key] = value
    return values, present


def _prepare_env_file(path: Path) -> bool:
    was_existing = path.exists()
    if was_existing:
        try:
            existing_values, present_keys = _read_env_values(path)
        except (OSError, UnicodeError) as error:
            raise SetupError("Не удалось прочитать существующий .env.") from error
    else:
        existing_values, present_keys = {}, set()

    values_to_set = {}
    for key, default in DEFAULT_ENV_VALUES.items():
        existing_value = existing_values.get(key, "")
        if key not in present_keys or not existing_value:
            values_to_set[key] = default

    for key in ("POSTGRES_PASSWORD", "JWT_SECRET_KEY"):
        existing_value = existing_values.get(key, "")
        if key in present_keys and (
            not existing_value or existing_value.startswith("replace_with_")
        ):
            values_to_set[key] = ""
        elif key not in present_keys:
            values_to_set[key] = ""

    admin_email = _prompt_admin_email(existing_values.get("ADMIN_EMAIL", ""))
    omdb_api_key = _prompt_omdb_key(existing_values.get("OMDB_API_KEY", ""))
    for key, value in (("ADMIN_EMAIL", admin_email), ("OMDB_API_KEY", omdb_api_key)):
        if key not in present_keys or existing_values.get(key, "") != value:
            values_to_set[key] = value

    if not values_to_set:
        return False

    if "POSTGRES_PASSWORD" in values_to_set:
        values_to_set["POSTGRES_PASSWORD"] = _ask_database_password()
    if "JWT_SECRET_KEY" in values_to_set:
        values_to_set["JWT_SECRET_KEY"] = secrets.token_urlsafe(48)

    if was_existing:
        _update_existing_env(path, values_to_set)
    else:
        ordered_values = {
            **DEFAULT_ENV_VALUES,
            "POSTGRES_PASSWORD": values_to_set["POSTGRES_PASSWORD"],
            "JWT_SECRET_KEY": values_to_set["JWT_SECRET_KEY"],
            "ADMIN_EMAIL": values_to_set.get("ADMIN_EMAIL", admin_email),
            "OMDB_API_KEY": values_to_set.get("OMDB_API_KEY", omdb_api_key),
        }
        try:
            _write_new_env_file(path, ordered_values)
        except FileExistsError as error:
            raise SetupError(
                "Файл .env появился во время установки; он не был перезаписан."
            ) from error
        except OSError as error:
            raise SetupError("Не удалось безопасно создать корневой .env.") from error
    return True


def _prompt_admin_email(current: str) -> str:
    if current:
        prompt = "Email администратора уже настроен (Enter — оставить без изменений): "
    else:
        prompt = "Email аккаунта администратора (Enter — пропустить): "

    while True:
        value = input(prompt).strip()
        if not value:
            return current
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            return value
        print("Введите корректный email или оставьте поле пустым.")


def _prompt_omdb_key(current: str) -> str:
    if current:
        prompt = "OMDb API key уже настроен (Enter — оставить; ввод скрыт): "
    else:
        prompt = "OMDb API key (необязательно, Enter — пропустить; ввод скрыт): "
    value = getpass.getpass(prompt).strip()
    return value or current


def _ask_database_password() -> str:
    print("Введите пароль PostgreSQL. Ввод пароля не отображается на экране.")
    while True:
        password = getpass.getpass("Придумайте пароль для PostgreSQL (минимум 10 символов): ")
        if len(password) < 10:
            print("Пароль должен содержать не менее 10 символов.")
            continue
        if "\n" in password or "\r" in password:
            print("Пароль не должен содержать символы переноса строки.")
            continue

        confirmation = getpass.getpass("Повторите пароль: ")
        if password != confirmation:
            print("Пароли не совпали, попробуйте ещё раз.")
            continue
        return password


def _run(command: list[str], error_message: str) -> None:
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError as error:
        raise SetupError(error_message) from error
    if result.returncode != 0:
        raise SetupError(error_message)


def _compose_command(*arguments: str) -> list[str]:
    return [
        "docker",
        "compose",
        "--env-file",
        str(ENV_FILE),
        "-f",
        str(COMPOSE_FILE),
        *arguments,
    ]


def _start_docker_desktop() -> None:
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-a", "Docker"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif os.name == "nt":
        subprocess.Popen(
            ["cmd", "/c", "start", "", "Docker Desktop"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def _wait_for_docker(timeout_seconds: int = 120) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            subprocess.run(
                ["docker", "info"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            return
        except (OSError, subprocess.CalledProcessError):
            time.sleep(2)
    raise SetupError("Docker Desktop не запустился за отведённое время.")


def _read_postgres_password() -> str:
    values, _ = _read_env_values(ENV_FILE)
    password = values.get("POSTGRES_PASSWORD", "")
    if not password:
        raise SetupError("Не найден POSTGRES_PASSWORD в корневом .env.")
    if "'" in password or "\\" in password:
        raise SetupError("POSTGRES_PASSWORD не должен содержать символы одинарной кавычки и обратного слеша.")
    return password


def _postgres_password_update_sql(password: str) -> str:
    encoded_password = password.encode("utf-8").hex()
    return (
        "SELECT format('ALTER ROLE postgres WITH PASSWORD %L', "
        f"convert_from(decode('{encoded_password}', 'hex'), 'UTF8'))\n"
        "\\gexec\n"
    )


def _wait_for_database(timeout_seconds: int = 120) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            subprocess.run(
                _compose_command(
                    "exec",
                    "-T",
                    "db",
                    "pg_isready",
                    "-U",
                    "postgres",
                    "-d",
                    "kinoteka",
                ),
                cwd=ROOT,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            return
        except (OSError, subprocess.CalledProcessError):
            time.sleep(2)
    raise SetupError("База данных PostgreSQL не стала доступна.")


def _sync_postgres_password() -> None:
    password = _read_postgres_password()
    result = subprocess.run(
        _compose_command(
            "exec",
            "-T",
            "db",
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            "kinoteka",
        ),
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        input=_postgres_password_update_sql(password),
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise SetupError("Не удалось синхронизировать пароль PostgreSQL.")


def _port_is_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        connection.settimeout(0.5)
        return connection.connect_ex((host, port)) == 0


def _start_frontend() -> None:
    if _port_is_open("127.0.0.1", 5500):
        return

    frontend_dir = ROOT / "src" / "frontend"
    log_path = ROOT / "frontend.log"
    log_file = log_path.open("a", encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, "-m", "http.server", "5500", "--directory", str(frontend_dir)],
        cwd=ROOT,
        stdout=log_file,
        stderr=log_file,
        start_new_session=True,
    )
    (ROOT / "frontend.pid").write_text(str(process.pid), encoding="utf-8")

    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if _port_is_open("127.0.0.1", 5500):
            return
        time.sleep(0.25)
    raise SetupError("Frontend-сервер не запустился.")


def _wait_for_backend(timeout_seconds: int = 120) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urlopen("http://127.0.0.1:8000/db-check", timeout=2) as response:
                if response.status == 200:
                    return
        except Exception:
            pass
        time.sleep(2)
    raise SetupError("Backend не стал доступен по адресу http://127.0.0.1:8000.")


def main() -> int:
    try:
        print("Проверяю подключение к Docker Desktop...", flush=True)
        docker_available = subprocess.run(
            ["docker", "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode == 0
        if not docker_available:
            print("Запускаю Docker Desktop...", flush=True)
            _start_docker_desktop()
            _wait_for_docker()

        env_exists = ENV_FILE.exists()
        print("Проверяю настройки проекта...", flush=True)
        env_changed = _prepare_env_file(ENV_FILE)
        if env_changed and env_exists:
            print("Добавлены недостающие настройки; существующие значения сохранены.")
        elif env_changed:
            print("Создан корневой .env; JWT-секрет сгенерирован.")
        else:
            print("Корневой .env уже настроен; оставляю его без изменений.")

        print("Проверяю Docker Compose...", flush=True)
        _run(
            _compose_command("config", "--quiet"),
            "Не удалось проверить Docker Compose. Проверьте конфигурацию проекта.",
        )
        print("Подготавливаю хранилище базы данных...", flush=True)
        _run(
            ["docker", "volume", "create", "kinoteka_postgres_data"],
            "Не удалось создать Docker Volume для базы данных.",
        )

        print("Запускаю PostgreSQL...", flush=True)
        _run(
            _compose_command("up", "-d", "db"),
            "Не удалось запустить PostgreSQL.",
        )
        _wait_for_database()
        _sync_postgres_password()

        print("Собираю и запускаю backend...", flush=True)
        _run(
            _compose_command("up", "--build", "-d", "backend"),
            "Не удалось собрать или запустить backend.",
        )
        _wait_for_backend()

        print("Запускаю frontend...", flush=True)
        _start_frontend()
    except SetupError as error:
        print(f"Ошибка установки: {error}", file=sys.stderr)
        return 1

    print("Установка и запуск завершены.")
    print("Frontend: http://127.0.0.1:5500")
    print("Backend:  http://127.0.0.1:8000")
    print("Документация API: http://127.0.0.1:8000/docs")
    webbrowser.open("http://127.0.0.1:5500")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
