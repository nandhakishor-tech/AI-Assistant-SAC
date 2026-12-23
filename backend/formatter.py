from typing import Any, Dict, List


def format_models(providers: List[Dict[str, str]]) -> str:
    if not providers:
        return "No accessible SAC models were returned by Data Export Service."
    lines = [f"Available SAC models ({len(providers)}):"]
    for p in providers:
        name = p.get("ProviderName") or p.get("ProviderID")
        pid = p.get("ProviderID", "")
        desc = p.get("Description", "")
        line = f"- {name} (ID: {pid})"
        if desc and desc != name:
            line += f" — {desc}"
        lines.append(line)
    return "\n".join(lines)


def format_model_metadata(provider: Dict[str, str], schema: Dict[str, Any]) -> str:
    name = provider.get("ProviderName") or provider.get("ProviderID")
    entity_sets = schema.get("entity_sets", [])
    if not entity_sets:
        return f"No entity sets were found in metadata for '{name}'."

    lines = [f"Metadata for '{name}' (ID: {provider.get('ProviderID')}):"]
    for es in entity_sets:
        keys = ", ".join(es.get("keys", [])) or "none"
        prop_count = len(es.get("properties", []))
        lines.append(f"- {es['name']} (Key: {keys}, Properties: {prop_count})")
    return "\n".join(lines)


def format_dimension_properties(
    provider: Dict[str, str], entity_set: Dict[str, Any]
) -> str:
    model_name = provider.get("ProviderName") or provider.get("ProviderID")
    keys = set(entity_set.get("keys", []))
    props = entity_set.get("properties", [])
    if not props:
        return f"No properties found for '{entity_set['name']}' in '{model_name}'."

    lines = [f"Properties for {entity_set['name']} in '{model_name}':"]
    for prop in props:
        suffix = " [Key]" if prop["name"] in keys else ""
        ptype = f" ({prop['type']})" if prop.get("type") else ""
        lines.append(f"- {prop['name']}{ptype}{suffix}")
    return "\n".join(lines)


def format_member_properties(
    provider: Dict[str, str],
    entity_set_name: str,
    member_id: str,
    rows: List[Dict[str, Any]],
) -> str:
    model_name = provider.get("ProviderName") or provider.get("ProviderID")
    if not rows:
        # Neutral message: never reveal whether member is missing vs. DAC-restricted
        return (
            f"No accessible member '{member_id}' was found in {entity_set_name} "
            f"for '{model_name}' (either it does not exist or you lack permission to view it)."
        )

    lines = [f"Properties of '{member_id}' in {entity_set_name} ({model_name}):"]
    for idx, row in enumerate(rows):
        if len(rows) > 1:
            lines.append(f"\nRecord {idx + 1}:")
        for key, value in row.items():
            if key.startswith("@odata."):
                continue
            display_val = "" if value is None else str(value)
            lines.append(f"- {key}: {display_val}")
    return "\n".join(lines)


def format_analytical_data(provider: Dict[str, str], rows: List[Dict[str, Any]]) -> str:
    model_name = provider.get("ProviderName") or provider.get("ProviderID")
    if not rows:
        return f"No accessible FactData rows were returned for '{model_name}'."

    lines = [f"Permitted FactData for '{model_name}' (showing {len(rows)} row(s)):"]
    for idx, row in enumerate(rows, start=1):
        pairs = [f"{k}={v}" for k, v in row.items() if not k.startswith("@odata.")]
        lines.append(f"{idx}. " + ", ".join(pairs))
    return "\n".join(lines)
