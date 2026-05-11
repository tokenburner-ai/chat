# Token Chat

AI chat feature for the [tokenburner](https://github.com/tokenburner-ai/stack)
suite. Streaming replies via AWS Bedrock, conversation history in DynamoDB,
single-file HTML UI.

## Install

```bash
git clone https://github.com/tokenburner-ai/stack.git
cd stack
python3 tokenburner.py install --features chat
```

## Standalone

The base stack must be deployed first. Then:

```bash
cd cdk
AWS_PROFILE=<profile> \
  CDK_DEFAULT_ACCOUNT=$(AWS_PROFILE=<profile> aws sts get-caller-identity --query Account --output text) \
  CDK_DEFAULT_REGION=us-west-2 \
  npx cdk deploy tokenburner-chat --require-approval never
```

See [`tokenburner.md`](./tokenburner.md) for the full feature spec.
