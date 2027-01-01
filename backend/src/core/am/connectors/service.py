from datetime import UTC, datetime

from bson.objectid import ObjectId
from fastapi import HTTPException
from pydantic import BaseModel
from pydantic_mongo import PydanticObjectId

from src.common.context_vars.session_context import get_session_id
from src.common.context_vars.user_context import get_user, get_user_laui
from src.common.exceptions import InvalidArgumentError
from src.common.utils import ensure_object_id
from src.core.am.connectors.api_request import ConnectorConnectRequest
from src.core.api.common import PaginationRequest
from src.core.catalog.api_request import (
    BaseCreateItemRequest,
    SearchItemsFilter,
    SearchItemsProjection,
    SearchRequest,
)
from src.core.catalog.item.schema import Item
from src.core.catalog.orchestrator import ItemOrchestrator

_OP_PROJECTION = ["name", "connection", "category"]
_SECRET_HINTS = ("token", "secret", "password", "apikey", "api_key")
_ACRONYMS = {"url", "api", "jql", "id", "ssl", "jira", "ssh", "uri"}
_INVOKE_AGENT_ACTION_NAME = "LeastActionInvokeAgent"


class CreateConnectorItems(BaseModel):
    workflow_folder_laui: PydanticObjectId
    connection_folder_laui: PydanticObjectId
    operator: Item
    team: Item


class ConnectorService:
    def __init__(self, item_orchestrator: ItemOrchestrator) -> None:
        self.item_orchestrator = item_orchestrator

    async def get_connectors(self):
        ops = (
            await self.item_orchestrator.search(
                request=SearchRequest(
                    item_filter=SearchItemsFilter(
                        item_type="operator", contains=["connection._connector"]
                    ),
                    projection=SearchItemsProjection(include=_OP_PROJECTION),
                    pagination=PaginationRequest(per_page=200),
                )
            )
        ).items
        out = []
        for op in ops:
            conn = op.connection
            meta, fields = self.render_form(conn)
            out.append(
                {
                    "operator_laui": str(op.laui),
                    "item_type": op.item_type,
                    "display_name": meta.get("display_name") or op.name,
                    "target": meta.get("target") or "requests",
                    "default_cron": meta.get("default_cron") or "0 * * * *",
                    "fields": fields,
                    "individual": any(
                        field.get("key") == "type" and field.get("default") == "individual"
                        for field in fields
                    ),
                }
            )
        return out

    def _humanize(self, key: str) -> str:
        return " ".join(
            w.upper() if w.lower() in _ACRONYMS else w.capitalize()
            for w in key.replace("_", " ").split()
        )

    def _infer_type(self, key: str) -> str:
        k = key.lower()
        if any(h in k for h in _SECRET_HINTS) or k.endswith("key"):
            return "password"
        if "url" in k or k.endswith("site") or "host" in k:
            return "url"
        return "text"

    def render_form(self, connection: dict) -> tuple[dict, list[dict]]:
        """Return ``(connector_meta, fields)`` for an operator's ``connection`` template."""
        meta = dict((connection or {}).get("_connector") or {})
        fields: list[dict] = []
        for key, val in (connection or {}).items():
            if key.startswith("_"):
                continue
            if isinstance(val, dict):
                field = {
                    "key": key,
                    "label": val.get("label") or self._humanize(key),
                    "type": val.get("type") or self._infer_type(key),
                    "required": bool(val.get("required", False)),
                    "placeholder": val.get("placeholder"),
                    "help": val.get("help"),
                    "help_url": val.get("help_url"),
                    "default": val.get("default", ""),
                    "options": val.get("options"),
                    "destination": val.get("destination", "connection"),
                }
                # An OAuth field (``type: "oauth"``) is rendered as a "Connect with
                # <provider>" button, not a text input. Carry the provider + scopes
                # through so the frontend can start the consent flow.
                if field["type"] == "oauth":
                    field["provider"] = val.get("provider") or "google"
                    field["scopes"] = list(val.get("scopes") or [])
                # A Drive-picker field (``type: "drive_picker"``) is rendered as a
                # "Choose folders" button backed by Google Picker, using the access
                # token from the OAuth field named by ``auth_field``.
                if field["type"] == "drive_picker":
                    field["auth_field"] = val.get("auth_field") or "google_auth"
                # A OneDrive-picker field (``type: "onedrive_picker"``) is rendered as a
                # "Choose files or folders" button backed by the OneDrive File Picker v8,
                # using the OAuth field named by ``auth_field`` to mint the SharePoint/Graph
                # tokens it needs.
                if field["type"] == "onedrive_picker":
                    field["auth_field"] = val.get("auth_field") or "microsoft_auth"
                fields.append(field)
            else:
                fields.append(
                    {
                        "key": key,
                        "label": self._humanize(key),
                        "type": self._infer_type(key),
                        "required": False,
                        "default": val if isinstance(val, str) else "",
                        "destination": "connection",
                    }
                )
        return meta, fields

    async def connect_connector(self, request: ConnectorConnectRequest) -> dict:
        """Save a ``connection.<type>`` in ``<team>/Connections`` + a scheduled sync task in
        ``<team>/Automations`` for the given operator item. Shared by the Connect-a-tool wizard
        and by callers that auto-provision a connection without a wizard round trip. Returns
        ``{connection_laui, task_laui, task_error, team_laui}``."""

        connector_items = await self._ensure_item_types_and_folders_exist(request)

        conn_laui, task_laui = await self._create_connection_and_task(request, connector_items)

        # run the task
        await self.item_orchestrator.create_run_task(
            BaseCreateItemRequest(item_type="task", **{"item_laui": task_laui})
        )

        return {
            "connection_laui": str(conn_laui),
            "task_laui": str(task_laui),
            "team_laui": str(request.team_laui),
        }

    async def _ensure_item_types_and_folders_exist(
        self, request: ConnectorConnectRequest
    ) -> CreateConnectorItems:
        operator = await self.item_orchestrator.catalog_service.find_item(request.operator_laui)
        if not (operator.item_type == "operator" or operator.item_type.startswith("operator.")):
            raise InvalidArgumentError("the item_type of the operator_laui item should be operator")

        team = await self.item_orchestrator.catalog_service.find_item(request.team_laui)
        if not (team.item_type == "folder.agent_team"):
            raise InvalidArgumentError(
                "the item_type of the team_laui item should be folder.agent_team"
            )
        project_laui, account_laui = team.project_laui, team.account_laui

        username = get_user().username
        user_folder_laui = None

        if request.individual:
            user_folder_laui = (
                await self.item_orchestrator.search_item(
                    SearchRequest(
                        item_filter=SearchItemsFilter(name=username, item_type="folder.user"),
                        projection=SearchItemsProjection(
                            include=["name", "account_laui", "project_laui"]
                        ),
                    )
                )
            ).laui

        conn_folder = await self.item_orchestrator.ensure_item_exists(
            BaseCreateItemRequest(
                **{
                    "name": "Connections",
                    "item_type": "folder.connection",
                    "parent_laui": ObjectId(user_folder_laui)
                    if request.individual
                    else request.team_laui,
                    "project_laui": None if request.individual else project_laui,
                    "account_laui": account_laui,
                }
            )
        )

        wf_folder = await self.item_orchestrator.ensure_item_exists(
            BaseCreateItemRequest(
                **{
                    "name": "Automations",
                    "item_type": "folder.workflow",
                    "parent_laui": request.team_laui,
                    "project_laui": project_laui,
                    "account_laui": account_laui,
                }
            )
        )

        return CreateConnectorItems(
            team=team,
            operator=operator,
            connection_folder_laui=conn_folder,
            workflow_folder_laui=wf_folder,
        )

    async def _get_connection_content_and_task_payload_and_agent_rules(
        self, request: ConnectorConnectRequest, connector_items: CreateConnectorItems
    ) -> tuple[dict, dict, list[dict[str, str]]]:
        content = dict(request.content.get("connection") or {})
        payload = dict(request.content.get("payload") or {})

        operator = connector_items.operator

        conn_subtype = str(operator.item_type).split(".", 1)[-1].lower()  # operator.Jira -> jira

        am_metadata_destination = payload if request.individual else content

        _tags = sorted({str(x).strip() for x in (request.tags or []) if str(x).strip()})
        if _tags:
            am_metadata_destination["_am_tags"] = _tags

        # After-sync agent rules the user chose — kept on the connection for display/edit and
        # (below) wired into the sync task as a post_action. Drop blank/incomplete rows.
        agent_rules = [
            {"subtext": r.subtext.strip(), "agent_laui": str(r.agent_laui).strip()}
            for r in (request.agent_rules or [])
            if r.subtext.strip() and str(r.agent_laui).strip()
        ]
        if agent_rules:
            am_metadata_destination["_am_agent_rules"] = agent_rules
            am_metadata_destination["_am_agent_rule_mode"] = request.agent_rule_mode

        am_metadata_destination["_am_team"] = connector_items.team.laui

        return content, payload, agent_rules

    async def _create_connection_and_task(
        self, request: ConnectorConnectRequest, connector_items: CreateConnectorItems
    ) -> tuple[PydanticObjectId, PydanticObjectId]:
        """
        creates the connection and the task
        """
        operator = connector_items.operator
        team = connector_items.team
        project_laui = team.project_laui
        account_laui = team.account_laui
        conn_folder = connector_items.connection_folder_laui
        wf_folder = connector_items.workflow_folder_laui

        meta, _ = self.render_form(operator.connection or {})
        conn_subtype = str(operator.item_type).split(".", 1)[-1].lower()  # operator.Jira -> jira
        display = meta.get("display_name") or conn_subtype

        (
            content,
            payload,
            agent_rules,
        ) = await self._get_connection_content_and_task_payload_and_agent_rules(
            request, connector_items
        )

        connection_payload = {
            "item_type": f"connection.{conn_subtype}",
            "name": request.name or f"{display} connection".strip()[:240],
            "parent_laui": conn_folder,
            "project_laui": None if request.individual else project_laui,
            "account_laui": account_laui,
            "content": content,
            "team_laui": ObjectId(team.laui) if not request.individual else None,
        }
        res = await self.item_orchestrator.create_item(BaseCreateItemRequest(**connection_payload))
        conn_laui = res.item_laui

        frequency = (request.frequency or meta.get("default_cron") or "0 * * * *").strip()
        task_payload = {
            "item_type": "task",
            "name": f"{display} sync - {get_user().username}" if request.individual else "",
            "parent_laui": wf_folder,
            "project_laui": project_laui,
            "account_laui": account_laui,
            "operator_laui": request.operator_laui,
            "connection_laui": conn_laui,
            "frequency": frequency,
            "inherit": not request.individual,
            "access_patch": {"add": {"owners": {f"U{get_user_laui()}": ""}}}
            if request.individual
            else {},
            "payload": payload,
            "team_laui": request.team_laui,
        }
        if frequency != "ADHOC":  # the task schema rejects start_date on ADHOC tasks
            task_payload["start_date"] = datetime.now(UTC).isoformat()
        # Post-sync agent routing: run LeastActionInvokeAgent after every sync, passing the
        # subtext→agent rules. It reads the cards this run created and invokes the matched
        # agents (per_email or batched), exactly like the inbox Execute button.
        if agent_rules:
            invoke_action_laui = (
                await self.item_orchestrator.search_item(
                    request=SearchRequest(
                        item_filter=SearchItemsFilter(
                            name=_INVOKE_AGENT_ACTION_NAME, item_type="action"
                        )
                    )
                )
            ).laui
            if invoke_action_laui:
                task_payload["actions"] = {
                    "post_actions": [
                        {
                            "laui": invoke_action_laui,
                            "name": _INVOKE_AGENT_ACTION_NAME,
                            "action_variables": {
                                "team_laui": str(request.team_laui),
                                "source": conn_subtype,
                                "conditions": agent_rules,
                                "mode": request.agent_rule_mode,
                            },
                        }
                    ]
                }
        task_res = await self.item_orchestrator.create_run_task(
            BaseCreateItemRequest(**task_payload)
        )

        if not request.individual:
            content["_am_task"] = ObjectId(task_res.item_laui)
            content["_am_connection"] = str(conn_laui)
            connection_payload["content"] = content
            await self.item_orchestrator.create_item(BaseCreateItemRequest(**connection_payload))

        return ObjectId(conn_laui), ObjectId(task_res.item_laui)

    async def run_connector(self, connection_laui: PydanticObjectId):
        """ "Sync now" — run the connection's existing sync task ad-hoc (the single execution path)."""
        conn = await self.item_orchestrator.catalog_service.find_item(connection_laui)
        task_laui = (conn.content or {}).get("_am_task")
        if not task_laui:
            raise HTTPException(status_code=400, detail="this connection has no sync task")
        res = await self.item_orchestrator.create_run_task(
            BaseCreateItemRequest(item_type="task", item_laui=ensure_object_id(task_laui))
        )
        return {"task_laui": str(task_laui), "run": res, "session_id": get_session_id()}

    async def get_connector_status(self, connection_laui: PydanticObjectId) -> dict:
        conn = await self.item_orchestrator.catalog_service.find_item(connection_laui)
        task_laui = (conn.content or {}).get("_am_task")
        if not task_laui:
            return {"state": None, "session_id": get_session_id()}
        task = await self.item_orchestrator.catalog_service.find_item(task_laui)
        return {
            "task_laui": str(task_laui),
            "state": task.state,
            "last_run_output": task.last_run_output,
            "last_run_date": task.last_run_date,
            "session_id": get_session_id(),
        }


from fastapi import Request


def get_connector_service(request: Request) -> ConnectorService:
    return request.app.state.connector_service
