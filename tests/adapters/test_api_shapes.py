"""Real APIs' shapes: nested references and wrapped lists."""

import dataclasses
import json
from pathlib import Path

import pytest

from flint.adapters import http
from flint.adapters.config import load_config
from flint.adapters.http import HttpAdapter
from flint.records.lang import parse

TINY = Path(__file__).parent / "fixtures" / "tinyshop"


@pytest.fixture
def adapter_for(monkeypatch):
    def make(answers: dict[str, object]):
        def transport(method, url, headers, data):
            path = "/" + url.split("/", 3)[3]
            if path not in answers:
                return 404, b""
            return 200, json.dumps(answers[path]).encode()
        monkeypatch.setattr(http, "TRANSPORT", transport)
        config = load_config(TINY, base="http://127.0.0.1:1")
        return HttpAdapter(config, parse((TINY / "true.flint").read_text()).schema)
    return make


ORDER = {"id": 1, "status": "paid", "coupon": False, "items": 2}


def test_a_reference_sent_as_an_object_reads_as_its_id(adapter_for):
    a = adapter_for({"/orders/1": {**ORDER, "product": {"id": 7, "name": "lamp"}}})
    assert a.read(("order", 1))["product"] == 7


def test_a_reference_sent_as_a_bare_number_reads_as_itself(adapter_for):
    a = adapter_for({"/orders/1": {**ORDER, "product": 7}})
    assert a.read(("order", 1))["product"] == 7


def test_the_name_id_form_still_wins(adapter_for):
    a = adapter_for({"/orders/1": {**ORDER, "product_id": 7, "product": {"id": 9}}})
    assert a.read(("order", 1))["product"] == 7


def test_a_missing_reference_stays_none(adapter_for):
    a = adapter_for({"/orders/1": {**ORDER, "product": None}})
    assert a.read(("order", 1))["product"] is None


@pytest.mark.parametrize("payload", [
    [{"id": 3}, {"id": 1}],
    {"data": [{"id": 3}, {"id": 1}]},
    {"results": [{"id": 1}, {"id": 3}], "total": 2},
    {"items": [{"id": 3}, {"id": 1}], "page": 1},
    {"data": {"results": [{"id": 3}, {"id": 1}], "total": 2}},  # listmonk
    {"orders": [{"id": 3}, {"id": 1}]},  # the one list in the object
])
def test_lists_wrapped_in_an_object_are_found(adapter_for, payload):
    a = adapter_for({"/orders": payload})
    assert a.list("order") == [1, 3]


def test_an_object_with_two_lists_and_no_known_key_lists_nothing(adapter_for):
    a = adapter_for({"/orders": {"a": [{"id": 1}], "b": [{"id": 2}]}})
    assert a.list("order") == []
