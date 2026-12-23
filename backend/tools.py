from typing import Any, Callable, Dict, List, Tuple

import formatter
from sac_client import SACClient, SACClientError

# Read-only tool declarations sent to Gemini for INTENT UNDERSTANDING ONLY.
# No SAC data, metadata, or business values are ever returned to Gemini.
TOOL_DECLARATIONS: List[Dict[str, Any]] = [
    {
        "name": "list_sac_models",
        "description": "List available SAP Analytics Cloud (SAC) models exposed via Data Export Service.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
    {
        "name": "get_model_metadata",
        "description": "Retrieve the structural metadata (entity sets, keys, and property counts) for a specific SAC model.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "model_name": {
                    "type": "STRING",
                    "description": "Name or ID of the SAC model, e.g. 'Sales Model'.",
                }
            },
            "required": ["model_name"],
        },
    },
    {
        "name": "get_dimension_properties",
        "description": "List the available properties/attributes and key fields of a dimension inside an SAC model.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "model_name": {
                    "type": "STRING",
                    "description": "Name or ID of the SAC model, e.g. 'Sales Model'.",
                },
                "dimension_name": {
                    "type": "STRING",
                    "description": "Name or ID of the dimension, e.g. 'Product'.",
                },
            },
            "required": ["model_name", "dimension_name"],
        },
    },
    {
        "name": "get_member_properties",
        "description": "Retrieve the live properties of one specific dimension member (for example product PR001) in an SAC model.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "model_name": {
                    "type": "STRING",
                    "description": "Name or ID of the SAC model, e.g. 'Sales Model'.",
                },
                "dimension_name": {
                    "type": "STRING",
                    "description": "Name or ID of the dimension, e.g. 'Product'.",
                },
                "member_id": {
                    "type": "STRING",
                    "description": "Exact dimension member ID to look up, e.g. 'PR001'.",
                },
            },
            "required": ["model_name", "dimension_name", "member_id"],
        },
    },
    {
        "name": "get_analytical_data",
        "description": "Retrieve a limited read-only sample of permitted analytical FactData rows from an SAC model when explicitly requested.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "model_name": {
                    "type": "STRING",
                    "description": "Name or ID of the SAC model.",
                },
                "select_fields": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Optional list of exact column names to select.",
                },
                "top": {
                    "type": "INTEGER",
                    "description": "Maximum number of rows to retrieve (server-capped).",
                },
            },
            "required": ["model_name"],
        },
    },
]


def _handle_list_models(client: SACClient, _params: Dict[str, Any]) -> Tuple[str, int]:
    providers = client.list_providers()
    return formatter.format_models(providers), len(providers)


def _handle_model_metadata(client: SACClient, params: Dict[str, Any]) -> Tuple[str, int]:
    provider = client.resolve_provider(params["model_name"])
    schema = client.get_model_schema(provider["ProviderID"])
    return formatter.format_model_metadata(provider, schema), len(schema.get("entity_sets", []))


def _handle_dimension_properties(client: SACClient, params: Dict[str, Any]) -> Tuple[str, int]:
    provider = client.resolve_provider(params["model_name"])
    schema = client.get_model_schema(provider["ProviderID"])
    entity_set = client.resolve_dimension_entity_set(schema, params["dimension_name"])
    return formatter.format_dimension_properties(provider, entity_set), len(
        entity_set.get("properties", [])
    )


def _handle_member_properties(client: SACClient, params: Dict[str, Any]) -> Tuple[str, int]:
    provider = client.resolve_provider(params["model_name"])
    schema = client.get_model_schema(provider["ProviderID"])
    entity_set = client.resolve_dimension_entity_set(schema, params["dimension_name"])
    keys = entity_set.get("keys", [])
    if not keys:
        raise SACClientError(
            f"Metadata for {entity_set['name']} did not declare a key field.",
            status_code=502,
        )
    key_field = keys[0]
    rows = client.get_member_properties(
        provider["ProviderID"],
        entity_set["name"],
        key_field,
        params["member_id"],
    )
    return (
        formatter.format_member_properties(
            provider, entity_set["name"], params["member_id"], rows
        ),
        len(rows),
    )


def _handle_analytical_data(client: SACClient, params: Dict[str, Any]) -> Tuple[str, int]:
    provider = client.resolve_provider(params["model_name"])
    rows = client.get_fact_data(
        provider["ProviderID"],
        top=params["top"],
        select_fields=params.get("select_fields") or None,
    )
    return formatter.format_analytical_data(provider, rows), len(rows)


ToolHandler = Callable[[SACClient, Dict[str, Any]], Tuple[str, int]]

TOOL_HANDLERS: Dict[str, ToolHandler] = {
    "list_sac_models": _handle_list_models,
    "get_model_metadata": _handle_model_metadata,
    "get_dimension_properties": _handle_dimension_properties,
    "get_member_properties": _handle_member_properties,
    "get_analytical_data": _handle_analytical_data,
}


def execute_read_only_tool(
    tool_name: str, client: SACClient, validated_params: Dict[str, Any]
) -> Tuple[str, int]:
    handler = TOOL_HANDLERS.get(tool_name)
    if handler is None:
        raise SACClientError(f"Tool '{tool_name}' is not registered.", status_code=403)
    return handler(client, validated_params)
