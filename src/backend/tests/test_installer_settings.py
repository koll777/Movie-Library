import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("movie_library_installer", ROOT / "install.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


def _configured_env(path: Path) -> None:
    path.write_text(
        "DB_HOST=localhost\n"
        "DB_PORT=5433\n"
        "DB_NAME=kinoteka\n"
        "DB_USER=postgres\n"
        "POSTGRES_PASSWORD='test-db-password'\n"
        "JWT_SECRET_KEY='test-jwt-secret'\n",
        encoding="utf-8",
    )


def test_installer_persists_admin_email_and_optional_omdb_key(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    _configured_env(env_file)
    monkeypatch.setattr("builtins.input", lambda _prompt: "admin@example.com")
    monkeypatch.setattr(installer.getpass, "getpass", lambda _prompt: "omdb-test-key")

    assert installer._prepare_env_file(env_file) is True
    contents = env_file.read_text(encoding="utf-8")
    assert "ADMIN_EMAIL=admin@example.com\n" in contents
    assert "OMDB_API_KEY='omdb-test-key'\n" in contents


def test_installer_creates_env_with_admin_and_skipped_omdb_key(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    monkeypatch.setattr(installer, "_ask_database_password", lambda: "test-db-password")
    monkeypatch.setattr("builtins.input", lambda _prompt: "admin@example.com")
    monkeypatch.setattr(installer.getpass, "getpass", lambda _prompt: "")

    assert installer._prepare_env_file(env_file) is True
    contents = env_file.read_text(encoding="utf-8")
    assert "ADMIN_EMAIL=admin@example.com\n" in contents
    assert "OMDB_API_KEY=\n" in contents
    assert "JWT_SECRET_KEY=" in contents


def test_installer_keeps_existing_optional_settings_on_blank_input(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    _configured_env(env_file)
    with env_file.open("a", encoding="utf-8") as file:
        file.write("ADMIN_EMAIL=admin@example.com\nOMDB_API_KEY='existing-key'\n")
    monkeypatch.setattr("builtins.input", lambda _prompt: "")
    monkeypatch.setattr(installer.getpass, "getpass", lambda _prompt: "")

    assert installer._prepare_env_file(env_file) is False
    contents = env_file.read_text(encoding="utf-8")
    assert "ADMIN_EMAIL=admin@example.com\n" in contents
    assert "OMDB_API_KEY='existing-key'\n" in contents


def test_postgres_password_update_uses_encoded_input_not_sql_interpolation():
    password = "test; DROP DATABASE kinoteka; --"

    statement = installer._postgres_password_update_sql(password)

    assert password not in statement
    assert password.encode("utf-8").hex() in statement
    assert "\\gexec" in statement
