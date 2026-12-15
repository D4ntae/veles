import asyncio

import pytest


def test_first_start_password(tmp_path, capsys):
    pytest.importorskip("fastapi")
    pytest.importorskip("aiosqlite")
    from deployment.app.auth import bootstrap_user, verify_password
    from deployment.app.database import Database

    async def check():
        passwords = []
        for index, override in enumerate([None, "", "operator-supplied-password"]):
            database = Database(tmp_path / f"{index}.sqlite")
            await database.initialize()
            assert await bootstrap_user(database, "veles", override)
            output = capsys.readouterr().out
            if override:
                assert not output
                password = override
            else:
                prefix = "Initial password for veles: "
                assert output.startswith(prefix)
                password = output.removeprefix(prefix).strip()
                assert len(password) >= 32
                passwords.append(password)
            user = await database.get_user("veles")
            assert verify_password(password, user["password_hash"])
            assert not await bootstrap_user(database, "veles", None)
            assert not capsys.readouterr().out
            assert (await database.get_user("veles"))["password_hash"] == user[
                "password_hash"
            ]
        assert passwords[0] != passwords[1]

    asyncio.run(check())
