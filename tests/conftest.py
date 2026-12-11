"""Graph falso en memoria (httpx.MockTransport): un sitio, una biblioteca y sus archivos."""

import itertools
import json
from pathlib import Path

import httpx
import pytest

from sharepoint_mcp.config import Config
from sharepoint_mcp.hashing import quickxorhash

SITE = "/v1.0/sites/contoso.sharepoint.com:/sites/Proyectos"
DRIVE = "d1"


class FakeGraph:
    def __init__(self) -> None:
        self.ids = itertools.count(1)
        self.items: dict[str, dict] = {
            "root": {"id": "root", "name": "root", "parent": None, "etag": "1"}
        }
        self.items["root"]["folder"] = True
        self.sessions: dict[str, dict] = {}
        self.requests: list[tuple[str, str]] = []
        self.versions: dict[str, list[bytes]] = {}

    # ---------------------------------------------------------------- modelo

    def children(self, parent_id: str) -> list[dict]:
        return [i for i in self.items.values() if i["parent"] == parent_id]

    def resolve(self, path: str) -> dict | None:
        item = self.items["root"]
        for name in [p for p in path.split("/") if p]:
            match = [c for c in self.children(item["id"]) if c["name"] == name]
            if not match:
                return None
            item = match[0]
        return item

    def path_of(self, item: dict) -> list[str]:
        names = []
        while item["parent"] is not None:
            names.append(item["name"])
            item = self.items[item["parent"]]
        return names[::-1]

    def add(self, parent_id: str, name: str, content: bytes | None = None) -> dict:
        item = {"id": f"i{next(self.ids)}", "name": name, "parent": parent_id, "etag": "1"}
        if content is None:
            item["folder"] = True
        else:
            item["content"] = content
            self.versions[item["id"]] = [content]
        self.items[item["id"]] = item
        return item

    def mkdirs(self, path: str) -> dict:
        item = self.items["root"]
        for name in path.split("/"):
            match = [c for c in self.children(item["id"]) if c["name"] == name]
            item = match[0] if match else self.add(item["id"], name)
        return item

    def put_file(self, path: str, content: bytes) -> dict:
        *folders, name = path.split("/")
        parent = self.mkdirs("/".join(folders)) if folders else self.items["root"]
        return self.add(parent["id"], name, content)

    def json_item(self, item: dict) -> dict:
        parent_path = self.path_of(self.items[item["parent"]]) if item["parent"] else []
        data = {
            "id": item["id"],
            "name": item["name"],
            "eTag": item["etag"],
            "webUrl": f"https://contoso.sharepoint.com/{'/'.join(self.path_of(item))}",
            "parentReference": {
                "driveId": DRIVE,
                "id": item["parent"],
                "path": f"/drives/{DRIVE}/root:" + "".join(f"/{p}" for p in parent_path),
            },
        }
        if item.get("folder"):
            data["folder"] = {"childCount": len(self.children(item["id"]))}
        else:
            data["size"] = len(item["content"])
            data["file"] = {"hashes": {"quickXorHash": quickxorhash(item["content"])}}
        return data

    # ---------------------------------------------------------------- HTTP

    def handler(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        self.requests.append((method, path))
        if request.url.host == "upload.contoso.sharepoint.com":
            return self.upload_chunk(request)
        if path == SITE:
            return httpx.Response(200, json={"id": "site1"})
        if path == "/v1.0/sites/site1/drives":
            return httpx.Response(200, json={"value": [{"id": DRIVE, "name": "Documentos"}]})
        prefix = f"/v1.0/drives/{DRIVE}"
        rest = path.removeprefix(prefix)
        if rest.startswith("/root:/"):
            target, _, suffix = rest.removeprefix("/root:/").partition(":")
            item = self.resolve(target)
            suffix = suffix.lstrip("/")
        elif rest.startswith("/root"):
            item, suffix = self.items["root"], rest.removeprefix("/root").lstrip("/")
        elif rest.startswith("/items/"):
            rest = rest.removeprefix("/items/")
            if ":/" in rest:
                parent_id, _, tail = rest.partition(":/")
                name, _, suffix = tail.partition(":")
                return self.upload(request, parent_id, name, suffix.lstrip("/"))
            item_id, _, suffix = rest.partition("/")
            item = self.items.get(item_id)
        else:
            return httpx.Response(400)
        if item is None:
            return httpx.Response(404, json={"error": {"code": "itemNotFound"}})
        return self.item_op(request, item, suffix)

    def item_op(self, request: httpx.Request, item: dict, suffix: str) -> httpx.Response:
        method = request.method
        if method == "GET" and suffix == "":
            return httpx.Response(200, json=self.json_item(item))
        if method == "GET" and suffix == "children":
            return httpx.Response(
                200, json={"value": [self.json_item(c) for c in self.children(item["id"])]}
            )
        if method == "GET" and suffix == "versions":
            versions = self.versions[item["id"]]
            return httpx.Response(
                200,
                json={
                    "value": [
                        {"id": f"{n}.0", "size": len(c)}
                        for n, c in reversed(list(enumerate(versions, 1)))
                    ]
                },
            )
        if (
            method == "POST"
            and suffix.startswith("versions/")
            and suffix.endswith("/restoreVersion")
        ):
            n = int(suffix.split("/")[1].split(".")[0])
            item["content"] = self.versions[item["id"]][n - 1]
            self.versions[item["id"]].append(item["content"])
            return httpx.Response(204)
        if method == "POST" and suffix == "children":
            body = json.loads(request.content)
            if any(c["name"] == body["name"] for c in self.children(item["id"])):
                return httpx.Response(409, json={"error": {"code": "nameAlreadyExists"}})
            return httpx.Response(201, json=self.json_item(self.add(item["id"], body["name"])))
        if method == "PATCH" and suffix == "":
            body = json.loads(request.content)
            parent = body.get("parentReference", {}).get("id", item["parent"])
            if any(c["name"] == body["name"] for c in self.children(parent) if c is not item):
                return httpx.Response(409, json={"error": {"code": "nameAlreadyExists"}})
            item["name"], item["parent"] = body["name"], parent
            return httpx.Response(200, json=self.json_item(item))
        if method == "DELETE" and suffix == "":
            del self.items[item["id"]]
            return httpx.Response(204)
        return httpx.Response(400)

    def upload(self, request: httpx.Request, parent_id: str, name: str, suffix: str):
        existing = [c for c in self.children(parent_id) if c["name"] == name]
        if suffix == "content":
            conflict = request.url.params.get("@microsoft.graph.conflictBehavior", "fail")
            return self.store(parent_id, name, request.content, conflict, existing)
        if suffix == "createUploadSession":
            conflict = json.loads(request.content)["item"]["@microsoft.graph.conflictBehavior"]
            sid = f"s{next(self.ids)}"
            self.sessions[sid] = {"parent": parent_id, "name": name, "data": b"", "c": conflict}
            url = f"https://upload.contoso.sharepoint.com/{sid}"
            return httpx.Response(200, json={"uploadUrl": url})
        return httpx.Response(400)

    def store(self, parent_id, name, content, conflict, existing):
        if existing and conflict == "fail":
            return httpx.Response(409, json={"error": {"code": "nameAlreadyExists"}})
        if existing:
            item = existing[0]
            item["content"] = content
            self.versions[item["id"]].append(content)
            return httpx.Response(200, json=self.json_item(item))
        return httpx.Response(201, json=self.json_item(self.add(parent_id, name, content)))

    def upload_chunk(self, request: httpx.Request) -> httpx.Response:
        assert "Authorization" not in request.headers  # el token nunca sale de Graph
        session = self.sessions[request.url.path.strip("/")]
        if request.method == "DELETE":
            return httpx.Response(204)
        start, end_total = request.headers["Content-Range"].removeprefix("bytes ").split("-")
        end, total = (int(x) for x in end_total.split("/"))
        assert int(start) == len(session["data"])
        session["data"] += request.content
        if end + 1 < total:
            return httpx.Response(202, json={"nextExpectedRanges": [f"{end + 1}-"]})
        existing = [c for c in self.children(session["parent"]) if c["name"] == session["name"]]
        return self.store(
            session["parent"], session["name"], session["data"], session["c"], existing
        )


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def fake() -> FakeGraph:
    return FakeGraph()


@pytest.fixture
def origen(tmp_path: Path) -> Path:
    path = tmp_path / "origen"
    path.mkdir()
    return path


@pytest.fixture
def config(origen: Path) -> Config:
    return Config.model_validate(
        {
            "sitio": "https://contoso.sharepoint.com/sites/Proyectos",
            "biblioteca": "Documentos",
            "raiz": "Clientes",
            "origenes_locales": [str(origen)],
            "permitir_eliminar": True,
            "convencion": {
                "estructura": [
                    {"nombre": "cliente", "patron": "^[A-Z0-9]{2,10}$"},
                    {"nombre": "proyecto", "patron": r"^\d{4}-[a-z0-9-]+$"},
                    {"nombre": "categoria", "valores": ["Minutas", "Entregables"]},
                ],
                "carpeta_patron": "^[A-Za-z0-9][A-Za-z0-9 _-]*$",
                "archivo_patron": r"^\d{4}-\d{2}-\d{2}_[a-z0-9-]+(_v\d+)?\.[a-z0-9]+$",
                "extensiones": ["pdf", "docx", "bin"],
            },
        }
    )
