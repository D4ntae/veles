"""Check a disposable Docker deployment without uploading or building anything."""

import json
import os
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def wait_for_http(url: str, expected_status: int = 200) -> str:
    deadline = time.monotonic() + 60
    while True:
        try:
            with urlopen(url, timeout=3) as response:
                if response.status == expected_status:
                    return response.read().decode()
        except HTTPError as error:
            with error:
                if error.code == expected_status:
                    return error.read().decode()
        except (URLError, TimeoutError, ConnectionError):
            pass
        if time.monotonic() >= deadline:
            raise SystemExit(f"Expected HTTP {expected_status} from {url}")
        time.sleep(1)


def multipart(fields: dict[str, str], files: dict[str, Path]) -> tuple[bytes, str]:
    boundary = f"----veles-smoke-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode(),
                b"\r\n",
            ]
        )
    for name, path in files.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                (
                    f'Content-Disposition: form-data; name="{name}"; '
                    f'filename="{path.name}"\r\n'
                ).encode(),
                b"Content-Type: application/octet-stream\r\n\r\n",
                path.read_bytes(),
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def main() -> None:
    api = os.getenv("VELES_SMOKE_API", "http://127.0.0.1:8000")
    frontend = os.getenv("VELES_SMOKE_FRONTEND", "http://127.0.0.1:1234")
    wait_for_http(f"{api}/api/v1/health", expected_status=401)
    if '<div id="root"></div>' not in wait_for_http(frontend):
        raise SystemExit("The frontend did not serve its application shell")

    login = Request(
        f"{api}/api/v1/auth/login",
        data=json.dumps(
            {"username": "veles", "password": os.environ["VELES_INITIAL_PASSWORD"]}
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(login, timeout=5) as response:
        token = json.load(response)["access_token"]

    def get(path: str) -> dict:
        request = Request(
            f"{api}/api/v1/{path}", headers={"Authorization": f"Bearer {token}"}
        )
        with urlopen(request, timeout=5) as response:
            return json.load(response)

    def authenticated_request(path: str, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {token}"
        return Request(f"{api}/api/v1/{path}", headers=headers, **kwargs)

    if get("auth/me")["username"] != "veles":
        raise SystemExit(
            "The first-run session did not resolve to the bootstrap account"
        )
    if get("health") != {"api": "running", "database": "accessible"}:
        raise SystemExit("The API or its database is not healthy")
    if get("schema")["version"] != 1:
        raise SystemExit("The API returned an incompatible configuration schema")
    if not isinstance(get("presets")["presets"], list):
        raise SystemExit("The frontend cannot load the preset list")

    payload_name = os.getenv("VELES_SMOKE_PAYLOAD")
    if payload_name:
        payload_path = Path(payload_name)
        body, content_type = multipart(
            {"preset": "command-line-tool"}, {"payload": payload_path}
        )
        request = authenticated_request(
            "artifacts",
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        with urlopen(request, timeout=90) as response:
            build_id = json.load(response)["id"]

        deadline = time.monotonic() + 900
        while True:
            status = get(f"artifacts/{build_id}/status")
            if status["status"] in {"succeeded", "failed", "cancelled"}:
                break
            if time.monotonic() >= deadline:
                raise SystemExit(f"Build {build_id} did not finish before the deadline")
            time.sleep(2)
        if status["status"] != "succeeded":
            with urlopen(
                authenticated_request(f"artifacts/{build_id}/log"), timeout=10
            ) as response:
                log = response.read().decode("utf-8", errors="replace")
            raise SystemExit(
                f"Build {build_id} ended as {status['status']}: "
                f"{status['message']}\n{log}"
            )
        with urlopen(
            authenticated_request(f"artifacts/{build_id}/download"), timeout=30
        ) as response:
            artifact = response.read()
        if not artifact:
            raise SystemExit("The successful build returned an empty artifact")
        print(
            "Artifact smoke passed: upload, preflight, queue, native build, status, "
            "and download."
        )

    print("First-run HTTP smoke passed: frontend, sign-in, API, database, and presets.")


if __name__ == "__main__":
    main()
