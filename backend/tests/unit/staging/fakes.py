# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""An in-memory catalog for the staging tests."""

import copy

from src.core.staging.catalog import CatalogError

PROJECT = "project"


class FakeCatalog:
    def __init__(self):
        self.items = {}
        self.saved = []
        self.ran = []
        self.sync_calls = []
        self.sync_result = {}
        self.add("folder.project", "Shop", None, laui=PROJECT, account_laui="account")

    def add(self, item_type, name, parent, laui=None, **fields):
        laui = laui or f"{item_type}-{len(self.items)}"
        self.items[laui] = {
            "laui": laui,
            "item_type": item_type,
            "name": name,
            "parent_laui": parent,
            "project_laui": fields.pop("project_laui", PROJECT),
            **fields,
        }
        return laui

    def get(self, laui):
        return copy.deepcopy(self.items[laui])

    def search(self, item_type, include=None, **filters):
        return [
            copy.deepcopy(item)
            for item in self.items.values()
            if (item["item_type"] == item_type or item["item_type"].startswith(f"{item_type}."))
            and all(item.get(key) == value for key, value in filters.items())
        ]

    def child(self, item_type, parent_laui, name):
        found = self.search(item_type, parent_laui=parent_laui, name=name)
        return found[0] if found else None

    def find_task(self, name, project, partition):
        found = self.search("task", name=name, partition=partition)
        return found[0] if found else None

    def find_named(self, item_type, name, project_laui, include=None):
        found = self.search(item_type, name=name)
        if not found:
            raise CatalogError(f"No {item_type} named '{name}' that you can view")
        return found[0]

    def save(self, body):
        body = copy.deepcopy(body)
        self.saved.append(copy.deepcopy(body))
        if body["item_type"] == "task":
            existing = self.find_task(body["name"], None, body["partition"])
        else:
            existing = self.child(body["item_type"], body["parent_laui"], body["name"])
        if existing:
            self.items[existing["laui"]].update(body)
            return existing["laui"]
        parent = body.pop("parent_laui")
        return self.add(body.pop("item_type"), body.pop("name"), parent, **body)

    def ensure(self, body):
        existing = self.child(body["item_type"], body["parent_laui"], body["name"])
        return existing["laui"] if existing else self.save(body)

    def run_sync_action(self, request, timeout=30):
        self.sync_calls.append(request)
        if callable(self.sync_result):
            return copy.deepcopy(self.sync_result(request))
        if isinstance(self.sync_result, Exception):
            raise self.sync_result
        return copy.deepcopy(self.sync_result)

    def run_task(self, laui):
        self.ran.append(laui)
