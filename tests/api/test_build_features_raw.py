"""build_features: raw op, {{ref}} substitution, $eval ids, extraParameters, resume."""
from unittest.mock import AsyncMock, patch

import pytest

from onshape_mcp.api import build_features as bf
from onshape_mcp.api.feature_apply import FeatureApplyResult


def _ok(fid):
    return FeatureApplyResult(ok=True, status="OK", feature_id=fid, feature_name="f", feature_type="x")


@pytest.mark.asyncio
async def test_raw_ref_eval_and_scope():
    client = AsyncMock()
    client.post.return_value = {"result": {"btType": "BTFSValueArray", "value": [
        {"btType": "BTFSValueString", "value": "JHD"}]}}
    sent = []

    async def fake_apply(_c, _d, _w, _e, payload, **_k):
        sent.append(payload)
        return _ok("F%d" % len(sent))

    with patch.object(bf, "apply_feature_and_check", fake_apply):
        out = await bf.build_features(client, "d", "w", "e", [
            {"op": "raw", "ref": "pl", "feature": {"featureType": "cPlane", "name": "P", "parameters": []}},
            {"op": "extrude", "sketchFeatureId": "Fsk", "depth": 3, "operationType": "ADD",
             "extraParameters": [{"parameterId": "booleanScope", "queries": [
                 {"deterministicIds": {"$eval": 'qCreatedBy(makeId("{{pl}}"), EntityType.BODY)'}}]}]},
        ], compact=True)
    assert out["ok"] and out["results"] == []
    assert sent[0]["feature"]["btType"] == "BTMFeature-134"
    scope = [p for p in sent[1]["feature"]["parameters"] if p["parameterId"] == "booleanScope"][0]
    assert scope["queries"][0]["deterministicIds"] == ["JHD"]
    assert 'makeId("F1")' in client.post.call_args.kwargs["data"]["script"]


@pytest.mark.asyncio
async def test_resume_and_unresolved_ref():
    with patch.object(bf, "apply_feature_and_check", AsyncMock(return_value=_ok("F9"))) as ap:
        out = await bf.build_features(AsyncMock(), "d", "w", "e", [
            {"op": "raw", "feature": {"featureType": "x"}},
            {"op": "raw", "name": "{{a}}", "feature": {"featureType": "x"}},
            {"op": "raw", "name": "{{missing}}", "feature": {"featureType": "x"}},
        ], initial_refs={"a": "Fa"}, from_index=1)
    assert ap.await_count == 1
    assert ap.await_args_list[0].args[4]["feature"]["name"] == "Fa"
    assert out["failed_at_index"] == 2 and "unresolved ref" in out["results"][-1]["error_message"]


@pytest.mark.asyncio
async def test_client_retries_on_429():
    import httpx
    from onshape_mcp.api.client import OnshapeClient
    calls = []

    async def method(url, **kw):
        calls.append(url)
        return httpx.Response(429 if len(calls) < 3 else 200, headers={"Retry-After": "0"}, json={})

    with patch("onshape_mcp.api.client.asyncio.sleep", AsyncMock()):
        resp = await OnshapeClient._send(OnshapeClient.__new__(OnshapeClient), method, "u")
    assert resp.status_code == 200 and len(calls) == 3


@pytest.mark.asyncio
async def test_client_gives_up_on_long_retry_after():
    import httpx
    from onshape_mcp.api.client import OnshapeClient
    calls = []

    async def method(url, **kw):
        calls.append(url)
        return httpx.Response(429, headers={"Retry-After": "450", "X-Rate-Limit-Remaining": "0"}, json={})

    sleep = AsyncMock()
    with patch("onshape_mcp.api.client.asyncio.sleep", sleep):
        resp = await OnshapeClient._send(OnshapeClient.__new__(OnshapeClient), method, "u")
    assert resp.status_code == 429 and len(calls) == 1 and sleep.await_count == 0
    err = httpx.HTTPStatusError("429", request=httpx.Request("POST", "http://x"), response=resp)
    msg = bf._describe_exception(err)
    assert "Retry-After: 450" in msg and "X-Rate-Limit-Remaining: 0" in msg


@pytest.mark.asyncio
async def test_plane_query_rejected_and_eval_cached():
    client = AsyncMock()
    client.post.return_value = {"result": {"btType": "BTFSValueArray", "value": [
        {"btType": "BTFSValueString", "value": "JX"}]}}
    with patch.object(bf, "apply_feature_and_check", AsyncMock(return_value=_ok("F1"))):
        out = await bf.build_features(client, "d", "w", "e", [
            {"op": "raw", "name": "a", "feature": {"featureType": "x", "p": {"$eval": "q"}}},
            {"op": "raw", "name": "b", "feature": {"featureType": "x", "p": {"$eval": "q"}}},
            {"op": "sketch", "planeQuery": {}, "entities": [{"type": "circle", "center": [0, 0], "radius": 1}]}])
    assert client.post.await_count == 1
    assert out["failed_at_index"] == 2 and "planeQuery" in out["results"][-1]["error_message"]


@pytest.mark.asyncio
async def test_delete_op():
    client = AsyncMock()
    with patch.object(bf.PartStudioManager, "delete_feature", AsyncMock(return_value={})) as d:
        out = await bf.build_features(client, "d", "w", "e", [{"op": "delete", "featureId": "Fx"}])
    assert out["ok"] and d.await_args.args[-1] == "Fx"


def test_feature_specs_summary():
    from onshape_mcp.api.feature_specs import summarize_specs
    resp = {"featureSpecs": [
        {"featureType": "helix", "featureTypeName": "Helix", "iconUri": "x",
         "parameters": [{"parameterId": "revolutions", "btType": "BTParameterSpecQuantity-173", "uiHints": [1]}]},
        {"featureType": "sweep", "parameters": []}]}
    assert summarize_specs(resp, None) == {"featureTypes": ["helix", "sweep"]}
    out = summarize_specs(resp, ["Helix", "loft"])
    assert out["helix"]["parameters"] == [{"parameterId": "revolutions", "btType": "BTParameterSpecQuantity-173"}]
    assert out["_missing"] == ["loft"]
