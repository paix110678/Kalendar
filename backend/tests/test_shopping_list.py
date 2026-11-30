import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import database
from routers import shopping_list
from security import AccountContext


def _actor(db_path):
    return AccountContext(
        id=1,
        family_id="family",
        email="adult@example.invalid",
        display_name="Adult",
        role="adult",
        profile_id=1,
        is_platform_admin=False,
        db_file=db_path,
    )


def test_shopping_items_persist_and_keep_their_order(tmp_path):
    db_path = tmp_path / "shopping-list.sqlite3"
    database.init_db(db_path)
    with database.use_database_file(db_path):
        actor = _actor(db_path)
        milk = shopping_list.create_shopping_item(
            shopping_list.ShoppingListItemPayload(name="Milch", quantity=2, unit="l"),
            actor,
        )
        apples = shopping_list.create_shopping_item(
            shopping_list.ShoppingListItemPayload(name="Äpfel", quantity=4, unit="Stück"),
            actor,
        )

        updated_milk = shopping_list.update_shopping_item_checked(
            milk["id"],
            shopping_list.ShoppingListItemChecked(checked=True),
            actor,
        )

        assert updated_milk["checked"] is True
        assert shopping_list.list_shopping_items(actor) == [updated_milk, apples]

        shopping_list.delete_shopping_item(apples["id"], actor)

        assert shopping_list.list_shopping_items(actor) == [updated_milk]


def test_save_removes_only_selected_items_still_checked(tmp_path):
    db_path = tmp_path / "shopping-save.sqlite3"
    database.init_db(db_path)
    with database.use_database_file(db_path):
        person = _actor(db_path)
        first = shopping_list.create_shopping_item(
            shopping_list.ShoppingListItemPayload(name="Milch", quantity=1, unit="l"), person)
        second = shopping_list.create_shopping_item(
            shopping_list.ShoppingListItemPayload(name="Brot", quantity=1, unit="Stück"), person)
        third = shopping_list.create_shopping_item(
            shopping_list.ShoppingListItemPayload(name="Mehl", quantity=1, unit="kg"), person)
        for item in (first, second, third):
            shopping_list.update_shopping_item_checked(item["id"], shopping_list.ShoppingListItemChecked(checked=True), person)
        shopping_list.update_shopping_item_checked(second["id"], shopping_list.ShoppingListItemChecked(checked=False), person)
        result = shopping_list.save_shopping_list(shopping_list.ShoppingListSave(ids=[first["id"], second["id"]]), person)
        assert result["removed"] == 1
        assert [(item["name"], item["checked"]) for item in result["items"]] == [("Brot", False), ("Mehl", True)]
        assert shopping_list.list_shopping_items(person) == result["items"]


def test_shopping_item_validation_rejects_empty_names_and_nonpositive_quantity():
    with pytest.raises(ValidationError):
        shopping_list.ShoppingListItemPayload(name="   ", quantity=1, unit="Stück")

    with pytest.raises(ValidationError):
        shopping_list.ShoppingListItemPayload(name="Milch", quantity=0, unit="l")


def test_shopping_item_updates_and_deletes_return_not_found_for_unknown_id(tmp_path):
    db_path = tmp_path / "shopping-list-missing.sqlite3"
    database.init_db(db_path)
    with database.use_database_file(db_path):
        actor = _actor(db_path)
        with pytest.raises(HTTPException) as update_error:
            shopping_list.update_shopping_item_checked(
                999,
                shopping_list.ShoppingListItemChecked(checked=True),
                actor,
            )
        assert update_error.value.status_code == 404

        with pytest.raises(HTTPException) as delete_error:
            shopping_list.delete_shopping_item(999, actor)
        assert delete_error.value.status_code == 404
