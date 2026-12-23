import json
import logging
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

from config import Config
from validator import build_odata_eq_filter

logger = logging.getLogger("sac_assistant.sac_client")


class SACClientError(Exception):
    """Raised on safe, user-reportable SAC Data Export Service errors."""

    def __init__(self, message: str, status_code: int = 502, upstream_status: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code
        self.upstream_status = upstream_status


def _normalize_match_text(text: str) -> str:
    return "".join(ch for ch in (text or "").lower() if ch.isalnum())


class SACClient:
    """
    Strictly read-only (HTTPS GET only) client for SAP Analytics Cloud Data Export Service.
    All responses live temporarily in RAM for a single request and are never persisted or logged.
    """

    def __init__(self, config: Config, access_token: str):
        base = config.sac_base_url.rstrip("/")
        if not base.lower().startswith("https://"):
            raise SACClientError("SAC_BASE_URL must use HTTPS.", status_code=503)
        self._base_url = base
        self._namespace = config.sac_namespace
        self._timeout = config.request_timeout_sec
        self._access_token = access_token

    def _get(self, path: str, accept: str = "application/json") -> bytes:
        if not path.startswith("/"):
            raise SACClientError("Internal API path error.", status_code=500)
        url = f"{self._base_url}{path}"
        if not url.startswith(self._base_url + "/"):
            raise SACClientError("Blocked disallowed API URL.", status_code=403)

        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {self._access_token}",
                "Accept": accept,
            },
            method="GET",  # Hardcoded read-only GET
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as err:
            raise self._map_http_error(err.code) from err
        except Exception as err:
            logger.error("SAC GET connection error: %s", type(err).__name__)
            raise SACClientError(
                "Could not reach the SAP Analytics Cloud tenant.", status_code=502
            ) from err

    def _get_json(self, path: str) -> Dict[str, Any]:
        raw = self._get(path, accept="application/json")
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as err:
            raise SACClientError("Received invalid JSON from SAC.", status_code=502) from err
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _map_http_error(status: int) -> SACClientError:
        messages = {
            400: "Invalid query parameters for the requested SAC model or dimension.",
            401: "Authentication with SAC failed. Check or refresh your access token.",
            403: "You do not have permission to access this SAC resource.",
            404: (
                "The requested SAC model or dimension was not found, Restricted Export may be "
                "enabled, or Data Export Service is unavailable on this tenant."
            ),
            429: "SAC API rate limit reached. Please retry shortly.",
        }
        msg = messages.get(status, f"SAP Analytics Cloud service returned HTTP {status}.")
        http_status = status if status in (400, 401, 403, 404, 429) else 502
        return SACClientError(msg, status_code=http_status, upstream_status=status)

    # ---- Step 1: Administration Service -> List Providers ----

    def list_providers(self) -> List[Dict[str, str]]:
        ns_encoded = urllib.parse.quote(self._namespace, safe="")
        path = f"/administration/Namespaces(NamespaceID='{ns_encoded}')/Providers"
        data = self._get_json(path)
        items = data.get("value", [])
        providers: List[Dict[str, str]] = []
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                providers.append(
                    {
                        "ProviderID": str(item.get("ProviderID", "")),
                        "ProviderName": str(item.get("ProviderName", "")),
                        "Description": str(item.get("Description", "")),
                        "NamespaceID": str(item.get("NamespaceID", self._namespace)),
                    }
                )
        return providers

    def resolve_provider(self, model_name: str) -> Dict[str, str]:
        providers = self.list_providers()
        target = _normalize_match_text(model_name)

        exact_matches = [
            p
            for p in providers
            if _normalize_match_text(p["ProviderID"]) == target
            or _normalize_match_text(p["ProviderName"]) == target
            or _normalize_match_text(p["Description"]) == target
        ]
        if len(exact_matches) == 1:
            return exact_matches[0]
        if len(exact_matches) > 1:
            raise SACClientError(
                f"Multiple SAC models matched '{model_name}'. Please specify the exact ProviderID.",
                status_code=400,
            )

        partial_matches = [
            p
            for p in providers
            if target in _normalize_match_text(p["ProviderName"])
            or target in _normalize_match_text(p["Description"])
        ]
        if len(partial_matches) == 1:
            return partial_matches[0]
        if len(partial_matches) > 1:
            raise SACClientError(
                f"Multiple SAC models partially matched '{model_name}'. Please be more specific.",
                status_code=400,
            )

        raise SACClientError(
            f"No accessible SAC model matching '{model_name}' was found in Data Export Service.",
            status_code=404,
        )

    # ---- Step 2: Provider $metadata (EDMX XML parsed in RAM only) ----

    def get_model_schema(self, provider_id: str) -> Dict[str, Any]:
        ns_encoded = urllib.parse.quote(self._namespace, safe="")
        pid_encoded = urllib.parse.quote(provider_id, safe="")
        raw_xml = self._get(
            f"/providers/{ns_encoded}/{pid_encoded}/$metadata",
            accept="application/xml, text/xml",
        )
        return _parse_edmx_metadata(raw_xml)

    def resolve_dimension_entity_set(
        self, schema: Dict[str, Any], dimension_name: str
    ) -> Dict[str, Any]:
        target = _normalize_match_text(dimension_name)
        master_sets = [
            es
            for es in schema.get("entity_sets", [])
            if es["name"].endswith("Master") and not es["name"].endswith("MasterWithHierarchy")
        ]

        for es in master_sets:
            base_name = es["name"][: -len("Master")]
            if _normalize_match_text(base_name) == target or _normalize_match_text(es["name"]) == target:
                return es

        partial = [
            es for es in master_sets if target in _normalize_match_text(es["name"][: -len("Master")])
        ]
        if len(partial) == 1:
            return partial[0]
        if len(partial) > 1:
            raise SACClientError(
                f"Multiple dimensions matched '{dimension_name}'. Please specify the exact dimension ID.",
                status_code=400,
            )

        raise SACClientError(
            f"Local master data entity set for dimension '{dimension_name}' was not found in model metadata.",
            status_code=404,
        )

    # ---- Step 3: Read-only member properties lookup (e.g., PR001) ----

    def get_member_properties(
        self, provider_id: str, entity_set_name: str, key_field: str, member_id: str
    ) -> List[Dict[str, Any]]:
        ns_encoded = urllib.parse.quote(self._namespace, safe="")
        pid_encoded = urllib.parse.quote(provider_id, safe="")
        es_encoded = urllib.parse.quote(entity_set_name, safe="")
        odata_filter = build_odata_eq_filter(key_field, member_id)
        path = f"/providers/{ns_encoded}/{pid_encoded}/{es_encoded}?$filter={odata_filter}"
        data = self._get_json(path)
        values = data.get("value", [])
        return [row for row in values if isinstance(row, dict)] if isinstance(values, list) else []

    # ---- Step 4: Read-only capped FactData query ----

    def get_fact_data(
        self,
        provider_id: str,
        top: int,
        select_fields: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        ns_encoded = urllib.parse.quote(self._namespace, safe="")
        pid_encoded = urllib.parse.quote(provider_id, safe="")
        query_parts = [f"$top={int(top)}"]
        if select_fields:
            safe_select = ",".join(urllib.parse.quote(f, safe="") for f in select_fields)
            query_parts.append(f"$select={safe_select}")
        path = f"/providers/{ns_encoded}/{pid_encoded}/FactData?{'&'.join(query_parts)}"
        data = self._get_json(path)
        values = data.get("value", [])
        return [row for row in values if isinstance(row, dict)] if isinstance(values, list) else []


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _parse_edmx_metadata(raw_xml: bytes) -> Dict[str, Any]:
    """Parse OData EDMX XML in memory to extract EntitySets, Keys, and Properties."""
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError as err:
        raise SACClientError("Could not parse SAC model $metadata XML.", status_code=502) from err

    entity_types: Dict[str, Dict[str, Any]] = {}
    entity_sets: List[Dict[str, Any]] = []

    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag == "EntityType":
            type_name = elem.attrib.get("Name", "")
            keys: List[str] = []
            properties: List[Dict[str, str]] = []
            for child in elem:
                ctag = _local_tag(child.tag)
                if ctag == "Key":
                    for prop_ref in child:
                        if _local_tag(prop_ref.tag) == "PropertyRef":
                            ref_name = prop_ref.attrib.get("Name", "")
                            if ref_name:
                                keys.append(ref_name)
                elif ctag == "Property":
                    prop_name = child.attrib.get("Name", "")
                    if prop_name:
                        properties.append(
                            {
                                "name": prop_name,
                                "type": child.attrib.get("Type", ""),
                            }
                        )
            if type_name:
                entity_types[type_name] = {"keys": keys, "properties": properties}
        elif tag == "EntitySet":
            es_name = elem.attrib.get("Name", "")
            es_type_full = elem.attrib.get("EntityType", "")
            es_type_short = es_type_full.rsplit(".", 1)[-1]
            if es_name:
                entity_sets.append({"name": es_name, "entity_type": es_type_short})

    for es in entity_sets:
        info = entity_types.get(es["entity_type"], {"keys": [], "properties": []})
        es["keys"] = info["keys"]
        es["properties"] = info["properties"]

    return {"entity_sets": entity_sets}
