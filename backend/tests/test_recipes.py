import asyncio
import io
import sqlite3
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

import database
import ocr
from routers import recipes, shopping_list
from security import AccountContext


def actor(db_path):
    return AccountContext(id=1, family_id="family", email="test@example.invalid", display_name="Test",
                          role="adult", profile_id=None, is_platform_admin=False, db_file=db_path)


def selection(recipe, *indices):
    return recipes.IngredientSelection(items=[
        recipes.SelectedIngredient(index=index, ingredient=recipe["ingredients"][index]) for index in indices
    ])


def test_recipes_and_selected_ingredients_use_shared_family_shopping_list(tmp_path):
    first = tmp_path / "first.sqlite3"
    second = tmp_path / "second.sqlite3"
    database.init_db(first)
    database.init_db(second)
    payload = recipes.RecipePayload(
        title=" Pfannkuchen ", instructions="Verrühren und backen.",
        ingredients=[
            shopping_list.ShoppingListItemPayload(name="Mehl", quantity=200, unit="g"),
            shopping_list.ShoppingListItemPayload(name="Milch", quantity=0.25, unit="l"),
        ],
    )
    with database.use_database_file(first):
        created = recipes.create_recipe(payload, actor(first))
        assert recipes.list_recipes(actor(first)) == [created]
        assert created["title"] == "Pfannkuchen"
        assert recipes.add_ingredients_to_shopping_list(created["id"], selection(created, 1), actor(first)) == {"added": 1}
        items = shopping_list.list_shopping_items(actor(first))
        assert [(item["name"], item["quantity"], item["unit"], item["checked"]) for item in items] == [
            ("Milch", 0.25, "l", False),
        ]
        shopping_list.update_shopping_item_checked(items[0]["id"], shopping_list.ShoppingListItemChecked(checked=True), actor(first))
        assert shopping_list.list_shopping_items(actor(first))[0]["checked"] is True
        updated = recipes.update_recipe(created["id"], recipes.RecipePayload(title="Neu"), actor(first))
        assert recipes.list_recipes(actor(first)) == [updated]
        with pytest.raises(HTTPException) as stale:
            recipes.add_ingredients_to_shopping_list(created["id"], selection(created, 0), actor(first))
        assert stale.value.status_code == 409
        assert len(shopping_list.list_shopping_items(actor(first))) == 1
        recipes.delete_recipe(created["id"], actor(first))
        assert recipes.list_recipes(actor(first)) == []
        assert len(shopping_list.list_shopping_items(actor(first))) == 1
    with database.use_database_file(second):
        assert recipes.list_recipes(actor(second)) == []
        assert shopping_list.list_shopping_items(actor(second)) == []
        with pytest.raises(HTTPException) as missing:
            recipes.delete_recipe(created["id"], actor(second))
        assert missing.value.status_code == 404


def test_transfer_is_atomic_and_rejects_duplicate_indices(tmp_path):
    db_path = tmp_path / "atomic.sqlite3"
    database.init_db(db_path)
    with database.use_database_file(db_path):
        payload = recipes.RecipePayload(title="Rezept", ingredients=[
            shopping_list.ShoppingListItemPayload(name="Mehl", quantity=1, unit="kg"),
            shopping_list.ShoppingListItemPayload(name="Milch", quantity=1, unit="l"),
        ])
        created = recipes.create_recipe(payload, actor(db_path))
        with pytest.raises(ValidationError):
            selection(created, 0, 0)
        conn = database.get_db_connection()
        conn.execute("""CREATE TRIGGER reject_milk BEFORE INSERT ON shopping_list_items
                        WHEN NEW.name = 'Milch' BEGIN SELECT RAISE(ABORT, 'test'); END""")
        conn.commit()
        conn.close()
        with pytest.raises(sqlite3.IntegrityError):
            recipes.add_ingredients_to_shopping_list(created["id"], selection(created, 0, 1), actor(db_path))
        assert shopping_list.list_shopping_items(actor(db_path)) == []


def test_recipe_photo_uses_local_ocr(monkeypatch, tmp_path):
    image = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(image, format="PNG")

    class Request:
        async def stream(self):
            yield image.getvalue()

    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout=b"200 g Mehl")

    monkeypatch.setattr(ocr.subprocess, "run", run)
    assert asyncio.run(recipes.recognize_recipe(Request(), actor(tmp_path / "family.db"))) == {"text": "200 g Mehl"}
    assert calls[0][0] == ["tesseract", "stdin", "stdout", "-l", "deu"]
    assert calls[0][1]["input"] == image.getvalue()


def test_http_validation_does_not_echo_recipe_text(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", Fernet.generate_key().decode())
    import main

    db_path = tmp_path / "http.sqlite3"
    database.init_db(db_path)
    monkeypatch.setattr(main, "load_session", lambda token: (actor(db_path), "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    response = client.post(
        "/api/recipes", headers={"X-CSRF-Token": "test"},
        json={"title": "", "instructions": "Privater Rezepttext", "ingredients": []},
    )
    assert response.status_code == 422
    assert "Privater Rezepttext" not in response.text
    assert "Privater Rezepttext" not in capsys.readouterr().out


def test_http_recipe_transfer_can_be_checked_on_shopping_list(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", Fernet.generate_key().decode())
    import main

    db_path = tmp_path / "http-shopping.sqlite3"
    database.init_db(db_path)
    monkeypatch.setattr(main, "load_session", lambda token: (actor(db_path), "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    headers = {"X-CSRF-Token": "test"}
    ingredient = {"name": "Mehl", "quantity": 0.5, "unit": "kg"}
    response = client.post("/api/recipes", headers=headers, json={
        "title": "Brot", "instructions": "Backen", "ingredients": [ingredient],
    })
    assert response.status_code == 201
    recipe_id = response.json()["id"]
    transferred = client.post(f"/api/recipes/{recipe_id}/shopping-list", headers=headers,
                              json={"items": [{"index": 0, "ingredient": ingredient}]})
    assert transferred.status_code == 201
    items = client.get("/api/shopping-list").json()
    assert len(items) == 1 and items[0]["name"] == "Mehl" and not items[0]["checked"]
    checked = client.put(f"/api/shopping-list/{items[0]['id']}/checked", headers=headers, json={"checked": True})
    assert checked.status_code == 200 and checked.json()["checked"] is True
