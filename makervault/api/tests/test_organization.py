from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from main import app


def _headers(client: TestClient) -> dict[str, str]:
    login = client.post(
        "/login",
        json={"username": "admin", "password": "test-only-password"},
    )
    assert login.status_code == 200
    return {"Origin": "http://testserver", "X-CSRF-Token": login.json()["csrf_token"]}


def _folder(client: TestClient, headers: dict[str, str], name: str, parent_id: str | None = None) -> dict:
    response = client.post(
        "/folders",
        headers=headers,
        json={"name": name, "tags": [], "parent_id": parent_id},
    )
    assert response.status_code == 200
    return response.json()


def _asset(client: TestClient, headers: dict[str, str], filename: str, folder_id: str | None = None) -> dict:
    data = {"folder_id": folder_id} if folder_id else None
    response = client.post(
        "/upload",
        headers=headers,
        data=data,
        files={"file": (filename, b"cube([1, 2, 3]);\n", "text/plain")},
    )
    assert response.status_code == 200
    return response.json()


def test_nested_navigation_pagination_and_search_are_deterministic() -> None:
    with TestClient(app) as client:
        headers = _headers(client)
        root = _folder(client, headers, "Organization Root")
        leaf = _folder(client, headers, "Organization Leaf", root["id"])
        assets = [_asset(client, headers, f"ordered-{index:02d}.scad", leaf["id"]) for index in range(7)]
        try:
            first = client.get(f"/assets?folder_id={leaf['id']}&limit=3&offset=0", headers=headers)
            second = client.get(f"/assets?folder_id={leaf['id']}&limit=3&offset=3", headers=headers)
            exact = client.get("/assets?q=ordered-06&limit=25", headers=headers)

            assert first.status_code == 200
            assert first.headers["x-has-more"] == "true"
            assert first.headers["x-next-offset"] == "3"
            assert [item["name"] for item in first.json()] == ["ordered-00", "ordered-01", "ordered-02"]
            assert [item["name"] for item in second.json()] == ["ordered-03", "ordered-04", "ordered-05"]
            assert [item["id"] for item in exact.json()] == [assets[-1]["id"]]
        finally:
            for asset in assets:
                client.delete(f"/asset/{asset['id']}", headers=headers)
            client.delete(f"/folder/{leaf['id']}", headers=headers)
            client.delete(f"/folder/{root['id']}", headers=headers)


def test_folder_move_preserves_subtree_and_current_metadata_without_scanning_storage(monkeypatch) -> None:
    with TestClient(app) as client:
        headers = _headers(client)
        target = _folder(client, headers, "Veylaxis Projects")
        source = _folder(client, headers, "m27-linker")
        leaf = _folder(client, headers, "parts", source["id"])
        files = [_asset(client, headers, "link.scad", folder["id"]) for folder in (source, leaf)]
        url = f"/folder/{source['id']}"
        try:
            # Another user can edit the folder after a drag starts.
            edited = client.patch(url, headers=headers, json={"name": "M27", "tags": ["FPV"]}).json()
            with monkeypatch.context() as patch:
                def unexpected_scan():
                    raise AssertionError("Reparenting must not traverse model storage")
                patch.setattr("main.reorganize_managed_assets", unexpected_scan)
                move = {"parent_id": target["id"], "expected_parent_id": None}
                response = client.patch(url, headers=headers, json=move)
                assert response.status_code == 200
                assert response.json() == {**edited, "parent_id": target["id"]}
                assert client.patch(url, headers=headers, json=move).status_code == 409
                listed = {row["id"]: row for row in client.get("/folders").json()}
                assert listed[source["id"]] == response.json()
                assert listed[leaf["id"]] == leaf
                for item in files:
                    current, = client.get("/assets", params={"folder_id": item["folder_id"]}).json()
                    assert current["id"] == item["id"]
                    assert current["current_revision_id"] == item["current_revision_id"]
                    assert client.get(current["url"]).content == b"cube([1, 2, 3]);\n"
                back = {"parent_id": None, "expected_parent_id": target["id"]}
                assert client.patch(url, headers=headers, json=back).json() == edited
        finally:
            for item in files:
                client.delete(f"/asset/{item['id']}", headers=headers)
            for folder in (leaf, source, target):
                client.delete(f"/folder/{folder['id']}", headers=headers)


def test_folder_move_rejects_invalid_destinations_and_opposing_moves() -> None:
    with TestClient(app) as client:
        headers = _headers(client)
        a = _folder(client, headers, "A")
        b = _folder(client, headers, "B")
        leaf = _folder(client, headers, "Leaf", a["id"])

        def move(source, dest):
            return client.patch(f"/folder/{source['id']}", headers=headers, json={
                "parent_id": dest, "expected_parent_id": None,
            }).status_code

        try:
            assert move(a, "missing") == move(a, a["id"]) == move(a, leaf["id"]) == 400
            assert client.patch(f"/folder/{a['id']}", headers=headers, json={"parent_id": None}).status_code == 422
            with ThreadPoolExecutor(max_workers=2) as executor:
                moves = [executor.submit(move, a, b["id"]), executor.submit(move, b, a["id"])]
                assert sorted(result.result() for result in moves) == [200, 400]
            parents = {row["id"]: row["parent_id"] for row in client.get("/folders").json()}
            assert (parents[a["id"]], parents[b["id"]]) in [(None, a["id"]), (b["id"], None)]
        finally:
            for folder in (leaf, a, b):
                client.delete(f"/folder/{folder['id']}", headers=headers)


def test_move_conflict_is_409_and_preserves_the_source_asset() -> None:
    with TestClient(app) as client:
        headers = _headers(client)
        source = _folder(client, headers, "Move Source")
        destination = _folder(client, headers, "Move Destination")
        source_asset = _asset(client, headers, "same-name.scad", source["id"])
        destination_asset = _asset(client, headers, "same-name.scad", destination["id"])
        try:
            conflict = client.post(
                f"/asset/{source_asset['id']}/folder",
                headers=headers,
                json={"folder_id": destination["id"]},
            )
            assert conflict.status_code == 409
            assert "already exists" in conflict.json()["detail"]
            source_rows = client.get(f"/assets?folder_id={source['id']}", headers=headers).json()
            assert [row["id"] for row in source_rows] == [source_asset["id"]]
            persisted = source_rows[0]
            assert client.get(persisted["url"], headers=headers).status_code == 200
        finally:
            client.delete(f"/asset/{source_asset['id']}", headers=headers)
            client.delete(f"/asset/{destination_asset['id']}", headers=headers)
            client.delete(f"/folder/{source['id']}", headers=headers)
            client.delete(f"/folder/{destination['id']}", headers=headers)


def test_concurrent_rename_has_one_winner_and_returns_409_for_the_conflict() -> None:
    with TestClient(app) as client:
        headers = _headers(client)
        folder = _folder(client, headers, "Rename Race")
        assets = [
            _asset(client, headers, "race-a.scad", folder["id"]),
            _asset(client, headers, "race-b.scad", folder["id"]),
        ]
        try:
            def rename(asset_id: str):
                return client.post(
                    f"/asset/{asset_id}/meta",
                    headers=headers,
                    json={"name": "Shared Result"},
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(rename, [asset["id"] for asset in assets]))

            assert sorted(response.status_code for response in responses) == [200, 409]
            rows = client.get(f"/assets?folder_id={folder['id']}", headers=headers).json()
            assert sum(row["name"] == "Shared Result" for row in rows) == 1
            assert len({row["name"].casefold() for row in rows}) == 2
            for row in rows:
                assert client.get(row["url"], headers=headers).status_code == 200
        finally:
            for asset in assets:
                client.delete(f"/asset/{asset['id']}", headers=headers)
            client.delete(f"/folder/{folder['id']}", headers=headers)
