"""Chat API — Bedrock streaming + per-account conversation history.

Storage model (one DDB table `tokenburner-chat`):
  pk = conv#<account-name>   sk = msg#<ts>#<uuid>    → one message
  attributes: role ("user" | "assistant"), content, created_at

Routes (all require shared API-key auth):
  GET  /api/chat/history      → last 50 messages for this account
  POST /api/chat/send         → append user message, stream assistant reply over SSE
  POST /api/chat/reset        → delete all messages for this account
"""

import json
import os
import time
import uuid

import boto3
from boto3.dynamodb.conditions import Key
from flask import Blueprint, Response, jsonify, request, stream_with_context

from auth import require_auth

chat_bp = Blueprint("chat_bp", __name__)

CHAT_TABLE = os.environ.get("CHAT_TABLE", "tokenburner-chat")
BEDROCK_MODEL = os.environ.get("BEDROCK_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
AWS_REGION = os.environ.get("AWS_REGION", "us-west-2")

_ddb = None
_bedrock = None
HISTORY_LIMIT = 50


def _table():
    global _ddb
    if _ddb is None:
        _ddb = boto3.resource("dynamodb", region_name=AWS_REGION)
    return _ddb.Table(CHAT_TABLE)


def _bedrock_client():
    global _bedrock
    if _bedrock is None:
        _bedrock = boto3.client("bedrock-runtime", region_name=AWS_REGION)
    return _bedrock


def _conv_pk() -> str:
    ident = request.identity
    return f"conv#{ident.name}"


def _msg_sk() -> str:
    return f"msg#{int(time.time() * 1000):015d}#{uuid.uuid4().hex[:8]}"


def _put_message(role: str, content: str) -> dict:
    item = {
        "pk": _conv_pk(),
        "sk": _msg_sk(),
        "role": role,
        "content": content,
        "created_at": int(time.time()),
    }
    _table().put_item(Item=item)
    return item


def _history(limit: int = HISTORY_LIMIT, consistent: bool = False) -> list[dict]:
    # Query newest-first, then restore chronological order. Querying oldest-first
    # meant that once a conversation passed `limit` messages the newest turns,
    # including the prompt just sent, fell outside the window entirely, so the
    # model received a stale conversation and returned an empty completion.
    #
    # Callers that have just written a message pass consistent=True: Query is
    # eventually consistent by default and may not return a write that has only
    # just landed, which would drop the user's prompt from the turn list again.
    resp = _table().query(
        KeyConditionExpression=Key("pk").eq(_conv_pk()),
        ScanIndexForward=False,
        Limit=limit,
        ConsistentRead=consistent,
    )
    items = list(reversed(resp.get("Items", [])))
    # A truncated window can begin on an assistant turn, which Converse rejects.
    while items and items[0].get("role") != "user":
        items.pop(0)
    return [
        {"role": i["role"], "content": i.get("content", ""), "sk": i["sk"],
         "created_at": int(i.get("created_at", 0))}
        for i in items
    ]


@chat_bp.route("/api/chat/history")
@require_auth
def history():
    return jsonify({"messages": _history()})


@chat_bp.route("/api/chat/reset", methods=["POST"])
@require_auth
def reset():
    tbl = _table()
    pk = _conv_pk()
    resp = tbl.query(KeyConditionExpression=Key("pk").eq(pk))
    with tbl.batch_writer() as bw:
        for item in resp.get("Items", []):
            bw.delete_item(Key={"pk": pk, "sk": item["sk"]})
    return jsonify({"deleted": len(resp.get("Items", []))})


@chat_bp.route("/api/chat/send", methods=["POST"])
@require_auth
def send():
    body = request.get_json() or {}
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "prompt required"}), 400

    _put_message("user", prompt)
    history = _history(consistent=True)

    messages = [
        {"role": m["role"], "content": [{"text": m["content"]}]}
        for m in history if m["content"]
    ]

    def gen():
        try:
            stream = _bedrock_client().converse_stream(
                modelId=BEDROCK_MODEL,
                messages=messages,
                inferenceConfig={"maxTokens": 1024, "temperature": 0.7},
            )
            chunks = []
            for event in stream.get("stream", []):
                if "contentBlockDelta" in event:
                    delta = event["contentBlockDelta"].get("delta", {})
                    text = delta.get("text", "")
                    if text:
                        chunks.append(text)
                        yield f"data: {json.dumps({'delta': text})}\n\n"
                elif "messageStop" in event:
                    break
            full = "".join(chunks)
            if full:
                _put_message("assistant", full)
            yield f"data: {json.dumps({'done': True})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return Response(
        stream_with_context(gen()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
