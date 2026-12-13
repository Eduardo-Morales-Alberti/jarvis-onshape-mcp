"""Compact view of a Part Studio's /featurespecs (standard + imported features).

Used to build `raw` features for build_features with the right parameter ids,
types and enum options instead of guessing them.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# keys that only matter to the Onshape UI
_DROP = {"iconUri", "icon", "description", "descriptionImageUri", "uiHints", "uiHint",
         "tooltip", "localizedName", "stringValue", "helpUri", "thumbnail"}


def _prune(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _prune(x) for k, x in v.items() if k not in _DROP and x not in (None, "", [], {})}
    if isinstance(v, list):
        return [_prune(x) for x in v]
    return v


def summarize_specs(resp: Dict[str, Any], feature_types: Optional[List[str]]) -> Dict[str, Any]:
    specs = resp.get("featureSpecs") or []
    if not feature_types:
        return {"featureTypes": sorted({s.get("featureType", "") for s in specs if s.get("featureType")})}
    wanted = {t.lower() for t in feature_types}
    out: Dict[str, Any] = {}
    for spec in specs:
        ft = spec.get("featureType", "")
        if ft.lower() not in wanted:
            continue
        out[ft] = {
            "featureTypeName": spec.get("featureTypeName"),
            "parameters": [_prune(p) for p in spec.get("parameters") or []],
        }
    missing = sorted(wanted - {k.lower() for k in out})
    if missing:
        out["_missing"] = missing
    return out


async def get_feature_specs(client: Any, document_id: str, workspace_id: str, element_id: str,
                            feature_types: Optional[List[str]] = None) -> Dict[str, Any]:
    path = f"/api/v9/partstudios/d/{document_id}/w/{workspace_id}/e/{element_id}/featurespecs"
    resp = await client.get(path)
    return summarize_specs(resp if isinstance(resp, dict) else {}, feature_types)
