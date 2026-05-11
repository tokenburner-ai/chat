# Token Chat

A minimal AI chat feature for tokenburner. One conversation per API key, backed
by Bedrock (Claude Haiku 4.5 by default) and a DynamoDB table of messages.
Replies stream over Server-Sent Events so the browser renders them incrementally.

Part of the tokenburner feature suite — authenticates against the shared
`tokenburner-api-keys` DynamoDB table and self-registers in the feature-registry
table on deploy.

## Quick start

Deploy from the stack orchestrator:

```bash
cd ../stack
python3 tokenburner.py install --features chat
```

Or standalone:

```bash
cd cdk
AWS_PROFILE=tokenburner \
  CDK_DEFAULT_ACCOUNT=$(AWS_PROFILE=tokenburner aws sts get-caller-identity --query Account --output text) \
  CDK_DEFAULT_REGION=us-west-2 \
  npx cdk deploy tokenburner-chat --require-approval never
```

The stack outputs `ChatUrl` — the CloudFront URL for the single-page chat app.

## Environment

| Variable | Purpose | Default |
|----------|---------|---------|
| `CHAT_TABLE` | DynamoDB table for conversation history | tokenburner-chat |
| `BEDROCK_MODEL` | Model ID for replies | us.anthropic.claude-haiku-4-5-20251001-v1:0 |
| `API_KEYS_TABLE` | Shared api-keys table for auth | tokenburner-api-keys |

## File map

```
chat/
├── tokenburner.md        # This file
├── app/
│   ├── main.py           # Flask app entry (routes /, /api/chat, /health)
│   ├── auth.py           # Shared require_auth decorator
│   └── chat_api.py       # Bedrock streaming + DDB history
├── static/
│   └── chat.html         # Single-file SPA (composer, stream rendering)
├── cdk/
│   ├── app.py            # CDK entry point
│   ├── stack.py          # Lambda + CloudFront + DDB + self-register
│   ├── cdk.json
│   └── requirements.txt
├── lambda_handler.py     # apig-wsgi adapter
├── requirements.txt      # flask, apig-wsgi, boto3
├── Dockerfile            # local dev
└── docker-compose.yml
```
