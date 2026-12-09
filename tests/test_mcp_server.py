from __future__ import annotations

import ast
import asyncio
import os
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest
import requests
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from taiga.exceptions import TaigaNetworkError, TaigaRestException
from taiga.mcp_server import server
from taiga.mcp_server.auth import ConfigError
from taiga.requestmaker import RequestMaker

_HISTORY_ENTRY = {
    "user": {"pk": 1, "name": "tester"},
    "created_at": "2026-08-20T10:00:00+0000",
    "comment": "hello",
    "comment_html": "<p>hello</p>",
    "delete_comment_date": None,
    "type": 1,
}


# --- _resolve_project_id -----------------------------------------------------------------


def test_resolve_project_id_with_int():
    assert server._resolve_project_id(42) == 42


def test_resolve_project_id_with_numeric_string():
    assert server._resolve_project_id("42") == 42


@patch("taiga.mcp_server.server.get_client")
def test_resolve_project_id_with_slug(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.get_by_slug.return_value = MagicMock(id=7)
    mock_get_client.return_value = mock_client

    assert server._resolve_project_id("my-project") == 7

    mock_client.projects.get_by_slug.assert_called_once_with("my-project")


# --- _resolve_project ---------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_resolve_project_with_int(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock(id=42)
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client

    result = server._resolve_project(42)

    mock_client.projects.get.assert_called_once_with(42)
    assert result is mock_project


@patch("taiga.mcp_server.server.get_client")
def test_resolve_project_with_numeric_string(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock(id=42)
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client

    result = server._resolve_project("42")

    mock_client.projects.get.assert_called_once_with(42)
    assert result is mock_project


@patch("taiga.mcp_server.server.get_client")
def test_resolve_project_with_slug(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock(id=7, slug="my-project")
    mock_client.projects.get_by_slug.return_value = mock_project
    mock_get_client.return_value = mock_client

    result = server._resolve_project("my-project")

    mock_client.projects.get_by_slug.assert_called_once_with("my-project")
    assert result is mock_project


# --- _get_by_ref ----------------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_get_by_ref_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client

    for entity_type, method_name in server._REF_METHOD.items():
        getattr(mock_project, method_name).return_value = {"ref": 45634}

        result = server._get_by_ref(entity_type, 1, 45634)

        getattr(mock_project, method_name).assert_called_once_with(45634)
        assert result == {"ref": 45634}


# --- _paginated ---------------------------------------------------------------------------


def test_paginated_defaults_page_and_page_size():
    assert server._paginated({}) == {"page": 1, "page_size": 100}


def test_paginated_preserves_other_keys():
    assert server._paginated({"project": 1}) == {"project": 1, "page": 1, "page_size": 100}


def test_paginated_does_not_override_explicit_page():
    assert server._paginated({"page": 3}) == {"page": 3, "page_size": 100}


def test_paginated_does_not_override_explicit_page_size():
    assert server._paginated({"page_size": 25}) == {"page": 1, "page_size": 25}


def test_paginated_strips_pagination_override():
    # `pagination=False` is a ListResource.list() kwarg that disables the bound entirely -
    # a caller must not be able to pass it through `filters`.
    assert server._paginated({"pagination": False}) == {"page": 1, "page_size": 100}


def test_paginated_normalizes_falsy_page():
    assert server._paginated({"page": None}) == {"page": 1, "page_size": 100}
    assert server._paginated({"page": 0}) == {"page": 1, "page_size": 100}


def test_paginated_normalizes_falsy_page_size():
    assert server._paginated({"page_size": None}) == {"page": 1, "page_size": 100}
    assert server._paginated({"page_size": 0}) == {"page": 1, "page_size": 100}


# --- whoami / projects / search ----------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_whoami(mock_get_client):
    mock_client = MagicMock()
    mock_client.me.return_value = {"id": 1, "username": "tester"}
    mock_get_client.return_value = mock_client

    assert server.whoami() == {"id": 1, "username": "tester"}


@patch("taiga.mcp_server.server.get_client")
def test_list_projects_without_member(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_projects()

    mock_client.projects.list.assert_called_once_with(page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_list_projects_with_member(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    server.list_projects(member=9, filters={"is_backlog_activated": True})

    mock_client.projects.list.assert_called_once_with(is_backlog_activated=True, member=9, page=1, page_size=100)


@patch("taiga.mcp_server.server.get_client")
def test_list_projects_explicit_pagination_not_overridden(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    server.list_projects(filters={"page": 3, "page_size": 25, "order_by": "-created_date"})

    mock_client.projects.list.assert_called_once_with(page=3, page_size=25, order_by="-created_date")


@patch("taiga.mcp_server.server.get_client")
def test_get_project_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.get.return_value = {"id": 1}
    mock_get_client.return_value = mock_client

    result = server.get_project(1)

    mock_client.projects.get.assert_called_once_with(1)
    assert result == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_get_project_by_slug(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.get_by_slug.return_value = {"id": 1, "slug": "my-project"}
    mock_get_client.return_value = mock_client

    result = server.get_project("my-project")

    mock_client.projects.get_by_slug.assert_called_once_with("my-project")
    assert result == {"id": 1, "slug": "my-project"}


@patch("taiga.mcp_server.server.get_client")
def test_search(mock_get_client):
    mock_client = MagicMock()
    mock_result = MagicMock()
    mock_result.count = 2
    mock_result.user_stories = [{"id": 1}]
    mock_result.tasks = []
    mock_result.issues = []
    mock_result.epics = []
    mock_result.wikipages = [{"id": 2}]
    mock_client.search.return_value = mock_result
    mock_get_client.return_value = mock_client

    result = server.search(1, "keyword")

    mock_client.search.assert_called_once_with(1, "keyword")
    assert result == {
        "count": 2,
        "user_stories": [{"id": 1}],
        "tasks": [],
        "issues": [],
        "epics": [],
        "wikipages": [{"id": 2}],
    }


# --- memberships --------------------------------------------------------------------------


@patch("taiga.mcp_server.server._resolve_project")
def test_list_memberships_no_filters(mock_resolve_project):
    mock_project = MagicMock()
    mock_project.list_memberships.return_value = [{"username": "yakky", "user_email": "i.spalletti@nephila.digital"}]
    mock_resolve_project.return_value = mock_project

    result = server.list_memberships(1)

    mock_project.list_memberships.assert_called_once_with(page=1, page_size=100)
    assert result == [{"username": "yakky", "user_email": "i.spalletti@nephila.digital"}]


@patch("taiga.mcp_server.server._resolve_project")
def test_list_memberships_with_filters(mock_resolve_project):
    mock_project = MagicMock()
    mock_project.list_memberships.return_value = []
    mock_resolve_project.return_value = mock_project

    server.list_memberships(1, filters={"page": 2})

    mock_project.list_memberships.assert_called_once_with(page=2, page_size=100)


# --- add_comment ---------------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_add_comment_routes_every_entity_type(mock_get_client):
    # CommentableResource.add_comment() delegates to update(), which returns the stale
    # pre-comment resource (only `version` is refreshed) - not the new comment. The tool
    # must not serialize that stale resource; it returns an explicit acknowledgement.
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client

    for entity_type, method_name in server._REF_METHOD.items():
        resource = getattr(mock_project, method_name).return_value

        result = server.add_comment(entity_type, 1, 45634, "hello")

        getattr(mock_project, method_name).assert_called_once_with(45634)
        resource.add_comment.assert_called_once_with("hello")
        assert result == {"status": "commented", "ref": "45634", "comment": "hello"}


@patch("taiga.mcp_server.server.get_client")
def test_add_comment_by_id_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    for entity_type, attr in server._ENTITY_ATTR.items():
        resource = getattr(mock_client, attr).get.return_value

        result = server.add_comment_by_id(entity_type, 1, "hello")

        getattr(mock_client, attr).get.assert_called_once_with(1)
        resource.add_comment.assert_called_once_with("hello")
        assert result == {"status": "commented", "id": "1", "comment": "hello"}


# --- get_history -----------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_get_history_resolves_ref_for_non_wiki_types(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    resolved = MagicMock(id=99)
    mock_project.get_userstory_by_ref.return_value = resolved
    mock_client.history.user_story.get.return_value = [_HISTORY_ENTRY]
    mock_get_client.return_value = mock_client

    result = server.get_history("user_story", 45634, 1)

    mock_project.get_userstory_by_ref.assert_called_once_with(45634)
    mock_client.history.user_story.get.assert_called_once_with(99)
    assert result == [_HISTORY_ENTRY]


@patch("taiga.mcp_server.server.get_client")
def test_get_history_routes_every_ref_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client

    for entity_type, method_name in server._REF_METHOD.items():
        resolved = MagicMock(id=1)
        getattr(mock_project, method_name).return_value = resolved
        getattr(mock_client.history, entity_type).get.return_value = []

        result = server.get_history(entity_type, 45634, 1)

        getattr(mock_project, method_name).assert_called_once_with(45634)
        getattr(mock_client.history, entity_type).get.assert_called_once_with(1)
        assert result == []


@patch("taiga.mcp_server.server.get_client")
def test_get_history_wiki_uses_literal_id(mock_get_client):
    mock_client = MagicMock()
    mock_client.history.wiki.get.return_value = [_HISTORY_ENTRY]
    mock_get_client.return_value = mock_client

    result = server.get_history("wiki", 1)

    mock_client.history.wiki.get.assert_called_once_with(1)
    mock_client.projects.get.assert_not_called()
    assert result == [_HISTORY_ENTRY]


def test_get_history_requires_project_for_non_wiki():
    with pytest.raises(ValueError, match="project"):
        server.get_history("issue", 1)


@patch("taiga.mcp_server.server.get_client")
def test_get_history_by_id_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    for entity_type in server._HISTORY_ENTITY_TYPES:
        getattr(mock_client.history, entity_type).get.return_value = []
        result = server.get_history_by_id(entity_type, 1)
        getattr(mock_client.history, entity_type).get.assert_called_once_with(1)
        assert result == []


# --- custom attribute values -------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_get_custom_attributes_values_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client

    for entity_type, method_name in server._REF_METHOD.items():
        resource = getattr(mock_project, method_name).return_value
        resource.get_attributes.return_value = {"attributes_values": {"1": "x"}, "version": 1}

        result = server.get_custom_attributes_values(entity_type, 1, 45634)

        getattr(mock_project, method_name).assert_called_once_with(45634)
        resource.get_attributes.assert_called_once_with()
        assert result == {"attributes_values": {"1": "x"}, "version": 1}


@patch("taiga.mcp_server.server.get_client")
def test_get_custom_attributes_values_by_id_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    for entity_type, attr in server._ENTITY_ATTR.items():
        resource = getattr(mock_client, attr).get.return_value
        resource.get_attributes.return_value = {"attributes_values": {"1": "x"}, "version": 1}

        result = server.get_custom_attributes_values_by_id(entity_type, 1)

        getattr(mock_client, attr).get.assert_called_once_with(1)
        assert result == {"attributes_values": {"1": "x"}, "version": 1}


@patch("taiga.mcp_server.server.get_client")
def test_set_custom_attribute_value_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client

    for entity_type, method_name in server._REF_METHOD.items():
        resource = getattr(mock_project, method_name).return_value
        resource.set_attribute.return_value = {"attributes_values": {"10": "NPH-INT"}, "version": 2}

        result = server.set_custom_attribute_value(entity_type, 1, 45634, 10, "NPH-INT", 1)

        getattr(mock_project, method_name).assert_called_once_with(45634)
        resource.set_attribute.assert_called_once_with(10, "NPH-INT", version=1)
        assert result == {"attributes_values": {"10": "NPH-INT"}, "version": 2}


@patch("taiga.mcp_server.server.get_client")
def test_set_custom_attribute_value_by_id_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    for entity_type, attr in server._ENTITY_ATTR.items():
        resource = getattr(mock_client, attr).get.return_value
        resource.set_attribute.return_value = {"attributes_values": {"10": "NPH-INT"}, "version": 2}

        result = server.set_custom_attribute_value_by_id(entity_type, 1, 10, "NPH-INT", 1)

        getattr(mock_client, attr).get.assert_called_once_with(1)
        resource.set_attribute.assert_called_once_with(10, "NPH-INT", version=1)
        assert result == {"attributes_values": {"10": "NPH-INT"}, "version": 2}


@patch("taiga.mcp_server.server.get_client")
def test_set_custom_attribute_value_version_is_optional(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client
    resource = mock_project.get_task_by_ref.return_value
    resource.set_attribute.return_value = {"attributes_values": {"12": "x"}, "version": 2}

    server.set_custom_attribute_value("task", 1, 9, 12, "x")
    resource.set_attribute.assert_called_once_with(12, "x", version=None)

    resource.set_attribute.reset_mock()
    server.set_custom_attribute_value("task", 1, 9, 12, "x", version=3)
    resource.set_attribute.assert_called_once_with(12, "x", version=3)


@patch("taiga.mcp_server.server.get_client")
def test_set_custom_attribute_value_by_id_version_is_optional(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client
    resource = mock_client.tasks.get.return_value
    resource.set_attribute.return_value = {"attributes_values": {"12": "x"}, "version": 2}

    server.set_custom_attribute_value_by_id("task", 1, 12, "x")

    resource.set_attribute.assert_called_once_with(12, "x", version=None)


def _attribute_factories():
    """One MagicMock factory per entity type; calling a factory returns that type's instance."""
    return {entity_type: MagicMock(name=entity_type) for entity_type in server._ATTRIBUTE_FACTORY}


@patch("taiga.mcp_server.server.get_client")
def test_create_custom_attribute_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client
    factories = _attribute_factories()

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        for entity_type, factory in factories.items():
            factory.return_value.create.return_value = {"id": 7, "name": "Estimation", "project": 42}

            result = server.create_custom_attribute(entity_type, 42, "Estimation")

            factory.assert_called_once_with(mock_client.raw_request)
            assert result["id"] == 7
            assert result["name"] == "Estimation"


@patch("taiga.mcp_server.server.get_client")
def test_create_custom_attribute_sends_description_and_omits_type_by_default(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        server.create_custom_attribute("issue", 42, "Estimation", description="hours")

    factories["issue"].return_value.create.assert_called_once_with(42, "Estimation", description="hours")


@patch("taiga.mcp_server.server.get_client")
def test_create_custom_attribute_sends_type_when_given(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        server.create_custom_attribute("user_story", 42, "Estimation", type="number")

    factories["user_story"].return_value.create.assert_called_once_with(
        42, "Estimation", description="", type="number"
    )


@patch("taiga.mcp_server.server.get_client")
def test_create_custom_attribute_resolves_numeric_string_and_slug(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.get_by_slug.return_value.id = 99
    mock_get_client.return_value = mock_client
    factories = _attribute_factories()

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        server.create_custom_attribute("task", "42", "Estimation")
        server.create_custom_attribute("task", "nephila", "Estimation")

    create = factories["task"].return_value.create
    assert create.call_args_list == [
        call(42, "Estimation", description=""),
        call(99, "Estimation", description=""),
    ]
    mock_client.projects.get_by_slug.assert_called_once_with("nephila")


@patch("taiga.mcp_server.server.get_client")
def test_create_custom_attribute_surfaces_the_real_taiga_error(mock_get_client):
    # A duplicate name is the expected failure here; without the ToolError wrapper the mcp
    # SDK would hide it behind a generic "Error executing tool create_custom_attribute".
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()
    factories["issue"].return_value.create.side_effect = TaigaRestException("url", 400, '{"name": "Duplicated name"}')

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        with pytest.raises(ToolError, match="Duplicated name"):
            server.create_custom_attribute("issue", 42, "Estimation")


def _attribute(project=42, **extra):
    return SimpleNamespace(id=449, name="Estimation", project=project, delete=MagicMock(), **extra)


@patch("taiga.mcp_server.server.get_client")
def test_delete_custom_attribute_routes_every_entity_type(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client
    factories = _attribute_factories()

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        for entity_type, factory in factories.items():
            attribute = _attribute()
            factory.return_value.get.return_value = attribute

            result = server.delete_custom_attribute(entity_type, 42, 449, "Estimation")

            factory.assert_called_once_with(mock_client.raw_request)
            factory.return_value.get.assert_called_once_with(449)
            attribute.delete.assert_called_once_with()
            assert result == {"status": "deleted", "id": "449", "name": "Estimation"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_custom_attribute_refuses_an_attribute_of_another_project(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()
    attribute = _attribute(project=99)
    factories["user_story"].return_value.get.return_value = attribute

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        with pytest.raises(ToolError, match="belongs to project 99"):
            server.delete_custom_attribute("user_story", 42, 449, "Estimation")

    attribute.delete.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_delete_custom_attribute_refuses_a_different_name(mock_get_client):
    # Attribute ids are per entity type, so the same id can name a different attribute
    # on another kind: the caller states which one it means and nothing is deleted otherwise.
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()
    attribute = _attribute()
    attribute.name = "Risk"
    factories["user_story"].return_value.get.return_value = attribute

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        with pytest.raises(ToolError, match="is named 'Risk', not 'Estimation'; not deleted"):
            server.delete_custom_attribute("user_story", 42, 449, "Estimation")

    attribute.delete.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_delete_custom_attribute_name_match_ignores_case_and_padding(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()
    attribute = _attribute()
    factories["issue"].return_value.get.return_value = attribute

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        result = server.delete_custom_attribute("issue", 42, 449, "  estimation ")

    attribute.delete.assert_called_once_with()
    assert result["name"] == "Estimation"


@patch("taiga.mcp_server.server.get_client")
def test_delete_custom_attribute_refuses_an_attribute_with_no_owner(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()
    attribute = SimpleNamespace(id=449, name="Estimation", delete=MagicMock())
    factories["user_story"].return_value.get.return_value = attribute

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        with pytest.raises(ToolError, match="belongs to project None"):
            server.delete_custom_attribute("user_story", 42, 449, "Estimation")

    attribute.delete.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_delete_custom_attribute_falls_back_to_project_id(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()
    attribute = SimpleNamespace(id=449, name="Estimation", project_id=42, delete=MagicMock())
    factories["issue"].return_value.get.return_value = attribute

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        result = server.delete_custom_attribute("issue", 42, 449, "Estimation")

    attribute.delete.assert_called_once_with()
    assert result["status"] == "deleted"


@patch("taiga.mcp_server.server.get_client")
def test_delete_custom_attribute_resolves_a_project_slug(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.get_by_slug.return_value.id = 42
    mock_get_client.return_value = mock_client
    factories = _attribute_factories()
    attribute = _attribute()
    factories["task"].return_value.get.return_value = attribute

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        server.delete_custom_attribute("task", "desktop-gym", 449, "Estimation")

    mock_client.projects.get_by_slug.assert_called_once_with("desktop-gym")
    attribute.delete.assert_called_once_with()


@patch("taiga.mcp_server.server.get_client")
def test_delete_custom_attribute_surfaces_the_real_taiga_error(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()
    factories["epic"].return_value.get.side_effect = TaigaRestException("url", 404, '{"_error_message": "Not found"}')

    with patch.dict(server._ATTRIBUTE_FACTORY, factories):
        with pytest.raises(ToolError, match="Not found"):
            server.delete_custom_attribute("epic", 42, 449, "Estimation")


# --- User stories -----------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_list_user_stories_no_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.user_stories.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_user_stories()

    mock_client.user_stories.list.assert_called_once_with(page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_list_user_stories_with_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.user_stories.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    server.list_user_stories(project=1, filters={"status": 2})

    mock_client.user_stories.list.assert_called_once_with(status=2, project=1, page=1, page_size=100)


@patch("taiga.mcp_server.server.get_client")
def test_get_user_story(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_userstory_by_ref.return_value = {"id": 1, "ref": 45634}
    mock_get_client.return_value = mock_client

    result = server.get_user_story(1, 45634)

    mock_client.projects.get.assert_called_once_with(1)
    mock_project.get_userstory_by_ref.assert_called_once_with(45634)
    assert result == {"id": 1, "ref": 45634}


@patch("taiga.mcp_server.server.get_client")
def test_get_user_story_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_client.user_stories.get.return_value = {"id": 1}
    mock_get_client.return_value = mock_client

    result = server.get_user_story_by_id(1)

    mock_client.user_stories.get.assert_called_once_with(1)
    assert result == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_create_user_story(mock_get_client):
    mock_client = MagicMock()
    mock_client.user_stories.create.return_value = {"id": 1, "subject": "New story"}
    mock_get_client.return_value = mock_client

    result = server.create_user_story(1, "New story", fields={"points": {"1": 2}})

    mock_client.user_stories.create.assert_called_once_with(1, "New story", points={"1": 2})
    assert result == {"id": 1, "subject": "New story"}


@patch("taiga.mcp_server.server.get_client")
def test_update_user_story(mock_get_client):
    # InstanceResource.patch() only refreshes `version` on the local object, not the other
    # fields the server actually applied - the tool must re-fetch before serializing.
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1)
    mock_project.get_userstory_by_ref.return_value = mock_resource
    mock_client.user_stories.get.return_value = {"id": 1, "subject": "Updated"}
    mock_get_client.return_value = mock_client

    result = server.update_user_story(1, 45634, {"subject": "Updated"})

    mock_project.get_userstory_by_ref.assert_called_once_with(45634)
    mock_resource.patch.assert_called_once_with(["subject"], subject="Updated")
    mock_client.user_stories.get.assert_called_once_with(1)
    assert result == {"id": 1, "subject": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_update_user_story_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=1)
    mock_client.user_stories.get.side_effect = [mock_resource, {"id": 1, "subject": "Updated"}]
    mock_get_client.return_value = mock_client

    result = server.update_user_story_by_id(1, {"subject": "Updated"})

    mock_resource.patch.assert_called_once_with(["subject"], subject="Updated")
    mock_client.user_stories.get.assert_has_calls([call(1), call(1)])
    assert result == {"id": 1, "subject": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_update_user_story_surfaces_the_real_patch_failure_message(mock_get_client):
    # A bare exception from resource.patch() (e.g. a stale `version`) would otherwise reach
    # the caller as a generic "Error executing tool update_user_story" with no detail - the
    # mcp SDK replaces any exception that isn't its own ToolError with a fixed message.
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1)
    mock_resource.patch.side_effect = TaigaRestException(
        "url", 400, '{"version": "The version doesn\'t match with the current one"}'
    )
    mock_project.get_userstory_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    with pytest.raises(ToolError, match="version doesn't match"):
        server.update_user_story(1, 45634, {"subject": "Updated", "version": 7})


@patch("taiga.mcp_server.server.get_client")
def test_delete_user_story(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock()
    mock_project.get_userstory_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.delete_user_story(1, 45634)

    mock_project.get_userstory_by_ref.assert_called_once_with(45634)
    mock_resource.delete.assert_called_once_with()
    assert result == {"status": "deleted", "ref": "45634"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_user_story_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    result = server.delete_user_story_by_id(1)

    mock_client.user_stories.delete.assert_called_once_with(1)
    assert result == {"status": "deleted", "id": "1"}


# --- Tasks ------------------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_list_tasks_no_filters(mock_get_client):
    mock_client = MagicMock()
    mock_client.tasks.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_tasks()

    mock_client.tasks.list.assert_called_once_with(page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_list_tasks_with_project_and_user_story(mock_get_client):
    mock_client = MagicMock()
    mock_client.tasks.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    server.list_tasks(project=1, user_story=5)

    mock_client.tasks.list.assert_called_once_with(project=1, user_story=5, page=1, page_size=100)


@patch("taiga.mcp_server.server.get_client")
def test_get_task(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_task_by_ref.return_value = {"id": 1, "ref": 45634}
    mock_get_client.return_value = mock_client

    result = server.get_task(1, 45634)

    mock_project.get_task_by_ref.assert_called_once_with(45634)
    assert result == {"id": 1, "ref": 45634}


@patch("taiga.mcp_server.server.get_client")
def test_get_task_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_client.tasks.get.return_value = {"id": 1}
    mock_get_client.return_value = mock_client

    result = server.get_task_by_id(1)

    mock_client.tasks.get.assert_called_once_with(1)
    assert result == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_create_task(mock_get_client):
    mock_client = MagicMock()
    mock_client.tasks.create.return_value = {"id": 1, "subject": "New task"}
    mock_get_client.return_value = mock_client

    result = server.create_task(1, "New task", 3, fields={"user_story": 2})

    mock_client.tasks.create.assert_called_once_with(1, "New task", 3, user_story=2)
    assert result == {"id": 1, "subject": "New task"}


@patch("taiga.mcp_server.server.get_client")
def test_update_task(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1)
    mock_project.get_task_by_ref.return_value = mock_resource
    mock_client.tasks.get.return_value = {"id": 1, "subject": "Updated"}
    mock_get_client.return_value = mock_client

    result = server.update_task(1, 45634, {"subject": "Updated"})

    mock_project.get_task_by_ref.assert_called_once_with(45634)
    mock_resource.patch.assert_called_once_with(["subject"], subject="Updated")
    mock_client.tasks.get.assert_called_once_with(1)
    assert result == {"id": 1, "subject": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_update_task_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=1)
    mock_client.tasks.get.side_effect = [mock_resource, {"id": 1, "subject": "Updated"}]
    mock_get_client.return_value = mock_client

    result = server.update_task_by_id(1, {"subject": "Updated"})

    mock_resource.patch.assert_called_once_with(["subject"], subject="Updated")
    mock_client.tasks.get.assert_has_calls([call(1), call(1)])
    assert result == {"id": 1, "subject": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_task(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock()
    mock_project.get_task_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.delete_task(1, 45634)

    mock_project.get_task_by_ref.assert_called_once_with(45634)
    mock_resource.delete.assert_called_once_with()
    assert result == {"status": "deleted", "ref": "45634"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_task_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    result = server.delete_task_by_id(1)

    mock_client.tasks.delete.assert_called_once_with(1)
    assert result == {"status": "deleted", "id": "1"}


# --- Issues -----------------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_list_issues_no_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.issues.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_issues()

    mock_client.issues.list.assert_called_once_with(page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_list_issues_with_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.issues.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    server.list_issues(project=1)

    mock_client.issues.list.assert_called_once_with(project=1, page=1, page_size=100)


@patch("taiga.mcp_server.server.get_client")
def test_list_issues_explicit_pagination_not_overridden(mock_get_client):
    mock_client = MagicMock()
    mock_client.issues.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    server.list_issues(project=1, filters={"page": 1, "page_size": 2, "order_by": "-created_date"})

    mock_client.issues.list.assert_called_once_with(project=1, page=1, page_size=2, order_by="-created_date")


@patch("taiga.mcp_server.server.get_client")
def test_get_issue(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_issue_by_ref.return_value = {"id": 1, "ref": 45634}
    mock_get_client.return_value = mock_client

    result = server.get_issue(1, 45634)

    mock_project.get_issue_by_ref.assert_called_once_with(45634)
    assert result == {"id": 1, "ref": 45634}


@patch("taiga.mcp_server.server.get_client")
def test_get_issue_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_client.issues.get.return_value = {"id": 1}
    mock_get_client.return_value = mock_client

    result = server.get_issue_by_id(1)

    mock_client.issues.get.assert_called_once_with(1)
    assert result == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_create_issue(mock_get_client):
    mock_client = MagicMock()
    mock_client.issues.create.return_value = {"id": 1, "subject": "New issue"}
    mock_get_client.return_value = mock_client

    result = server.create_issue(1, "New issue", 2, 3, 4, 5, fields={"description": "oops"})

    mock_client.issues.create.assert_called_once_with(1, "New issue", 2, 3, 4, 5, description="oops")
    assert result == {"id": 1, "subject": "New issue"}


@patch("taiga.mcp_server.server.get_client")
def test_update_issue(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1)
    mock_project.get_issue_by_ref.return_value = mock_resource
    mock_client.issues.get.return_value = {"id": 1, "subject": "Updated"}
    mock_get_client.return_value = mock_client

    result = server.update_issue(1, 45634, {"subject": "Updated"})

    mock_project.get_issue_by_ref.assert_called_once_with(45634)
    mock_resource.patch.assert_called_once_with(["subject"], subject="Updated")
    mock_client.issues.get.assert_called_once_with(1)
    assert result == {"id": 1, "subject": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_update_issue_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=1)
    mock_client.issues.get.side_effect = [mock_resource, {"id": 1, "subject": "Updated"}]
    mock_get_client.return_value = mock_client

    result = server.update_issue_by_id(1, {"subject": "Updated"})

    mock_resource.patch.assert_called_once_with(["subject"], subject="Updated")
    mock_client.issues.get.assert_has_calls([call(1), call(1)])
    assert result == {"id": 1, "subject": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_issue(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock()
    mock_project.get_issue_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.delete_issue(1, 45634)

    mock_project.get_issue_by_ref.assert_called_once_with(45634)
    mock_resource.delete.assert_called_once_with()
    assert result == {"status": "deleted", "ref": "45634"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_issue_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    result = server.delete_issue_by_id(1)

    mock_client.issues.delete.assert_called_once_with(1)
    assert result == {"status": "deleted", "id": "1"}


# --- Epics ------------------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_list_epics_no_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.epics.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_epics()

    mock_client.epics.list.assert_called_once_with(page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_list_epics_with_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.epics.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    server.list_epics(project=1)

    mock_client.epics.list.assert_called_once_with(project=1, page=1, page_size=100)


@patch("taiga.mcp_server.server.get_client")
def test_get_epic(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_epic_by_ref.return_value = {"id": 1, "ref": 45634}
    mock_get_client.return_value = mock_client

    result = server.get_epic(1, 45634)

    mock_project.get_epic_by_ref.assert_called_once_with(45634)
    assert result == {"id": 1, "ref": 45634}


@patch("taiga.mcp_server.server.get_client")
def test_get_epic_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_client.epics.get.return_value = {"id": 1}
    mock_get_client.return_value = mock_client

    result = server.get_epic_by_id(1)

    mock_client.epics.get.assert_called_once_with(1)
    assert result == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_create_epic(mock_get_client):
    mock_client = MagicMock()
    mock_client.epics.create.return_value = {"id": 1, "subject": "New epic"}
    mock_get_client.return_value = mock_client

    result = server.create_epic(1, "New epic")

    mock_client.epics.create.assert_called_once_with(1, "New epic")
    assert result == {"id": 1, "subject": "New epic"}


@patch("taiga.mcp_server.server.get_client")
def test_update_epic(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1)
    mock_project.get_epic_by_ref.return_value = mock_resource
    mock_client.epics.get.return_value = {"id": 1, "subject": "Updated"}
    mock_get_client.return_value = mock_client

    result = server.update_epic(1, 45634, {"subject": "Updated"})

    mock_project.get_epic_by_ref.assert_called_once_with(45634)
    mock_resource.patch.assert_called_once_with(["subject"], subject="Updated")
    mock_client.epics.get.assert_called_once_with(1)
    assert result == {"id": 1, "subject": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_update_epic_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=1)
    mock_client.epics.get.side_effect = [mock_resource, {"id": 1, "subject": "Updated"}]
    mock_get_client.return_value = mock_client

    result = server.update_epic_by_id(1, {"subject": "Updated"})

    mock_resource.patch.assert_called_once_with(["subject"], subject="Updated")
    mock_client.epics.get.assert_has_calls([call(1), call(1)])
    assert result == {"id": 1, "subject": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_epic(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock()
    mock_project.get_epic_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.delete_epic(1, 45634)

    mock_project.get_epic_by_ref.assert_called_once_with(45634)
    mock_resource.delete.assert_called_once_with()
    assert result == {"status": "deleted", "ref": "45634"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_epic_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    result = server.delete_epic_by_id(1)

    mock_client.epics.delete.assert_called_once_with(1)
    assert result == {"status": "deleted", "id": "1"}


# --- epic/user-story linking -----------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_link_epic_user_story(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_epic = MagicMock(id=1)
    mock_us = MagicMock(id=10)
    mock_project.get_epic_by_ref.return_value = mock_epic
    mock_project.get_userstory_by_ref.return_value = mock_us
    mock_epic.add_related_user_story.return_value = {"id": 5, "epic": 1, "user_story": 10}
    mock_get_client.return_value = mock_client

    result = server.link_epic_user_story(1, 42, 45634)

    mock_project.get_epic_by_ref.assert_called_once_with(42)
    mock_project.get_userstory_by_ref.assert_called_once_with(45634)
    mock_epic.add_related_user_story.assert_called_once_with(10)
    assert result == {"id": 5, "epic": 1, "user_story": 10}


@patch("taiga.mcp_server.server.get_client")
def test_link_epic_user_story_by_id(mock_get_client):
    mock_client = MagicMock()
    mock_epic = MagicMock()
    mock_client.epics.get.return_value = mock_epic
    mock_epic.add_related_user_story.return_value = {"id": 5, "epic": 1, "user_story": 10}
    mock_get_client.return_value = mock_client

    result = server.link_epic_user_story_by_id(1, 10)

    mock_client.epics.get.assert_called_once_with(1)
    mock_epic.add_related_user_story.assert_called_once_with(10)
    assert result == {"id": 5, "epic": 1, "user_story": 10}


# --- Milestones ------------------------------------------------------------------------


def test_strip_user_stories_removes_key_from_dict():
    assert server._strip_user_stories({"id": 1, "user_stories": [{"id": 10}]}) == {"id": 1}


def test_strip_user_stories_removes_key_from_each_item_in_list():
    data = [{"id": 1, "user_stories": []}, {"id": 2, "user_stories": [{"id": 10}]}]
    assert server._strip_user_stories(data) == [{"id": 1}, {"id": 2}]


def test_strip_user_stories_no_op_when_key_absent():
    assert server._strip_user_stories({"id": 1}) == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_list_milestones_no_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_milestones()

    mock_client.milestones.list.assert_called_once_with(page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_list_milestones_with_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_milestones(1, filters={"closed": False})

    mock_client.milestones.list.assert_called_once_with(closed=False, project=1, page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_list_milestones_includes_user_stories_by_default(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.list.return_value = [{"id": 1, "user_stories": [{"id": 10}]}]
    mock_get_client.return_value = mock_client

    result = server.list_milestones()

    assert result == [{"id": 1, "user_stories": [{"id": 10}]}]


@patch("taiga.mcp_server.server.get_client")
def test_list_milestones_excludes_user_stories_when_disabled(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.list.return_value = [{"id": 1, "user_stories": [{"id": 10}]}]
    mock_get_client.return_value = mock_client

    result = server.list_milestones(include_user_stories=False)

    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_get_milestone(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.get.return_value = {"id": 1}
    mock_get_client.return_value = mock_client

    result = server.get_milestone(1)

    mock_client.milestones.get.assert_called_once_with(1)
    assert result == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_get_milestone_includes_user_stories_by_default(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.get.return_value = {"id": 1, "user_stories": [{"id": 10}]}
    mock_get_client.return_value = mock_client

    result = server.get_milestone(1)

    assert result == {"id": 1, "user_stories": [{"id": 10}]}


@patch("taiga.mcp_server.server.get_client")
def test_get_milestone_excludes_user_stories_when_disabled(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.get.return_value = {"id": 1, "user_stories": [{"id": 10}]}
    mock_get_client.return_value = mock_client

    result = server.get_milestone(1, include_user_stories=False)

    assert result == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_create_milestone(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.create.return_value = {"id": 1, "name": "Sprint 1"}
    mock_get_client.return_value = mock_client

    result = server.create_milestone(1, "Sprint 1", "2026-01-01", "2026-01-15")

    mock_client.milestones.create.assert_called_once_with(1, "Sprint 1", "2026-01-01", "2026-01-15")
    assert result == {"id": 1, "name": "Sprint 1"}


@patch("taiga.mcp_server.server.get_client")
def test_delete_milestone(mock_get_client):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client

    result = server.delete_milestone(1)

    mock_client.milestones.delete.assert_called_once_with(1)
    assert result == {"status": "deleted", "id": "1"}


# --- Wiki pages ------------------------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_list_wiki_pages_no_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.wikipages.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_wiki_pages()

    mock_client.wikipages.list.assert_called_once_with(page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_list_wiki_pages_with_project(mock_get_client):
    mock_client = MagicMock()
    mock_client.wikipages.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_wiki_pages(1, filters={"slug": "home"})

    mock_client.wikipages.list.assert_called_once_with(slug="home", project=1, page=1, page_size=100)
    assert result == [{"id": 1}]


@patch("taiga.mcp_server.server.get_client")
def test_get_wiki_page(mock_get_client):
    mock_client = MagicMock()
    mock_client.wikipages.get.return_value = {"id": 1}
    mock_get_client.return_value = mock_client

    result = server.get_wiki_page(1)

    mock_client.wikipages.get.assert_called_once_with(1)
    assert result == {"id": 1}


@patch("taiga.mcp_server.server.get_client")
def test_create_wiki_page(mock_get_client):
    mock_client = MagicMock()
    mock_client.wikipages.create.return_value = {"id": 1, "slug": "home"}
    mock_get_client.return_value = mock_client

    result = server.create_wiki_page(1, "home", "Welcome")

    mock_client.wikipages.create.assert_called_once_with(1, "home", "Welcome")
    assert result == {"id": 1, "slug": "home"}


@patch("taiga.mcp_server.server.get_client")
def test_update_wiki_page(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=1)
    mock_client.wikipages.get.side_effect = [mock_resource, {"id": 1, "content": "Updated"}]
    mock_get_client.return_value = mock_client

    result = server.update_wiki_page(1, {"content": "Updated"})

    mock_client.wikipages.get.assert_has_calls([call(1), call(1)])
    mock_resource.patch.assert_called_once_with(["content"], content="Updated")
    assert result == {"id": 1, "content": "Updated"}


@patch("taiga.mcp_server.server.get_client")
def test_update_wiki_page_minimal_has_no_ref_key(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(spec=["id", "version", "patch"], id=6, version=2)
    mock_client.wikipages.get.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.update_wiki_page(6, {"content": "Updated"}, return_representation="minimal")

    assert result == {"id": 6, "version": 2, "content": "Updated"}
    assert "ref" not in result
    mock_resource.patch.assert_called_once_with(["content", "version"], content="Updated", version=2)


@patch("taiga.mcp_server.server.get_client")
def test_get_project_payload_compact_strips_logo(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.get.return_value = {
        "id": 1,
        "owner_extra_info": {"id": 9, "full_name_display": "Alice", "logo_small_url": "https://x/a.png"},
    }
    mock_get_client.return_value = mock_client

    result = server.get_project(1, payload="compact")

    assert result == {"id": 1, "owner_extra_info": {"id": 9, "full_name_display": "Alice"}}


@patch("taiga.mcp_server.server.get_client")
def test_list_memberships_fields(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_client.projects.get_by_slug.return_value = mock_project
    mock_project.list_memberships.return_value = [
        {"user": 10, "full_name": "Alice", "photo": "https://example.com/a.png"}
    ]
    mock_get_client.return_value = mock_client

    result = server.list_memberships(1, fields=["user", "full_name"])

    assert result == [{"user": 10, "full_name": "Alice"}]


@patch("taiga.mcp_server.server.get_client")
def test_list_memberships_payload_minimal_falls_back_to_compact(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_client.projects.get_by_slug.return_value = mock_project
    mock_project.list_memberships.return_value = [
        {"id": 1, "owner_extra_info": {"id": 9, "full_name_display": "Alice", "photo": "x"}}
    ]
    mock_get_client.return_value = mock_client

    result = server.list_memberships(1, payload="minimal")

    assert result == [{"id": 1, "owner_extra_info": {"id": 9, "full_name_display": "Alice"}}]


@patch("taiga.mcp_server.server.get_client")
def test_list_user_stories_payload_minimal_uses_measured_field_set(mock_get_client):
    mock_client = MagicMock()
    mock_client.user_stories.list.return_value = [
        {
            "id": 1,
            "ref": 42,
            "subject": "hello",
            "version": 3,
            "milestone": 7,
            "milestone_name": "Sprint 1",
            "status": 2,
            "status_extra_info": {"id": 2, "name": "Done", "is_closed": True},
            "is_closed": True,
            "finish_date": None,
            "is_blocked": False,
            "assigned_to_extra_info": {"id": 5, "full_name_display": "Bob", "photo": "x"},
            "assigned_users": [10, 11],
            "epics": [{"ref": 10, "subject": "Epic A"}],
            "owner_extra_info": {"id": 9, "full_name_display": "Alice", "photo": "y"},
        }
    ]
    mock_get_client.return_value = mock_client

    result = server.list_user_stories(payload="minimal")

    assert result == [
        {
            "id": 1,
            "ref": 42,
            "subject": "hello",
            "version": 3,
            "milestone": 7,
            "milestone_name": "Sprint 1",
            "status_extra_info": {"name": "Done", "is_closed": True},
            "is_closed": True,
            "finish_date": None,
            "is_blocked": False,
            "assigned_to_extra_info": {"full_name_display": "Bob"},
            "assigned_users": [10, 11],
            "epics": [{"ref": 10}],
        }
    ]


@patch("taiga.mcp_server.server.get_client")
def test_get_user_story_expand_adds_full_block_back(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_userstory_by_ref.return_value = {
        "id": 1,
        "ref": 45634,
        "subject": "hello",
        "version": 1,
        "milestone": None,
        "milestone_name": None,
        "status": 2,
        "status_extra_info": {"id": 2, "name": "Done", "is_closed": True},
        "is_closed": True,
        "finish_date": None,
        "is_blocked": False,
        "assigned_to_extra_info": {"id": 5, "full_name_display": "Bob", "photo": "x"},
        "epics": [],
    }
    mock_get_client.return_value = mock_client

    result = server.get_user_story(1, 45634, payload="minimal", expand=["assigned_to_extra_info"])

    # expand adds back every field of the block ("id" here, absent from MINIMAL_FIELDS),
    # but the block still goes through the same strip pass as the rest of the response -
    # "photo" is gone even though it was requested to be expanded (M6).
    assert result["assigned_to_extra_info"] == {"id": 5, "full_name_display": "Bob"}


@patch("taiga.mcp_server.server.get_client")
def test_list_tasks_payload_minimal_falls_back_to_compact(mock_get_client):
    mock_client = MagicMock()
    mock_client.tasks.list.return_value = [
        {"id": 1, "subject": "hello", "owner_extra_info": {"id": 9, "full_name_display": "Alice", "photo": "x"}}
    ]
    mock_get_client.return_value = mock_client

    result = server.list_tasks(payload="minimal")

    assert result == [{"id": 1, "subject": "hello", "owner_extra_info": {"id": 9, "full_name_display": "Alice"}}]


@patch("taiga.mcp_server.server.get_client")
def test_get_issue_payload_minimal_uses_measured_field_set(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_issue_by_ref.return_value = {
        "id": 1,
        "ref": 45634,
        "subject": "hello",
        "version": 1,
        "milestone": None,
        "milestone_name": None,
        "status": 2,
        "status_extra_info": {"id": 2, "name": "Done", "is_closed": True},
        "is_closed": True,
        "finish_date": None,
        "is_blocked": False,
        "assigned_to_extra_info": {"id": 5, "full_name_display": "Bob", "photo": "x"},
        "epics": [],
    }
    mock_get_client.return_value = mock_client

    result = server.get_issue(1, 45634, payload="minimal")

    assert result == {
        "id": 1,
        "ref": 45634,
        "subject": "hello",
        "version": 1,
        "milestone": None,
        "milestone_name": None,
        "status_extra_info": {"name": "Done", "is_closed": True},
        "is_closed": True,
        "finish_date": None,
        "is_blocked": False,
        "assigned_to_extra_info": {"full_name_display": "Bob"},
        "epics": [],
    }


@patch("taiga.mcp_server.server.get_client")
def test_list_epics_payload_minimal_uses_measured_field_set(mock_get_client):
    mock_client = MagicMock()
    mock_client.epics.list.return_value = [
        {
            "id": 1,
            "ref": 7,
            "subject": "hello",
            "project": 5,
            "status_extra_info": {"id": 2, "name": "Done", "is_closed": True},
            "owner_extra_info": {"id": 9, "full_name_display": "Alice", "photo": "x"},
        }
    ]
    mock_get_client.return_value = mock_client

    result = server.list_epics(payload="minimal")

    assert result == [{"id": 1, "ref": 7, "subject": "hello", "status_extra_info": {"name": "Done"}, "project": 5}]


@patch("taiga.mcp_server.server.get_client")
def test_list_milestones_include_user_stories_false_and_payload_compact_combine(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.list.return_value = [
        {
            "id": 1,
            "name": "Sprint 1",
            "user_stories": [{"id": 10}],
            "project_extra_info": {"id": 5, "name": "Demo", "logo_small_url": "https://x/logo.png"},
        }
    ]
    mock_get_client.return_value = mock_client

    result = server.list_milestones(include_user_stories=False, payload="compact")

    assert result == [{"id": 1, "name": "Sprint 1", "project_extra_info": {"id": 5, "name": "Demo"}}]


@patch("taiga.mcp_server.server.get_client")
def test_get_milestone_payload_minimal_uses_measured_field_set(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.get.return_value = {
        "id": 1,
        "name": "Sprint 1",
        "slug": "sprint-1",
        "project": 5,
        "estimated_start": "2026-09-01",
        "estimated_finish": "2026-09-14",
        "closed": False,
        "user_stories": [{"id": 10}],
        "project_extra_info": {"id": 5, "name": "Demo", "slug": "demo", "logo_small_url": "https://x/logo.png"},
    }
    mock_get_client.return_value = mock_client

    result = server.get_milestone(1, payload="minimal")

    assert result == {
        "id": 1,
        "name": "Sprint 1",
        "slug": "sprint-1",
        "project": 5,
        "project_extra_info": {"name": "Demo", "slug": "demo"},
        "estimated_start": "2026-09-01",
        "estimated_finish": "2026-09-14",
        "closed": False,
    }


@patch("taiga.mcp_server.server.get_client")
def test_list_wiki_pages_default_unchanged(mock_get_client):
    mock_client = MagicMock()
    mock_client.wikipages.list.return_value = [{"id": 1, "slug": "home", "content": "hello"}]
    mock_get_client.return_value = mock_client

    result = server.list_wiki_pages()

    assert result == [{"id": 1, "slug": "home", "content": "hello"}]


@patch("taiga.mcp_server.server.get_client")
def test_get_wiki_page_strip_media_true(mock_get_client):
    mock_client = MagicMock()
    mock_client.wikipages.get.return_value = {
        "id": 1,
        "slug": "home",
        "owner_extra_info": {"id": 9, "full_name_display": "Alice", "photo": "x"},
    }
    mock_get_client.return_value = mock_client

    result = server.get_wiki_page(1, strip_media=True)

    assert result == {"id": 1, "slug": "home", "owner_extra_info": {"id": 9, "full_name_display": "Alice"}}


# --- _resolve_assigned_users -----------------------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_resolve_assigned_users_attaches_names_from_project_memberships(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.list_memberships.return_value = [
        {"user": 10, "full_name": "Alice"},
        {"user": 11, "full_name": "Bob"},
    ]
    mock_get_client.return_value = mock_client

    data = [{"id": 1, "project": 5, "assigned_users": [10, 11]}]

    result = server._resolve_assigned_users(data)

    assert result[0]["assigned_users_extra_info"] == [
        {"id": 10, "full_name_display": "Alice"},
        {"id": 11, "full_name_display": "Bob"},
    ]
    mock_client.projects.get.assert_called_once_with(5)
    mock_project.list_memberships.assert_called_once_with(page=1, page_size=100)


@patch("taiga.mcp_server.server.get_client")
def test_resolve_assigned_users_fetches_memberships_once_per_distinct_project(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.list_memberships.return_value = [{"user": 10, "full_name": "Alice"}]
    mock_get_client.return_value = mock_client

    data = [
        {"id": 1, "project": 5, "assigned_users": [10]},
        {"id": 2, "project": 5, "assigned_users": [10]},
    ]

    server._resolve_assigned_users(data)

    mock_client.projects.get.assert_called_once_with(5)


@patch("taiga.mcp_server.server.get_client")
def test_resolve_assigned_users_unmatched_id_gets_none_name(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.list_memberships.return_value = [{"user": 10, "full_name": "Alice"}]
    mock_get_client.return_value = mock_client

    data = {"id": 1, "project": 5, "assigned_users": [10, 99]}

    result = server._resolve_assigned_users(data)

    assert result["assigned_users_extra_info"] == [
        {"id": 10, "full_name_display": "Alice"},
        {"id": 99, "full_name_display": None},
    ]


def test_resolve_assigned_users_no_op_when_assigned_users_absent():
    data = {"id": 1, "project": 5}

    result = server._resolve_assigned_users(data)

    assert "assigned_users_extra_info" not in result


def test_resolve_assigned_users_no_op_when_assigned_users_empty():
    data = {"id": 1, "project": 5, "assigned_users": []}

    result = server._resolve_assigned_users(data)

    assert "assigned_users_extra_info" not in result


@patch("taiga.mcp_server.server.get_client")
def test_list_user_stories_resolve_assigned_users(mock_get_client):
    mock_client = MagicMock()
    mock_client.user_stories.list.return_value = [{"id": 1, "project": 5, "assigned_users": [10]}]
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.list_memberships.return_value = [{"user": 10, "full_name": "Alice"}]
    mock_get_client.return_value = mock_client

    result = server.list_user_stories(resolve_assigned_users=True)

    assert result == [
        {
            "id": 1,
            "project": 5,
            "assigned_users": [10],
            "assigned_users_extra_info": [{"id": 10, "full_name_display": "Alice"}],
        }
    ]


@patch("taiga.mcp_server.server.get_client")
def test_list_user_stories_resolve_assigned_users_defaults_false(mock_get_client):
    mock_client = MagicMock()
    mock_client.user_stories.list.return_value = [{"id": 1, "project": 5, "assigned_users": [10]}]
    mock_get_client.return_value = mock_client

    result = server.list_user_stories()

    assert "assigned_users_extra_info" not in result[0]
    mock_client.projects.get.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_list_user_stories_resolve_assigned_users_survives_payload_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_client.user_stories.list.return_value = [{"id": 1, "project": 5, "assigned_users": [10]}]
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.list_memberships.return_value = [{"user": 10, "full_name": "Alice"}]
    mock_get_client.return_value = mock_client

    result = server.list_user_stories(resolve_assigned_users=True, payload="minimal")

    assert result[0]["assigned_users_extra_info"] == [{"id": 10, "full_name_display": "Alice"}]


# --- _check_strict_filters --------------------------------------------------------------


def test_check_strict_filters_no_op_when_disabled():
    server._check_strict_filters({"include_user_stories": False}, strict_filters=False)


def test_check_strict_filters_no_op_when_filters_none():
    server._check_strict_filters(None, strict_filters=True)


def test_check_strict_filters_no_op_when_filters_clean():
    server._check_strict_filters({"closed": False, "project": 1}, strict_filters=True)


def test_check_strict_filters_raises_naming_the_trapped_key():
    with pytest.raises(ToolError, match="include_user_stories"):
        server._check_strict_filters({"include_user_stories": False}, strict_filters=True)


@patch("taiga.mcp_server.server.get_client")
def test_list_milestones_strict_filters_false_ignores_trap_key_silently(mock_get_client):
    mock_client = MagicMock()
    mock_client.milestones.list.return_value = [{"id": 1}]
    mock_get_client.return_value = mock_client

    result = server.list_milestones(filters={"include_user_stories": False})

    assert result == [{"id": 1}]


def test_list_milestones_strict_filters_true_raises():
    with pytest.raises(ToolError, match="include_user_stories"):
        server.list_milestones(filters={"include_user_stories": False}, strict_filters=True)


# --- _represent ------------------------------------------------------------------------


def test_represent_minimal_includes_id_ref_version_and_written_fields():
    resource = MagicMock(id=1, version=5, ref=42)

    result = server._represent(resource, {"subject": "Updated"}, "minimal")

    assert result == {"id": 1, "version": 5, "ref": 42, "subject": "Updated"}


def test_represent_minimal_omits_ref_when_resource_has_none():
    resource = MagicMock(spec=["id", "version"], id=1, version=5)

    result = server._represent(resource, {"content": "Updated"}, "minimal")

    assert result == {"id": 1, "version": 5, "content": "Updated"}


def test_represent_minimal_version_from_resource_wins_over_stale_written_version():
    resource = MagicMock(id=1, version=8, ref=42)

    result = server._represent(resource, {"subject": "Updated", "version": 7}, "minimal")

    assert result == {"id": 1, "version": 8, "ref": 42, "subject": "Updated"}


def test_represent_none_includes_only_ok_id_ref_version():
    resource = MagicMock(id=1, version=5, ref=42)

    result = server._represent(resource, {"subject": "Updated"}, "none")

    assert result == {"ok": True, "id": 1, "version": 5, "ref": 42}


def test_represent_none_omits_ref_when_resource_has_none():
    resource = MagicMock(spec=["id", "version"], id=1, version=5)

    result = server._represent(resource, {}, "none")

    assert result == {"ok": True, "id": 1, "version": 5}


@patch("taiga.mcp_server.server.get_client")
def test_create_user_story_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=1, version=1, ref=99)
    mock_client.user_stories.create.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.create_user_story(1, "New story", fields={"points": {"1": 2}}, return_representation="minimal")

    assert result == {"id": 1, "version": 1, "ref": 99, "points": {"1": 2}}


@patch("taiga.mcp_server.server.get_client")
def test_update_user_story_minimal_skips_refetch(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1, version=3, ref=45634)
    mock_project.get_userstory_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.update_user_story(1, 45634, {"subject": "Updated"}, return_representation="minimal")

    assert result == {"id": 1, "version": 3, "ref": 45634, "subject": "Updated"}
    mock_resource.patch.assert_called_once_with(["subject", "version"], subject="Updated", version=3)
    mock_client.user_stories.get.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_update_user_story_by_id_none(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=1, version=4, ref=45634)
    mock_client.user_stories.get.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.update_user_story_by_id(1, {"subject": "Updated"}, return_representation="none")

    assert result == {"ok": True, "id": 1, "version": 4, "ref": 45634}
    mock_resource.patch.assert_called_once_with(["subject", "version"], subject="Updated", version=4)
    mock_client.user_stories.get.assert_called_once_with(1)


@patch("taiga.mcp_server.server.get_client")
def test_create_task_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=2, version=1, ref=50)
    mock_client.tasks.create.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.create_task(1, "New task", 3, fields={"user_story": 10}, return_representation="minimal")

    assert result == {"id": 2, "version": 1, "ref": 50, "user_story": 10}


@patch("taiga.mcp_server.server.get_client")
def test_update_issue_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=3, version=2, ref=60)
    mock_project.get_issue_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.update_issue(1, 60, {"status": 5}, return_representation="minimal")

    assert result == {"id": 3, "version": 2, "ref": 60, "status": 5}
    mock_client.issues.get.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_create_epic_return_representation_none(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(id=4, version=1, ref=70)
    mock_client.epics.create.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.create_epic(1, "New epic", return_representation="none")

    assert result == {"ok": True, "id": 4, "version": 1, "ref": 70}


@patch("taiga.mcp_server.server.get_client")
def test_create_milestone_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_resource = MagicMock(spec=["id", "version"])
    mock_resource.id = 5
    mock_resource.version = 1
    mock_client.milestones.create.return_value = mock_resource
    mock_get_client.return_value = mock_client

    result = server.create_milestone(1, "Sprint 1", "2026-09-01", "2026-09-14", return_representation="minimal")

    assert result == {"id": 5, "version": 1}


# --- update_work_items ------------------------------------------------------------------


def test_update_work_items_empty_list():
    assert server.update_work_items(1, []) == []


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_all_success(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_us = MagicMock(id=1)
    mock_task = MagicMock(id=2)
    mock_project.get_userstory_by_ref.return_value = mock_us
    mock_project.get_task_by_ref.return_value = mock_task
    mock_client.user_stories.get.return_value = {"id": 1, "subject": "US updated"}
    mock_client.tasks.get.return_value = {"id": 2, "subject": "Task updated"}
    mock_get_client.return_value = mock_client

    updates = [
        {"entity_type": "user_story", "ref": 10, "fields": {"subject": "US updated"}},
        {"entity_type": "task", "ref": 20, "fields": {"subject": "Task updated"}},
    ]

    result = server.update_work_items(1, updates)

    mock_us.patch.assert_called_once_with(["subject"], subject="US updated")
    mock_task.patch.assert_called_once_with(["subject"], subject="Task updated")
    assert result == [
        {"id": 1, "subject": "US updated"},
        {"id": 2, "subject": "Task updated"},
    ]


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_mixed_success_and_failure(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_us = MagicMock(id=1)
    mock_project.get_userstory_by_ref.return_value = mock_us
    mock_project.get_task_by_ref.side_effect = Exception("boom")
    mock_client.user_stories.get.return_value = {"id": 1, "subject": "US updated"}
    mock_get_client.return_value = mock_client

    updates = [
        {"entity_type": "user_story", "ref": 10, "fields": {"subject": "US updated"}},
        {"entity_type": "task", "ref": 20, "fields": {"subject": "Task updated"}},
    ]

    result = server.update_work_items(1, updates)

    assert result[0] == {"id": 1, "subject": "US updated"}
    assert result[1] == {
        "status": "error",
        "entity_type": "task",
        "ref": 20,
        "error": "Exception: boom",
    }
    mock_us.patch.assert_called_once_with(["subject"], subject="US updated")


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_us = MagicMock(id=1, version=5, ref=10)
    mock_project.get_userstory_by_ref.return_value = mock_us
    mock_get_client.return_value = mock_client

    updates = [{"entity_type": "user_story", "ref": 10, "fields": {"subject": "Updated"}}]

    result = server.update_work_items(1, updates, return_representation="minimal")

    assert result == [{"id": 1, "version": 5, "ref": 10, "subject": "Updated"}]
    mock_client.user_stories.get.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_unsupported_entity_type_produces_error_row(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_get_client.return_value = mock_client

    updates = [{"entity_type": "wiki", "ref": 5, "fields": {"content": "x"}}]

    result = server.update_work_items(1, updates)

    assert result == [{"status": "error", "entity_type": "wiki", "ref": 5, "error": "KeyError: 'wiki'"}]


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_malformed_item_does_not_abort_batch(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_us = MagicMock(id=1)
    mock_project.get_userstory_by_ref.return_value = mock_us
    mock_client.user_stories.get.return_value = {"id": 1, "subject": "US updated"}
    mock_get_client.return_value = mock_client

    updates = [
        {"entity_type": "user_story", "ref": 10, "fields": {"subject": "US updated"}},
        {"entity_type": "task", "ref": 20},  # missing "fields" - malformed
    ]

    result = server.update_work_items(1, updates)

    assert len(result) == 2
    assert result[0] == {"id": 1, "subject": "US updated"}
    assert result[1]["status"] == "error"
    assert result[1]["entity_type"] == "task"
    assert result[1]["ref"] == 20
    assert isinstance(result[1]["error"], str) and result[1]["error"]
    mock_us.patch.assert_called_once_with(["subject"], subject="US updated")


# --- return_representation on remaining write tools -------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_update_task_by_id_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_client.tasks.get.return_value = MagicMock(id=1, version=2, ref=9)
    mock_get_client.return_value = mock_client

    result = server.update_task_by_id(1, {"status": 5}, return_representation="minimal")

    assert result == {"id": 1, "version": 2, "ref": 9, "status": 5}
    mock_client.tasks.get.assert_called_once_with(1)


@patch("taiga.mcp_server.server.get_client")
def test_create_issue_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_client.issues.create.return_value = MagicMock(id=3, version=1, ref=11)
    mock_get_client.return_value = mock_client

    result = server.create_issue(1, "New", 2, 3, 4, 5, fields={"description": "d"}, return_representation="minimal")

    assert result == {"description": "d", "id": 3, "version": 1, "ref": 11}


@patch("taiga.mcp_server.server.get_client")
def test_update_issue_by_id_return_representation_none(mock_get_client):
    mock_client = MagicMock()
    mock_client.issues.get.return_value = MagicMock(id=3, version=4, ref=12)
    mock_get_client.return_value = mock_client

    result = server.update_issue_by_id(3, {"status": 5}, return_representation="none")

    assert result == {"ok": True, "id": 3, "version": 4, "ref": 12}
    mock_client.issues.get.assert_called_once_with(3)


@patch("taiga.mcp_server.server.get_client")
def test_update_epic_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_epic_by_ref.return_value = MagicMock(id=4, version=1, ref=70)
    mock_get_client.return_value = mock_client

    result = server.update_epic(1, 70, {"subject": "S"}, return_representation="minimal")

    assert result == {"subject": "S", "id": 4, "version": 1, "ref": 70}
    mock_client.epics.get.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_update_epic_by_id_return_representation_none(mock_get_client):
    mock_client = MagicMock()
    mock_client.epics.get.return_value = MagicMock(id=4, version=1, ref=70)
    mock_get_client.return_value = mock_client

    result = server.update_epic_by_id(4, {"subject": "S"}, return_representation="none")

    assert result == {"ok": True, "id": 4, "version": 1, "ref": 70}
    mock_client.epics.get.assert_called_once_with(4)


@patch("taiga.mcp_server.server.get_client")
def test_create_wiki_page_return_representation_minimal(mock_get_client):
    mock_client = MagicMock()
    mock_client.wikipages.create.return_value = MagicMock(id=8, version=1, spec=["id", "version"])
    mock_get_client.return_value = mock_client

    result = server.create_wiki_page(1, "home", "Welcome", fields={"x": 1}, return_representation="minimal")

    assert result == {"x": 1, "id": 8, "version": 1}


# --- resolve_assigned_users on get_user_story* -------------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_get_user_story_resolves_assigned_users(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_userstory_by_ref.return_value = {"id": 1, "project": 5, "assigned_users": [10]}
    mock_project.list_memberships.return_value = [{"user": 10, "full_name": "Alice"}]
    mock_get_client.return_value = mock_client

    result = server.get_user_story(5, 1, resolve_assigned_users=True)

    assert result["assigned_users_extra_info"] == [{"id": 10, "full_name_display": "Alice"}]


@patch("taiga.mcp_server.server.get_client")
def test_get_user_story_by_id_resolves_assigned_users(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_client.user_stories.get.return_value = {"id": 1, "project": 5, "assigned_users": [10]}
    mock_project.list_memberships.return_value = [{"user": 10, "full_name": "Alice"}]
    mock_get_client.return_value = mock_client

    result = server.get_user_story_by_id(1, resolve_assigned_users=True)

    assert result["assigned_users_extra_info"] == [{"id": 10, "full_name_display": "Alice"}]


@patch("taiga.mcp_server.server.get_client")
def test_resolve_assigned_users_skips_items_without_assignees(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.get.return_value.list_memberships.return_value = [{"user": 10, "full_name": "Alice"}]
    mock_get_client.return_value = mock_client

    data = [{"id": 1, "project": 5, "assigned_users": []}, {"id": 2, "project": 5, "assigned_users": [10]}]

    result = server._resolve_assigned_users(data)

    assert "assigned_users_extra_info" not in result[0]
    assert result[1]["assigned_users_extra_info"] == [{"id": 10, "full_name_display": "Alice"}]


@patch("taiga.mcp_server.server.get_client")
def test_update_task_return_representation_none(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_task_by_ref.return_value = MagicMock(id=2, version=3, ref=45)
    mock_get_client.return_value = mock_client

    result = server.update_task(1, 45, {"status": 5}, return_representation="none")

    assert result == {"ok": True, "id": 2, "version": 3, "ref": 45}
    mock_client.tasks.get.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_link_epic_user_story_surfaces_the_real_failure_message(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_epic = MagicMock(id=1)
    mock_project.get_epic_by_ref.return_value = mock_epic
    mock_project.get_userstory_by_ref.return_value = MagicMock(id=10)
    mock_epic.add_related_user_story.side_effect = RuntimeError('{"epic": ["This field is required."]}')
    mock_get_client.return_value = mock_client

    with pytest.raises(ToolError, match="This field is required"):
        server.link_epic_user_story(1, 42, 45634)


@patch("taiga.mcp_server.server.get_client")
def test_link_epic_user_story_by_id_surfaces_the_real_failure_message(mock_get_client):
    mock_client = MagicMock()
    mock_epic = MagicMock()
    mock_client.epics.get.return_value = mock_epic
    mock_epic.add_related_user_story.side_effect = RuntimeError("boom")
    mock_get_client.return_value = mock_client

    with pytest.raises(ToolError, match="RuntimeError: boom"):
        server.link_epic_user_story_by_id(1, 10)


@patch("taiga.mcp_server.server.get_client")
def test_update_task_fills_in_the_fetched_version_when_omitted(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1, version=5)
    mock_project.get_task_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    server.update_task(1, 45634, {"status": 437}, return_representation="none")

    mock_resource.patch.assert_called_once_with(["status", "version"], status=437, version=5)


@patch("taiga.mcp_server.server.get_client")
def test_update_task_keeps_an_explicit_version(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1, version=5)
    mock_project.get_task_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    server.update_task(1, 45634, {"status": 437, "version": 3}, return_representation="none")

    mock_resource.patch.assert_called_once_with(["status", "version"], status=437, version=3)


@patch("taiga.mcp_server.server.get_client")
def test_update_task_leaves_fields_alone_when_the_resource_has_no_version(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(spec=["id", "patch"])
    mock_resource.id = 1
    mock_project.get_task_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    server.update_task(1, 45634, {"status": 437}, return_representation="none")

    mock_resource.patch.assert_called_once_with(["status"], status=437)


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_fills_in_the_fetched_version_when_omitted(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1, version=7)
    mock_project.get_task_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    rows = server.update_work_items(
        1, [{"entity_type": "task", "ref": 9, "fields": {"status": 437}}], return_representation="none"
    )

    mock_resource.patch.assert_called_once_with(["status", "version"], status=437, version=7)
    assert "error" not in rows[0]


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_keeps_an_explicit_version(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_resource = MagicMock(id=1, version=7)
    mock_project.get_task_by_ref.return_value = mock_resource
    mock_get_client.return_value = mock_client

    server.update_work_items(
        1,
        [{"entity_type": "task", "ref": 9, "fields": {"status": 437, "version": 2}}],
        return_representation="none",
    )

    mock_resource.patch.assert_called_once_with(["status", "version"], status=437, version=2)


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_resolves_project_once(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_project.get_task_by_ref.return_value = MagicMock(id=1)
    mock_client.tasks.get.return_value = {"id": 1}
    mock_get_client.return_value = mock_client

    updates = [{"entity_type": "task", "ref": n, "fields": {"subject": "x"}} for n in (1, 2, 3)]
    server.update_work_items(1, updates)

    assert mock_client.projects.get.call_count == 1


@patch("taiga.mcp_server.server.get_client")
def test_resolve_assigned_users_pages_through_memberships(mock_get_client):
    first = [{"user": n, "full_name": f"U{n}"} for n in range(1, 101)]
    second = [{"user": 101, "full_name": "U101"}]
    mock_project = MagicMock()
    mock_project.list_memberships.side_effect = [first, second]
    mock_get_client.return_value.projects.get.return_value = mock_project

    result = server._resolve_assigned_users({"project": 1, "assigned_users": [101]})

    assert result["assigned_users_extra_info"] == [{"id": 101, "full_name_display": "U101"}]
    assert mock_project.list_memberships.call_count == 2


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_readback_failure_is_not_reported_as_write_failure(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_client.projects.get.return_value = mock_project
    mock_task = MagicMock(id=7)
    mock_project.get_task_by_ref.return_value = mock_task
    mock_client.tasks.get.side_effect = RuntimeError("timeout")
    mock_get_client.return_value = mock_client

    result = server.update_work_items(1, [{"entity_type": "task", "ref": 3, "fields": {"subject": "x"}}])

    mock_task.patch.assert_called_once()
    assert result == [
        {"status": "updated", "entity_type": "task", "ref": 3, "id": 7, "readback_error": "RuntimeError: timeout"}
    ]


@patch("taiga.mcp_server.server.get_client")
def test_update_work_items_project_lookup_failure_is_a_per_item_error(mock_get_client):
    mock_client = MagicMock()
    mock_project = MagicMock()
    mock_task = MagicMock(id=5)
    mock_project.get_task_by_ref.return_value = mock_task
    mock_client.projects.get.side_effect = [RuntimeError("503"), mock_project]
    mock_client.tasks.get.return_value = {"id": 5}
    mock_get_client.return_value = mock_client

    updates = [{"entity_type": "task", "ref": n, "fields": {"subject": "x"}} for n in (1, 2)]
    result = server.update_work_items(1, updates)

    assert result[0]["status"] == "error"
    assert result[1] == {"id": 5}
    assert mock_client.projects.get.call_count == 2


def test_attachment_summary_maps_fields_and_url():
    att = SimpleNamespace(
        id=1,
        name="a.txt",
        size=3,
        description="d",
        is_deprecated=False,
        attached_file="http://x/a.txt",
        object_id=9,
        project=42,
    )
    assert server._attachment_summary(att) == {
        "id": 1,
        "name": "a.txt",
        "size": 3,
        "description": "d",
        "is_deprecated": False,
        "url": "http://x/a.txt",
        "object_id": 9,
        "project": 42,
    }
    assert server._attachment_summary(SimpleNamespace(id=2)) == {
        "id": 2,
        "name": None,
        "size": None,
        "description": None,
        "is_deprecated": None,
        "url": None,
        "object_id": None,
        "project": None,
    }


def test_env_cap_default_and_override(monkeypatch):
    monkeypatch.delenv("TAIGA_TEST_CAP", raising=False)
    assert server._env_cap("TAIGA_TEST_CAP", 7) == 7
    monkeypatch.setenv("TAIGA_TEST_CAP", "  ")
    assert server._env_cap("TAIGA_TEST_CAP", 7) == 7
    monkeypatch.setenv("TAIGA_TEST_CAP", "100")
    assert server._env_cap("TAIGA_TEST_CAP", 7) == 100


@pytest.mark.parametrize("value", ["abc", "0", "-5"])
def test_env_cap_rejects_invalid(monkeypatch, value):
    monkeypatch.setenv("TAIGA_TEST_CAP", value)
    with pytest.raises(ToolError, match="TAIGA_TEST_CAP"):
        server._env_cap("TAIGA_TEST_CAP", 7)


@pytest.mark.parametrize(
    "raw,expected",
    [("a.txt", "a.txt"), ("x/y/a.txt", "a.txt"), ("..\\a.txt", "a.txt"), (" a.txt ", "a.txt")],
)
def test_clean_filename(raw, expected):
    assert server._clean_filename(raw) == expected


@pytest.mark.parametrize("raw", ["", "..", "/", "a\x00b"])
def test_clean_filename_rejects(raw):
    with pytest.raises(ToolError):
        server._clean_filename(raw)


def test_attachment_factory_covers_every_entity_type():
    assert set(server._ATTACHMENT_FACTORY) == {"user_story", "task", "issue", "epic", "wiki_page"}
    endpoints = {k: v.instance.endpoint for k, v in server._ATTACHMENT_FACTORY.items()}
    assert endpoints == {
        "user_story": "userstories/attachments",
        "task": "tasks/attachments",
        "issue": "issues/attachments",
        "epic": "epics/attachments",
        "wiki_page": "wiki/attachments",
    }


def _attachment_factories():
    return {entity_type: MagicMock(name=entity_type) for entity_type in server._ATTACHMENT_FACTORY}


def _attachment_client(mock_get_client, project_id=42, item_id=9):
    mock_client = MagicMock()
    mock_project = MagicMock(id=project_id)
    for method in server._REF_METHOD.values():
        getattr(mock_project, method).return_value = MagicMock(id=item_id)
    mock_client.projects.get.return_value = mock_project
    mock_client.projects.get_by_slug.return_value = mock_project
    mock_get_client.return_value = mock_client
    return mock_client


@pytest.mark.parametrize("entity_type", ["user_story", "task", "issue", "epic"])
@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_routes_every_entity_type(mock_get_client, entity_type):
    mock_client = _attachment_client(mock_get_client)
    factories = _attachment_factories()
    factories[entity_type].return_value.create.return_value = SimpleNamespace(
        id=3,
        name="a.txt",
        size=2,
        description="",
        is_deprecated=False,
        attached_file="http://f",
        object_id=9,
        project=42,
    )

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        result = server.add_attachment_content(entity_type, 42, 5, "a.txt", "aGk=")

    factories[entity_type].assert_called_once_with(mock_client.raw_request)
    args, kwargs = factories[entity_type].return_value.create.call_args
    assert args[:2] == (42, 9)
    assert kwargs == {"description": ""}
    assert result["id"] == 3
    assert result["url"] == "http://f"


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_sends_decoded_bytes_and_filename(mock_get_client):
    _attachment_client(mock_get_client)
    factories = _attachment_factories()

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        server.add_attachment_content("issue", 42, 5, "dir/report.txt", "aGVsbG8=", description="d")

    args, kwargs = factories["issue"].return_value.create.call_args
    assert args[2].read() == b"hello"
    assert args[2].name == "report.txt"
    assert kwargs == {"description": "d"}


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_accepts_wrapped_base64(mock_get_client):
    _attachment_client(mock_get_client)
    factories = _attachment_factories()

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        server.add_attachment_content("issue", 42, 5, "a.txt", "aGVs\nbG8 =\r\n")

    assert factories["issue"].return_value.create.call_args[0][2].read() == b"hello"


@pytest.mark.parametrize("content", ["data:text/plain;base64,aGk=", "!!notbase64!!", "", "  \n "])
@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_rejects_bad_content(mock_get_client, content):
    mock_client = _attachment_client(mock_get_client)
    factories = _attachment_factories()

    with patch.dict(server._ATTACHMENT_FACTORY, factories), pytest.raises(ToolError):
        server.add_attachment_content("issue", 42, 5, "a.txt", content)

    factories["issue"].return_value.create.assert_not_called()
    mock_client.projects.get.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_rejects_bad_filename_before_request(mock_get_client):
    mock_client = _attachment_client(mock_get_client)
    with pytest.raises(ToolError):
        server.add_attachment_content("issue", 42, 5, "..", "aGk=")
    mock_client.projects.get.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_cap_boundary(mock_get_client, monkeypatch):
    mock_client = _attachment_client(mock_get_client)
    factories = _attachment_factories()
    monkeypatch.setenv("TAIGA_MCP_MAX_CONTENT_BYTES", "4")

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        server.add_attachment_content("issue", 42, 5, "a.txt", "YWJjZA==")  # 4 bytes
        assert factories["issue"].return_value.create.call_count == 1
        mock_client.projects.get.reset_mock()
        with pytest.raises(ToolError, match="TAIGA_MCP_MAX_CONTENT_BYTES"):
            server.add_attachment_content("issue", 42, 5, "a.txt", "YWJjZGU=")  # 5 bytes

    assert factories["issue"].return_value.create.call_count == 1
    mock_client.projects.get.assert_not_called()


@pytest.mark.parametrize("project", ["my-slug", "42"])
@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_resolves_slug_and_numeric_string_project(mock_get_client, project):
    mock_client = _attachment_client(mock_get_client)
    factories = _attachment_factories()

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        server.add_attachment_content("task", project, 5, "a.txt", "aGk=")

    if project == "my-slug":
        mock_client.projects.get_by_slug.assert_called_once_with("my-slug")
    else:
        mock_client.projects.get.assert_called_once_with(42)
    assert factories["task"].return_value.create.call_args[0][:2] == (42, 9)


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_surfaces_taiga_error(mock_get_client):
    _attachment_client(mock_get_client)
    factories = _attachment_factories()
    factories["issue"].return_value.create.side_effect = TaigaRestException("http://x", 400, "bad", "POST")

    with patch.dict(server._ATTACHMENT_FACTORY, factories), pytest.raises(ToolError, match="TaigaRestException"):
        server.add_attachment_content("issue", 42, 5, "a.txt", "aGk=")


@patch("taiga.mcp_server.server._upload")
def test_add_attachment_content_reraises_toolerror_untouched(mock_upload):
    mock_upload.side_effect = ToolError("not found ref 5")
    with pytest.raises(ToolError) as excinfo:
        server.add_attachment_content("issue", 42, 5, "a.txt", "aGk=")
    assert str(excinfo.value) == "not found ref 5"


def _attachment_ns(id, name):
    return SimpleNamespace(
        id=id,
        name=name,
        size=2,
        description="",
        is_deprecated=False,
        attached_file=f"http://f/{name}",
        object_id=9,
        project=42,
    )


@pytest.mark.parametrize("entity_type", ["user_story", "task", "issue", "epic"])
@patch("taiga.mcp_server.server.get_client")
def test_list_attachments_returns_summaries_for_every_entity_type(mock_get_client, entity_type):
    _attachment_client(mock_get_client)
    item = MagicMock(id=9)
    item.list_attachments.return_value = [_attachment_ns(1, "a.txt"), _attachment_ns(2, "b.txt")]
    mock_project = mock_get_client.return_value.projects.get.return_value
    getattr(mock_project, server._REF_METHOD[entity_type]).return_value = item

    result = server.list_attachments(entity_type, 42, 5)

    assert [r["id"] for r in result] == [1, 2]
    assert [r["name"] for r in result] == ["a.txt", "b.txt"]
    assert result[0]["url"] == "http://f/a.txt"
    assert set(result[0]) == set(server._attachment_summary(SimpleNamespace()))


@patch("taiga.mcp_server.server.get_client")
def test_list_attachments_empty_returns_empty_list(mock_get_client):
    _attachment_client(mock_get_client)
    mock_project = mock_get_client.return_value.projects.get.return_value
    mock_project.get_issue_by_ref.return_value.list_attachments.return_value = []
    assert server.list_attachments("issue", 42, 5) == []


@patch("taiga.mcp_server.server.get_client")
def test_list_attachments_surfaces_errors_as_toolerror(mock_get_client):
    _attachment_client(mock_get_client)
    mock_project = mock_get_client.return_value.projects.get.return_value
    mock_project.get_issue_by_ref.return_value.list_attachments.side_effect = TaigaRestException(
        "http://x", 500, "boom", "GET"
    )
    with pytest.raises(ToolError, match="TaigaRestException"):
        server.list_attachments("issue", 42, 5)


@patch("taiga.mcp_server.server._attachment_target")
def test_list_attachments_reraises_toolerror_untouched(mock_target):
    mock_target.side_effect = ToolError("original message")
    with pytest.raises(ToolError) as excinfo:
        server.list_attachments("issue", 42, 5)
    assert str(excinfo.value) == "original message"


def _attachment(project=42, **extra):
    return SimpleNamespace(id=7, name="report.pdf", project=project, delete=MagicMock(), **extra)


@pytest.mark.parametrize("entity_type", ["user_story", "task", "issue", "epic", "wiki_page"])
@patch("taiga.mcp_server.server.get_client")
def test_delete_attachment_routes_every_entity_type(mock_get_client, entity_type):
    mock_client = MagicMock()
    mock_get_client.return_value = mock_client
    factories = _attachment_factories()
    attachment = _attachment()
    factories[entity_type].return_value.get.return_value = attachment

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        result = server.delete_attachment(entity_type, 42, 7, "report.pdf")

    factories[entity_type].assert_called_once_with(mock_client.raw_request)
    factories[entity_type].return_value.get.assert_called_once_with(7)
    attachment.delete.assert_called_once_with()
    assert result == {"status": "deleted", "id": "7", "name": "report.pdf"}


@pytest.mark.parametrize("entity_type", ["user_story", "wiki_page"])
@patch("taiga.mcp_server.server.get_client")
def test_delete_attachment_refuses_an_attachment_of_another_project(mock_get_client, entity_type):
    mock_get_client.return_value = MagicMock()
    factories = _attachment_factories()
    attachment = _attachment(project=99)
    factories[entity_type].return_value.get.return_value = attachment

    with (
        patch.dict(server._ATTACHMENT_FACTORY, factories),
        pytest.raises(ToolError, match="belongs to project 99, not 42; not deleted"),
    ):
        server.delete_attachment(entity_type, 42, 7, "report.pdf")

    attachment.delete.assert_not_called()


@pytest.mark.parametrize("entity_type", ["task", "wiki_page"])
@patch("taiga.mcp_server.server.get_client")
def test_delete_attachment_refuses_a_different_name(mock_get_client, entity_type):
    mock_get_client.return_value = MagicMock()
    factories = _attachment_factories()
    attachment = _attachment()
    attachment.name = "other.pdf"
    factories[entity_type].return_value.get.return_value = attachment

    with (
        patch.dict(server._ATTACHMENT_FACTORY, factories),
        pytest.raises(ToolError, match="is named 'other.pdf', not 'report.pdf'; not deleted"),
    ):
        server.delete_attachment(entity_type, 42, 7, "report.pdf")

    attachment.delete.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_delete_attachment_name_match_ignores_case_and_padding(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attachment_factories()
    attachment = _attachment()
    factories["issue"].return_value.get.return_value = attachment

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        result = server.delete_attachment("issue", 42, 7, "  REPORT.pdf ")

    attachment.delete.assert_called_once_with()
    assert result["name"] == "report.pdf"


@patch("taiga.mcp_server.server.get_client")
def test_delete_attachment_refuses_an_attachment_with_no_owner(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attachment_factories()
    attachment = SimpleNamespace(id=7, name="report.pdf", delete=MagicMock())
    factories["epic"].return_value.get.return_value = attachment

    with patch.dict(server._ATTACHMENT_FACTORY, factories), pytest.raises(ToolError, match="belongs to project None"):
        server.delete_attachment("epic", 42, 7, "report.pdf")

    attachment.delete.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_delete_attachment_falls_back_to_project_id(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attachment_factories()
    attachment = SimpleNamespace(id=7, name="report.pdf", project_id=42, delete=MagicMock())
    factories["issue"].return_value.get.return_value = attachment

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        result = server.delete_attachment("issue", 42, 7, "report.pdf")

    attachment.delete.assert_called_once_with()
    assert result["status"] == "deleted"


@patch("taiga.mcp_server.server.get_client")
def test_delete_attachment_resolves_a_project_slug(mock_get_client):
    mock_client = MagicMock()
    mock_client.projects.get_by_slug.return_value.id = 42
    mock_get_client.return_value = mock_client
    factories = _attachment_factories()
    attachment = _attachment()
    factories["task"].return_value.get.return_value = attachment

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        server.delete_attachment("task", "desktop-gym", 7, "report.pdf")

    mock_client.projects.get_by_slug.assert_called_once_with("desktop-gym")
    attachment.delete.assert_called_once_with()


@patch("taiga.mcp_server.server.get_client")
def test_delete_attachment_surfaces_a_missing_attachment_and_deletes_nothing(mock_get_client):
    mock_get_client.return_value = MagicMock()
    factories = _attachment_factories()
    factories["epic"].return_value.get.side_effect = TaigaRestException("url", 404, '{"_error_message": "Not found"}')

    with patch.dict(server._ATTACHMENT_FACTORY, factories), pytest.raises(ToolError, match="Not found"):
        server.delete_attachment("epic", 42, 7, "report.pdf")

    factories["epic"].return_value.get.return_value.delete.assert_not_called()


# --- add_attachment_file / upload-dir confinement ----------------------------------------


@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    root = tmp_path / "uploads"
    root.mkdir()
    monkeypatch.setenv("TAIGA_MCP_UPLOAD_DIR", str(root))
    return root


def _resolve_real(path, upload_dir):
    return server._resolve_upload(path, upload_dir)[0]


def test_resolve_upload_accepts_relative_and_absolute(upload_dir):
    (upload_dir / "sub").mkdir()
    f = upload_dir / "sub" / "a.txt"
    f.write_bytes(b"x")
    real = os.path.realpath(f)
    assert _resolve_real("sub/a.txt", str(upload_dir)) == real
    assert _resolve_real(str(f), str(upload_dir)) == real


def test_resolve_upload_refuses_traversal_and_absolute_outside(upload_dir, tmp_path):
    (tmp_path / "outside.txt").write_bytes(b"secret")
    for bad in ("../outside.txt", str(tmp_path / "outside.txt"), "sub/../../outside.txt"):
        with pytest.raises(ToolError) as excinfo:
            _resolve_real(bad, str(upload_dir))
        assert "outside.txt" not in str(excinfo.value)


def test_resolve_upload_refuses_symlink_escaping_dir(upload_dir, tmp_path):
    (tmp_path / "outside.txt").write_bytes(b"secret")
    (upload_dir / "link.txt").symlink_to(tmp_path / "outside.txt")
    with pytest.raises(ToolError, match="upload directory"):
        _resolve_real("link.txt", str(upload_dir))


def test_resolve_upload_refuses_directory_missing_and_root(upload_dir):
    (upload_dir / "d").mkdir()
    messages = set()
    for bad in ("d", "missing.txt", ".", ""):
        with pytest.raises(ToolError) as excinfo:
            _resolve_real(bad, str(upload_dir))
        messages.add(str(excinfo.value))
    assert len(messages) == 1  # missing, directory and root are indistinguishable


def test_resolve_upload_refuses_nul(upload_dir):
    with pytest.raises(ToolError, match="upload directory"):
        _resolve_real("a\x00b", str(upload_dir))


def test_resolve_upload_accepts_symlinked_upload_dir(upload_dir, tmp_path):
    (upload_dir / "a.txt").write_bytes(b"x")
    link = tmp_path / "link-dir"
    link.symlink_to(upload_dir, target_is_directory=True)
    assert _resolve_real("a.txt", str(link)) == os.path.realpath(upload_dir / "a.txt")
    assert _resolve_real(str(link / "a.txt"), str(link)) == os.path.realpath(upload_dir / "a.txt")


def test_resolve_upload_refuses_bad_upload_dir(tmp_path):
    (tmp_path / "file").write_bytes(b"x")
    for bad in (str(tmp_path / "nope"), str(tmp_path / "file")):
        with pytest.raises(ToolError, match="TAIGA_MCP_UPLOAD_DIR"):
            _resolve_real("a.txt", bad)


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_uploads_basename_and_bytes_then_closes(mock_get_client, upload_dir):
    _attachment_client(mock_get_client)
    factories = _attachment_factories()
    (upload_dir / "sub").mkdir()
    (upload_dir / "sub" / "report.txt").write_bytes(b"hello")
    seen = {}

    def fake_create(project_id, item_id, file_obj, description=""):
        seen.update(
            file=file_obj, data=file_obj.read(), name=os.path.basename(file_obj.name), args=(project_id, item_id)
        )
        seen["description"] = description
        return SimpleNamespace(id=3, name="report.txt", size=5)

    factories["issue"].return_value.create.side_effect = fake_create
    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        result = server.add_attachment_file("issue", 42, 5, "sub/report.txt", description="d")

    assert seen["data"] == b"hello"
    assert seen["name"] == "report.txt"
    assert seen["args"] == (42, 9)
    assert seen["description"] == "d"
    assert seen["file"].closed
    assert result["id"] == 3


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_closes_handle_when_create_raises(mock_get_client, upload_dir):
    _attachment_client(mock_get_client)
    factories = _attachment_factories()
    (upload_dir / "a.txt").write_bytes(b"hello")
    seen = {}

    def fake_create(project_id, item_id, file_obj, description=""):
        seen["file"] = file_obj
        raise TaigaRestException("http://x", 400, "bad", "POST")

    factories["issue"].return_value.create.side_effect = fake_create
    with patch.dict(server._ATTACHMENT_FACTORY, factories), pytest.raises(ToolError, match="TaigaRestException"):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    assert seen["file"].closed


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_cap_boundary(mock_get_client, upload_dir, monkeypatch):
    mock_client = _attachment_client(mock_get_client)
    factories = _attachment_factories()
    monkeypatch.setenv("TAIGA_MCP_MAX_FILE_BYTES", "4")
    (upload_dir / "four.bin").write_bytes(b"abcd")
    (upload_dir / "five.bin").write_bytes(b"abcde")

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        server.add_attachment_file("issue", 42, 5, "four.bin")
        assert factories["issue"].return_value.create.call_count == 1
        mock_client.projects.get.reset_mock()
        with pytest.raises(ToolError, match="TAIGA_MCP_MAX_FILE_BYTES"):
            server.add_attachment_file("issue", 42, 5, "five.bin")

    assert factories["issue"].return_value.create.call_count == 1
    mock_client.projects.get.assert_not_called()


def test_add_attachment_file_requires_upload_dir_at_call_time(monkeypatch):
    monkeypatch.delenv("TAIGA_MCP_UPLOAD_DIR", raising=False)
    with pytest.raises(ToolError, match="TAIGA_MCP_UPLOAD_DIR"):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    monkeypatch.setenv("TAIGA_MCP_UPLOAD_DIR", "   ")
    with pytest.raises(ToolError, match="TAIGA_MCP_UPLOAD_DIR"):
        server.add_attachment_file("issue", 42, 5, "a.txt")


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_refuses_outside_path_without_request(mock_get_client, upload_dir, tmp_path):
    (tmp_path / "outside.txt").write_bytes(b"secret")
    with pytest.raises(ToolError, match="upload directory"):
        server.add_attachment_file("issue", 42, 5, "../outside.txt")
    mock_get_client.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_refuses_swapped_file(mock_get_client, upload_dir):
    (upload_dir / "a.txt").write_bytes(b"hello")
    real_fstat = os.fstat

    def other_fstat(fd):
        st = real_fstat(fd)
        return SimpleNamespace(st_ino=st.st_ino + 1, st_dev=st.st_dev, st_size=st.st_size, st_mode=st.st_mode)

    with patch("taiga.mcp_server.server.os.fstat", other_fstat), pytest.raises(ToolError, match="upload directory"):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    mock_get_client.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_refuses_unopenable_file(mock_get_client, upload_dir):
    (upload_dir / "a.txt").write_bytes(b"hello")
    with (
        patch("taiga.mcp_server.server.os.open", side_effect=PermissionError("/secret/path")),
        pytest.raises(ToolError) as excinfo,
    ):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    assert "/secret/path" not in str(excinfo.value)


@patch("taiga.mcp_server.server._upload")
def test_add_attachment_file_reraises_toolerror_untouched(mock_upload, upload_dir):
    (upload_dir / "a.txt").write_bytes(b"hello")
    mock_upload.side_effect = ToolError("not found ref 5")
    with pytest.raises(ToolError) as excinfo:
        server.add_attachment_file("issue", 42, 5, "a.txt")
    assert str(excinfo.value) == "not found ref 5"


def test_maybe_register_file_tool_absent_without_env(monkeypatch):
    monkeypatch.delenv("TAIGA_MCP_UPLOAD_DIR", raising=False)
    fresh = MCPServer("t")
    assert server._maybe_register_file_tool(fresh) is False
    assert "add_attachment_file" not in {t.name for t in asyncio.run(fresh.list_tools())}
    monkeypatch.setenv("TAIGA_MCP_UPLOAD_DIR", "  ")
    assert server._maybe_register_file_tool(MCPServer("t")) is False


def test_maybe_register_file_tool_present_with_env(upload_dir):
    fresh = MCPServer("t")
    assert server._maybe_register_file_tool(fresh) is True
    assert "add_attachment_file" in {t.name for t in asyncio.run(fresh.list_tools())}


def test_global_server_lists_file_tool_only_when_configured(tmp_path):
    code = (
        "import asyncio; from taiga.mcp_server.server import mcp; "
        "print(sorted(t.name for t in asyncio.run(mcp.list_tools())))"
    )
    root = os.path.dirname(os.path.dirname(os.path.abspath(server.__file__)))
    base_env = {k: v for k, v in os.environ.items() if not k.startswith("TAIGA_")}
    base_env["PYTHONPATH"] = os.path.dirname(root)

    def names(extra):
        out = subprocess.run(
            [sys.executable, "-c", code], env={**base_env, **extra}, capture_output=True, text=True, check=True
        )
        return ast.literal_eval(out.stdout.strip().splitlines()[-1])

    without = names({})
    with_dir = names({"TAIGA_MCP_UPLOAD_DIR": str(tmp_path)})
    always = {"add_attachment_content", "list_attachments", "delete_attachment"}
    assert always <= set(without)
    assert "add_attachment_file" not in without
    assert always <= set(with_dir)
    assert "add_attachment_file" in with_dir


def _swap_after_resolve(monkeypatch, swap):
    """Run `swap(real_path)` right after `_resolve_upload` validates, i.e. inside the race window."""
    real_resolve = server._resolve_upload

    def resolve(path, upload_dir):
        result = real_resolve(path, upload_dir)
        swap(result[0])
        return result

    monkeypatch.setattr(server, "_resolve_upload", resolve)


def _spy_fds(monkeypatch):
    opened = []
    real_open = os.open

    def spy(*args, **kwargs):
        fd = real_open(*args, **kwargs)
        opened.append(fd)
        return fd

    monkeypatch.setattr(server.os, "open", spy)
    return opened


def _assert_fds_closed(fds):
    for fd in fds:
        with pytest.raises(OSError):
            os.fstat(fd)


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_refuses_symlink_swapped_in_after_resolve(
    mock_get_client, upload_dir, tmp_path, monkeypatch
):
    (tmp_path / "outside.txt").write_bytes(b"TOP-SECRET")
    (upload_dir / "a.txt").write_bytes(b"hello")

    def swap(real):
        os.unlink(real)
        os.symlink(tmp_path / "outside.txt", real)

    _swap_after_resolve(monkeypatch, swap)
    fds = _spy_fds(monkeypatch)
    with pytest.raises(ToolError, match="upload directory"):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    mock_get_client.assert_not_called()
    _assert_fds_closed(fds)


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_refuses_fifo_swapped_in_after_resolve_without_hanging(
    mock_get_client, upload_dir, monkeypatch
):
    (upload_dir / "a.txt").write_bytes(b"hello")

    def swap(real):
        os.unlink(real)
        os.mkfifo(real)

    _swap_after_resolve(monkeypatch, swap)
    fds = _spy_fds(monkeypatch)
    with pytest.raises(ToolError, match="upload directory"):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    mock_get_client.assert_not_called()
    assert len(fds) == 1
    _assert_fds_closed(fds)


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_refuses_file_grown_after_resolve(mock_get_client, upload_dir, monkeypatch):
    monkeypatch.setenv("TAIGA_MCP_MAX_FILE_BYTES", "4")
    (upload_dir / "a.txt").write_bytes(b"abcd")

    def swap(real):
        with open(real, "ab") as f:
            f.write(b"e")

    _swap_after_resolve(monkeypatch, swap)
    fds = _spy_fds(monkeypatch)
    with pytest.raises(ToolError, match="TAIGA_MCP_MAX_FILE_BYTES"):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    mock_get_client.assert_not_called()
    _assert_fds_closed(fds)


def test_maybe_register_file_tool_validates_cap_at_registration(upload_dir, monkeypatch):
    monkeypatch.setenv("TAIGA_MCP_MAX_FILE_BYTES", "nope")
    with pytest.raises(ToolError, match="TAIGA_MCP_MAX_FILE_BYTES"):
        server._maybe_register_file_tool(MCPServer("t"))
    monkeypatch.setenv("TAIGA_MCP_MAX_FILE_BYTES", "0")
    with pytest.raises(ToolError, match="TAIGA_MCP_MAX_FILE_BYTES"):
        server._maybe_register_file_tool(MCPServer("t"))


def test_maybe_register_file_tool_ignores_bad_cap_without_upload_dir(monkeypatch):
    monkeypatch.delenv("TAIGA_MCP_UPLOAD_DIR", raising=False)
    monkeypatch.setenv("TAIGA_MCP_MAX_FILE_BYTES", "nope")
    assert server._maybe_register_file_tool(MCPServer("t")) is False


def test_import_with_bad_cap_but_no_upload_dir_works():
    code = "import taiga.mcp_server.server as s; print('ok')"
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(server.__file__))))
    env = {k: v for k, v in os.environ.items() if not k.startswith("TAIGA_")}
    env.update(PYTHONPATH=root, TAIGA_MCP_MAX_FILE_BYTES="nope")
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=False)
    assert out.returncode == 0 and "ok" in out.stdout
    env["TAIGA_MCP_UPLOAD_DIR"] = "/tmp"
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=False)
    assert out.returncode != 0 and "TAIGA_MCP_MAX_FILE_BYTES" in out.stderr


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_refuses_intermediate_dir_swapped_mid_resolve(
    mock_get_client, upload_dir, tmp_path, monkeypatch
):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.txt").write_bytes(b"TOP-SECRET")
    (upload_dir / "sub").mkdir()
    (upload_dir / "sub" / "a.txt").write_bytes(b"hello")
    real_stat = os.stat
    swapped = []

    def stat_and_swap(path, *args, **kwargs):
        if not swapped and str(path).endswith("sub/a.txt"):
            swapped.append(path)
            shutil.rmtree(upload_dir / "sub")
            os.symlink(outside, upload_dir / "sub")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(server.os, "stat", stat_and_swap)
    fds = _spy_fds(monkeypatch)
    with pytest.raises(ToolError, match="upload directory"):
        server.add_attachment_file("issue", 42, 5, "sub/a.txt")
    assert swapped
    mock_get_client.assert_not_called()
    _assert_fds_closed(fds)


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_race_does_not_disclose_outside_file_size(
    mock_get_client, upload_dir, tmp_path, monkeypatch
):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.txt").write_bytes(b"TOP-SECRET")  # 10 bytes, over the 2-byte cap below
    (upload_dir / "sub").mkdir()
    (upload_dir / "sub" / "a.txt").write_bytes(b"hi")
    monkeypatch.setenv("TAIGA_MCP_MAX_FILE_BYTES", "2")
    real_stat = os.stat
    swapped = []

    def stat_and_swap(path, *args, **kwargs):
        if not swapped and str(path).endswith("sub/a.txt"):
            swapped.append(path)
            shutil.rmtree(upload_dir / "sub")
            os.symlink(outside, upload_dir / "sub")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(server.os, "stat", stat_and_swap)
    with pytest.raises(ToolError) as excinfo:
        server.add_attachment_file("issue", 42, 5, "sub/a.txt")
    assert swapped
    assert "upload directory" in str(excinfo.value)
    assert "bytes" not in str(excinfo.value) and "10" not in str(excinfo.value)
    mock_get_client.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_refuses_a_non_absolute_proc_target(mock_get_client, upload_dir, monkeypatch):
    (upload_dir / "a.txt").write_bytes(b"hello")
    fds = _spy_fds(monkeypatch)
    with (
        patch.object(server.os, "readlink", return_value="anon_inode:[eventfd]"),
        pytest.raises(ToolError, match="upload directory"),
    ):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    mock_get_client.assert_not_called()
    _assert_fds_closed(fds)


def test_import_with_bad_content_cap_fails_loudly():
    code = "import taiga.mcp_server.server as s; print('ok')"
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(server.__file__))))
    env = {k: v for k, v in os.environ.items() if not k.startswith("TAIGA_")}
    env.update(PYTHONPATH=root, TAIGA_MCP_MAX_CONTENT_BYTES="nope")
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=False)
    assert out.returncode != 0 and "TAIGA_MCP_MAX_CONTENT_BYTES" in out.stderr


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_without_proc_falls_back_to_inode_check(mock_get_client, upload_dir):
    _attachment_client(mock_get_client)
    factories = _attachment_factories()
    (upload_dir / "a.txt").write_bytes(b"hello")
    with patch.dict(server._ATTACHMENT_FACTORY, factories), patch.object(server.os, "readlink", side_effect=OSError):
        server.add_attachment_file("issue", 42, 5, "a.txt")
    assert factories["issue"].return_value.create.call_count == 1


def _multipart_filenames(upload):
    """Run `upload()` through the real Attachments.create + RequestMaker.post; return multipart filenames."""
    bodies = []

    def fake_post(url, headers, data, params, files, verify, proxies, timeout=None):
        bodies.append(requests.Request("POST", url, headers=headers, data=data, files=files).prepare().body)
        response = MagicMock(status_code=201)
        response.json.return_value = {"id": 1, "name": "x", "attached_file": "u", "project": 42, "object_id": 9}
        return response

    client = MagicMock()
    client.raw_request = RequestMaker("/api/v1", "http://h", "tok")
    project = MagicMock(id=42)
    project.get_issue_by_ref.return_value = MagicMock(id=9)
    client.projects.get.return_value = project
    with patch.object(server, "get_client", return_value=client), patch("taiga.requestmaker.requests.post", fake_post):
        upload()
    return re.findall(rb'filename="([^"]*)"', bodies[0])


def test_add_attachment_content_multipart_filename_is_basename():
    names = _multipart_filenames(lambda: server.add_attachment_content("issue", 42, 5, "dir/notes.txt", "aGVsbG8="))
    assert names == [b"notes.txt"]


def test_add_attachment_file_multipart_filename_is_basename(upload_dir):
    (upload_dir / "sub").mkdir()
    (upload_dir / "sub" / "rep ort.pdf").write_bytes(b"hello")
    names = _multipart_filenames(lambda: server.add_attachment_file("issue", 42, 5, "sub/rep ort.pdf"))
    assert names == [b"rep ort.pdf"]


# --- wiki_page attachments (ref is the wiki page's id) -----------------------------------------


def _wiki_client(mock_get_client, page_project=42, project_id=42, page_id=11):
    mock_client = _attachment_client(mock_get_client, project_id=project_id)
    page = MagicMock(id=page_id, project=page_project)
    mock_client.wikipages.get.return_value = page
    return mock_client, page


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_content_routes_wiki_page_by_page_id(mock_get_client):
    mock_client, _ = _wiki_client(mock_get_client)
    factories = _attachment_factories()
    factories["wiki_page"].return_value.create.return_value = _attachment_ns(3, "a.txt")

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        result = server.add_attachment_content("wiki_page", 42, 11, "a.txt", "aGk=")

    mock_client.wikipages.get.assert_called_once_with(11)
    factories["wiki_page"].assert_called_once_with(mock_client.raw_request)
    args, kwargs = factories["wiki_page"].return_value.create.call_args
    assert args[:2] == (42, 11)
    assert kwargs == {"description": ""}
    assert result["id"] == 3


@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_routes_wiki_page(mock_get_client, upload_dir):
    mock_client, _ = _wiki_client(mock_get_client)
    factories = _attachment_factories()
    (upload_dir / "w.txt").write_bytes(b"hi")
    factories["wiki_page"].return_value.create.return_value = _attachment_ns(4, "w.txt")

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        result = server.add_attachment_file("wiki_page", 42, 11, "w.txt")

    mock_client.wikipages.get.assert_called_once_with(11)
    assert factories["wiki_page"].return_value.create.call_args[0][:2] == (42, 11)
    assert result["id"] == 4


@patch("taiga.mcp_server.server.get_client")
def test_wiki_page_of_another_project_is_refused_without_upload(mock_get_client):
    _wiki_client(mock_get_client, page_project=99)
    factories = _attachment_factories()

    with patch.dict(server._ATTACHMENT_FACTORY, factories), pytest.raises(ToolError, match="belongs to project 99"):
        server.add_attachment_content("wiki_page", 42, 11, "a.txt", "aGk=")
    with pytest.raises(ToolError, match="belongs to project 99, not 42"):
        server.list_attachments("wiki_page", 42, 11)

    factories["wiki_page"].return_value.create.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_wiki_page_project_slug_is_resolved_for_the_guard(mock_get_client):
    mock_client, _ = _wiki_client(mock_get_client, page_project=42)
    factories = _attachment_factories()
    factories["wiki_page"].return_value.create.return_value = _attachment_ns(3, "a.txt")

    with patch.dict(server._ATTACHMENT_FACTORY, factories):
        server.add_attachment_content("wiki_page", "my-slug", 11, "a.txt", "aGk=")

    mock_client.projects.get_by_slug.assert_called_with("my-slug")
    factories["wiki_page"].return_value.create.assert_called_once()


@patch("taiga.mcp_server.server.get_client")
def test_missing_wiki_page_raises_toolerror_and_uploads_nothing(mock_get_client):
    mock_client, _ = _wiki_client(mock_get_client)
    mock_client.wikipages.get.side_effect = TaigaRestException("http://x", 404, "nope", "GET")
    factories = _attachment_factories()

    with patch.dict(server._ATTACHMENT_FACTORY, factories), pytest.raises(ToolError, match="TaigaRestException"):
        server.add_attachment_content("wiki_page", 42, 11, "a.txt", "aGk=")
    with pytest.raises(ToolError, match="TaigaRestException"):
        server.list_attachments("wiki_page", 42, 11)

    factories["wiki_page"].return_value.create.assert_not_called()


@patch("taiga.mcp_server.server.get_client")
def test_list_attachments_routes_wiki_page(mock_get_client):
    mock_client, page = _wiki_client(mock_get_client)
    page.list_attachments.return_value = [_attachment_ns(1, "a.txt")]

    result = server.list_attachments("wiki_page", 42, 11)

    mock_client.wikipages.get.assert_called_once_with(11)
    assert [r["id"] for r in result] == [1]


@pytest.mark.parametrize("missing", [False, True])
@patch("taiga.mcp_server.server.get_client")
def test_add_attachment_file_closes_fds_when_wiki_guard_refuses(mock_get_client, upload_dir, monkeypatch, missing):
    mock_client, _ = _wiki_client(mock_get_client, page_project=99)
    if missing:
        mock_client.wikipages.get.side_effect = TaigaRestException("http://x", 404, "nope", "GET")
    factories = _attachment_factories()
    (upload_dir / "w.txt").write_bytes(b"hi")
    fds = _spy_fds(monkeypatch)

    with patch.dict(server._ATTACHMENT_FACTORY, factories), pytest.raises(ToolError):
        server.add_attachment_file("wiki_page", 42, 11, "w.txt")

    assert fds
    _assert_fds_closed(fds)
    factories["wiki_page"].return_value.create.assert_not_called()


@pytest.mark.parametrize("tool", [server.add_attachment_content, server.list_attachments, server.delete_attachment])
def test_attachment_tools_accept_wiki_page_in_entity_type(tool):
    import typing

    hint = typing.get_type_hints(tool)["entity_type"]
    assert "wiki_page" in typing.get_args(hint)


# --- Taiga errors surface as ToolError (central seam) ---------------------------------------


@patch("taiga.mcp_server.server.get_client")
def test_call_tool_surfaces_taiga_network_error(mock_get_client):
    # whoami has no per-tool wrapping: without the central seam the SDK would replace
    # the network failure with a bare "Error executing tool whoami".
    mock_get_client.return_value.me.side_effect = TaigaNetworkError(
        "http://x", 400, "Network error (ReadTimeout)", "GET"
    )

    with pytest.raises(ToolError, match="TaigaNetworkError.*ReadTimeout") as excinfo:
        asyncio.run(server.mcp.call_tool("whoami", {}))

    assert not isinstance(excinfo.value, UnexpectedToolError)
    assert isinstance(excinfo.value.__cause__, TaigaNetworkError)


@patch("taiga.mcp_server.server.get_client")
def test_call_tool_surfaces_config_error_from_get_client(mock_get_client):
    mock_get_client.side_effect = ConfigError("The Taiga MCP server has not been configured with any credentials.")

    with pytest.raises(ToolError, match="ConfigError: The Taiga MCP server has not been configured") as excinfo:
        asyncio.run(server.mcp.call_tool("list_projects", {}))

    assert not isinstance(excinfo.value, UnexpectedToolError)


@patch("taiga.mcp_server.server.get_client")
def test_call_tool_passes_existing_tool_error_through_unchanged(mock_get_client):
    # A tool's own ToolError keeps the SDK's message as is, with no extra Taiga prefix.
    mock_get_client.return_value = MagicMock()
    factories = _attribute_factories()
    factories["issue"].return_value.create.side_effect = TaigaRestException("url", 400, '{"name": "Duplicated name"}')

    with patch.dict(server._ATTRIBUTE_FACTORY, factories), pytest.raises(ToolError) as excinfo:
        asyncio.run(
            server.mcp.call_tool("create_custom_attribute", {"entity_type": "issue", "project": 42, "name": "x"})
        )

    assert str(excinfo.value) == (
        'Error executing tool create_custom_attribute: TaigaRestException: {"name": "Duplicated name"}'
    )
    assert not isinstance(excinfo.value, UnexpectedToolError)


@patch("taiga.mcp_server.server.get_client")
def test_call_tool_leaves_non_taiga_exceptions_to_the_sdk(mock_get_client):
    mock_get_client.return_value.me.side_effect = RuntimeError("secret internals")

    with pytest.raises(UnexpectedToolError) as excinfo:
        asyncio.run(server.mcp.call_tool("whoami", {}))

    assert str(excinfo.value) == "Error executing tool whoami"
    assert isinstance(excinfo.value.__cause__, RuntimeError)


@patch("taiga.mcp_server.server.get_client")
def test_protocol_call_surfaces_taiga_network_error(mock_get_client):
    # The stdio/protocol handler dispatches through MCPServer.call_tool too: check it end to end
    # with the SDK's in-process client.
    from mcp.client.client import Client

    mock_get_client.return_value.me.side_effect = TaigaNetworkError(
        "http://x", 400, "Network error (ReadTimeout)", "GET"
    )

    async def _call():
        async with Client(server.mcp) as client:
            return await client.call_tool("whoami", {})

    result = asyncio.run(_call())

    assert result.is_error
    assert result.content[0].text == "Error executing tool whoami: TaigaNetworkError: Network error (ReadTimeout)"


# --- 401 in static-token mode carries a renewal hint ---------------------------------------

_STATIC_HINT = (
    "token expired or invalid; static tokens cannot be renewed - "
    "restart with a fresh TAIGA_TOKEN or use TAIGA_USERNAME/TAIGA_PASSWORD"
)


def _active_client(on_unauthorized):
    client = MagicMock()
    client.raw_request.on_unauthorized = on_unauthorized
    return client


def _expired_401():
    return TaigaRestException("http://x/api/v1/users/me", 401, '{"detail": "Given token not valid"}', "GET")


@patch("taiga.mcp_server.server.get_client")
def test_call_tool_static_token_401_has_renewal_hint(mock_get_client):
    mock_get_client.return_value.me.side_effect = _expired_401()

    with patch("taiga.mcp_server.auth._client", _active_client(None)), pytest.raises(ToolError) as excinfo:
        asyncio.run(server.mcp.call_tool("whoami", {}))

    assert str(excinfo.value) == (
        f'Error executing tool whoami: TaigaRestException: {{"detail": "Given token not valid"}} ({_STATIC_HINT})'
    )


@patch("taiga.mcp_server.server._attachment_target")
def test_per_tool_wrapper_static_token_401_has_renewal_hint(mock_target):
    mock_target.side_effect = _expired_401()

    with patch("taiga.mcp_server.auth._client", _active_client(None)), pytest.raises(ToolError) as excinfo:
        asyncio.run(server.mcp.call_tool("list_attachments", {"entity_type": "issue", "project": 1, "ref": 2}))

    assert str(excinfo.value).endswith(f'TaigaRestException: {{"detail": "Given token not valid"}} ({_STATIC_HINT})')


def test_patch_wrapper_static_token_401_has_renewal_hint():
    resource = MagicMock(version=1)
    resource.patch.side_effect = _expired_401()

    with patch("taiga.mcp_server.auth._client", _active_client(None)), pytest.raises(ToolError, match="TAIGA_TOKEN"):
        server._patch(resource, {"subject": "x"})


def test_batch_error_row_static_token_401_has_renewal_hint():
    with patch("taiga.mcp_server.auth._client", _active_client(None)):
        row = server._batch_error({"entity_type": "issue", "ref": 1}, _expired_401())

    assert row["error"].endswith(f"({_STATIC_HINT})")


@patch("taiga.mcp_server.server.get_client")
def test_call_tool_password_mode_401_has_no_hint(mock_get_client):
    mock_get_client.return_value.me.side_effect = _expired_401()

    with patch("taiga.mcp_server.auth._client", _active_client(lambda: "t")), pytest.raises(ToolError) as excinfo:
        asyncio.run(server.mcp.call_tool("whoami", {}))

    assert "static tokens" not in str(excinfo.value)


@pytest.mark.parametrize(
    "exc",
    [
        TaigaRestException("http://x", 403, "forbidden", "GET"),
        TaigaNetworkError("http://x", 400, "Network error (ReadTimeout)", "GET"),
        RuntimeError("401"),
    ],
)
def test_describe_error_adds_hint_only_for_401(exc):
    with patch("taiga.mcp_server.auth._client", _active_client(None)):
        assert server._describe_error(exc) == f"{type(exc).__name__}: {exc}"


def test_describe_error_no_hint_before_client_is_built():
    with patch("taiga.mcp_server.auth._client", None):
        assert "static tokens" not in server._describe_error(_expired_401())


def test_call_tool_override_is_typed_like_the_base():
    import typing

    ours = typing.get_type_hints(server.TaigaMCPServer.call_tool)
    base = typing.get_type_hints(MCPServer.call_tool)

    assert ours["return"] == base["return"]
    assert ours["arguments"] == base["arguments"]
    assert typing.get_origin(typing.get_args(ours["context"])[0]) is typing.get_origin(
        typing.get_args(base["context"])[0]
    )
