"""What production needs (Phase 15): the private file store, the settings check, the pooled
database and a host without the search model. The file store is a stand-in."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.cli import check_config, production_problems
from app.config import ConfigError, Settings, load_settings
from app.core.errors import AppError
from app.db.session import create_engine
from app.files.storage import LocalStorage, storage_for
from app.files.supabase import SupabaseStorage
from app.matching.embed import EmbeddingUnavailable, LocalEmbedder, embedder_for
from app.privacy.router import CHUNK_BYTES, in_chunks
from tests.conftest import make_settings

DATABASE = "postgresql+psycopg://nxtrole_app.ref:pw@pooler.example.com:6543/postgres"
PRODUCTION: dict[str, Any] = {
    "app_env": "production",
    "database_pooled": True,
    "public_url": "https://nxtrole.example",
    "app_encryption_key": SecretStr("A" * 43 + "="),
    "storage_backend": "supabase",
    "supabase_url": "https://ref.supabase.co",
    "supabase_secret_key": SecretStr("sb_secret_made_up"),
    "trusted_proxy_count": 1,
    "vapid_public_key": "public",
    "vapid_private_key": SecretStr("private"),
}


def settings(**changes: Any) -> Settings:
    values = PRODUCTION | changes
    return make_settings(
        values.pop("database", f"{DATABASE}?sslmode=require"),
        values.pop("redis", "rediss://default:token@redis.example.com:6379"),
        **values,
    )


class Store:
    """A stand-in for the storage service's HTTP answers."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.requests: list[httpx.Request] = []
        self.fail = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            self.fail -= 1
            return httpx.Response(500)
        path = request.url.path.removeprefix("/storage/v1/object/")
        if path.startswith("upload/sign/"):
            wanted = path.removeprefix("upload/sign/")
            return httpx.Response(200, json={"url": f"/object/upload/sign/{wanted}?token=t"})
        if path.startswith("list/"):
            prefix = json.loads(request.content)["prefix"] + "/"
            names = [k.removeprefix(prefix) for k in self.files if k.startswith(prefix)]
            return httpx.Response(200, json=[{"name": name} for name in names])
        if request.method == "DELETE" and path == "private":
            for each in json.loads(request.content)["prefixes"]:
                self.files.pop(each, None)
            return httpx.Response(200, json=[])
        key = path.removeprefix("private/")
        if request.method == "POST":
            if key in self.files:
                return httpx.Response(400, json={"message": "Asset Already Exists"})
            self.files[key] = request.content
            return httpx.Response(200, json={"Key": key})
        if key not in self.files:
            return httpx.Response(400, json={"message": "Object not found"})
        if request.method == "DELETE":
            del self.files[key]
            return httpx.Response(200, json={"message": "Successfully deleted"})
        return httpx.Response(200, content=self.files[key])


def store(fake: Store, key: str = "sb_secret_made_up") -> SupabaseStorage:
    return SupabaseStorage("https://ref.supabase.co/", key, "private", httpx.MockTransport(fake))


async def test_files_are_written_once_read_and_removed() -> None:
    fake = Store()
    files = store(fake)

    assert await files.create("user/one", b"resume") is True
    assert await files.create("user/one", b"another") is False
    assert await files.read("user/one") == b"resume"
    assert await files.read("user/none") is None
    await files.create("user/two", b"x")
    await files.create("other/three", b"y")
    await files.delete("user/one")
    await files.delete("user/one")
    await files.delete_folder("user")

    assert list(fake.files) == ["other/three"]
    first = fake.requests[0]
    assert first.headers["apikey"] == "sb_secret_made_up"
    assert "authorization" not in first.headers


async def test_an_older_key_is_also_sent_as_a_token() -> None:
    fake = Store()

    await store(fake, "eyJmade.up.key").read("user/none")

    assert fake.requests[0].headers["authorization"] == "Bearer eyJmade.up.key"


async def test_a_browser_gets_a_one_time_upload_address() -> None:
    address = await store(Store()).upload_address("user/new")

    assert address == (
        "https://ref.supabase.co/storage/v1/object/upload/sign/private/user/new?token=t"
    )


async def test_one_failure_is_retried_and_two_are_reported() -> None:
    fake = Store()
    files = store(fake)
    await files.create("user/one", b"resume")
    fake.fail = 1

    assert await files.read("user/one") == b"resume"
    fake.fail = 2
    with pytest.raises(AppError, match="file store"):
        await files.read("user/one")


async def test_the_store_is_chosen_from_the_settings(tmp_path: Path) -> None:
    assert isinstance(storage_for(settings()), SupabaseStorage)
    local = storage_for(settings(storage_backend="local", storage_dir=tmp_path))
    assert isinstance(local, LocalStorage)
    assert await local.upload_address("user/file") is None


def test_the_cloud_store_needs_its_address_and_key(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        f"DATABASE_URL={DATABASE}\nREDIS_URL=redis://localhost\nSTORAGE_BACKEND=supabase\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="SUPABASE_URL"):
        load_settings(env)


def test_good_production_settings_have_no_problems() -> None:
    assert production_problems(settings()) == []


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"database_pooled": False}, "DATABASE_POOLED"),
        ({"redis": "redis://redis.example.com"}, "rediss://"),
        ({"public_url": "http://localhost:3000"}, "PUBLIC_URL"),
        ({"app_encryption_key": None}, "APP_ENCRYPTION_KEY"),
        ({"storage_backend": "local"}, "STORAGE_BACKEND"),
        ({"trusted_proxy_count": 0}, "TRUSTED_PROXY_COUNT"),
        ({"groq_api_key": SecretStr("k")}, "GROQ_ZDR_CONFIRMED_ON"),
        ({"vapid_private_key": None}, "VAPID"),
        ({"log_level": "DEBUG"}, "LOG_LEVEL"),
        ({"database": DATABASE}, "sslmode"),
        ({"database": "postgresql+psycopg://a:b@localhost:5432/x"}, "this computer"),
    ],
)
def test_each_unsafe_setting_is_named_without_its_value(
    changes: dict[str, Any], words: str
) -> None:
    problems = production_problems(settings(**changes))

    assert any(words in problem for problem in problems), problems
    assert "pw@" not in " ".join(problems) and "token" not in " ".join(problems)


async def test_check_config_fails_on_unsafe_production_settings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], no_environment: None
) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "APP_ENV=production\nDATABASE_URL=postgresql+psycopg://a:secretpw@127.0.0.1:1/x\n"
        "REDIS_URL=redis://127.0.0.1:1/0\n",
        encoding="utf-8",
    )

    code = await check_config(env)

    output = capsys.readouterr().out
    assert code == 1
    assert "Production" in output and "DATABASE_URL points to this computer" in output
    assert "secretpw" not in output


def test_a_pooled_database_uses_no_prepared_statements(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "app.db.session.create_async_engine",
        lambda _url, **options: asked.append(options["connect_args"]),
    )

    create_engine(DATABASE)
    create_engine(DATABASE, pooled=True)

    assert "prepare_threshold" not in asked[0]
    assert asked[1]["prepare_threshold"] is None


async def test_without_the_search_model_callers_go_by_words() -> None:
    off = embedder_for(settings(search_by_meaning=False))

    with pytest.raises(EmbeddingUnavailable):
        await off.query("react")
    with pytest.raises(EmbeddingUnavailable):
        await off.passages(["react"])
    assert isinstance(embedder_for(settings()), LocalEmbedder)


def test_a_large_download_is_sent_in_pieces() -> None:
    data = b"x" * (2 * CHUNK_BYTES + 5)

    pieces = list(in_chunks(data))

    assert [len(piece) for piece in pieces] == [CHUNK_BYTES, CHUNK_BYTES, 5]
    assert b"".join(pieces) == data
