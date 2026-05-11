"""Token Chat Stack — Lambda + CloudFront + DynamoDB + Bedrock.

Pre-requisite: tokenburner-base stack must be deployed.
Imports: tokenburner-api-keys-table-name/arn, tokenburner-feature-registry-table-name/arn
"""

import os
import aws_cdk as cdk
from aws_cdk import (
    aws_lambda as _lambda,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_dynamodb as dynamodb,
    aws_iam as iam,
    custom_resources as cr,
)
from constructs import Construct

PROJECT_ROOT = os.path.join(os.path.dirname(__file__), "..")


class ChatStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        api_keys_table_name = cdk.Fn.import_value("tokenburner-api-keys-table-name")
        api_keys_table_arn  = cdk.Fn.import_value("tokenburner-api-keys-table-arn")
        feature_registry_table_name = cdk.Fn.import_value("tokenburner-feature-registry-table-name")
        feature_registry_table_arn  = cdk.Fn.import_value("tokenburner-feature-registry-table-arn")

        cdk.Tags.of(self).add("ManagedBy", "tokenburner")
        cdk.Tags.of(self).add("tokenburner:feature", "chat")

        # ── DDB: conversation history ────────────────────────────────────────
        table = dynamodb.Table(
            self, "ChatTable",
            table_name="tokenburner-chat",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )

        # ── Lambda ───────────────────────────────────────────────────────────
        fn = _lambda.Function(
            self, "Handler",
            function_name="tokenburner-chat",
            runtime=_lambda.Runtime.PYTHON_3_12,
            architecture=_lambda.Architecture.ARM_64,
            handler="lambda_handler.handler",
            memory_size=512,
            timeout=cdk.Duration.seconds(60),
            code=_lambda.Code.from_asset(
                path=PROJECT_ROOT,
                bundling=cdk.BundlingOptions(
                    image=_lambda.Runtime.PYTHON_3_12.bundling_image,
                    platform="linux/arm64",
                    command=[
                        "bash", "-c",
                        "pip install -r requirements.txt -t /asset-output --quiet && "
                        "cp -r app /asset-output/ && "
                        "cp lambda_handler.py /asset-output/ && "
                        "cp -r static /asset-output/",
                    ],
                ),
            ),
            environment={
                "CHAT_TABLE": table.table_name,
                "API_KEYS_TABLE": api_keys_table_name,
                "BEDROCK_MODEL": "us.anthropic.claude-haiku-4-5-20251001-v1:0",
            },
        )

        table.grant_read_write_data(fn)
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["dynamodb:GetItem", "dynamodb:UpdateItem"],
            resources=[api_keys_table_arn],
        ))
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=[
                "bedrock:InvokeModel",
                "bedrock:InvokeModelWithResponseStream",
                "bedrock:Converse",
                "bedrock:ConverseStream",
            ],
            resources=["*"],
        ))

        # NOTE: We use BUFFERED mode (the default). apig-wsgi returns the
        # Flask response as a dict which Lambda BUFFERED mode interprets
        # correctly. In RESPONSE_STREAM mode Lambda would JSON-encode that
        # dict into the body. SSE still works — the browser receives all
        # events at once when the Bedrock call finishes; it's not true
        # token-by-token streaming, but the assistant reply still renders.
        fn_url = fn.add_function_url(
            auth_type=_lambda.FunctionUrlAuthType.NONE,
        )

        # ── CloudFront ───────────────────────────────────────────────────────
        distribution = cloudfront.Distribution(
            self, "CDN",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.FunctionUrlOrigin(fn_url),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
                origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
            ),
        )

        chat_url = f"https://{distribution.distribution_domain_name}"

        # ── Self-register ────────────────────────────────────────────────────
        register = cr.AwsCustomResource(
            self, "RegisterFeature",
            on_create=cr.AwsSdkCall(
                service="DynamoDB", action="putItem",
                physical_resource_id=cr.PhysicalResourceId.of("chat-registry"),
                parameters={
                    "TableName": feature_registry_table_name,
                    "Item": {
                        "name":        {"S": "chat"},
                        "title":       {"S": "Token Chat"},
                        "description": {"S": "AI chat with Bedrock streaming and DynamoDB-backed history."},
                        "url":         {"S": chat_url},
                        "docs_url":    {"S": f"{chat_url}"},
                        "health_url":  {"S": f"{chat_url}/health"},
                        "stack_name":  {"S": cdk.Aws.STACK_NAME},
                    },
                },
            ),
            on_update=cr.AwsSdkCall(
                service="DynamoDB", action="putItem",
                physical_resource_id=cr.PhysicalResourceId.of("chat-registry"),
                parameters={
                    "TableName": feature_registry_table_name,
                    "Item": {
                        "name":        {"S": "chat"},
                        "title":       {"S": "Token Chat"},
                        "description": {"S": "AI chat with Bedrock streaming and DynamoDB-backed history."},
                        "url":         {"S": chat_url},
                        "docs_url":    {"S": f"{chat_url}"},
                        "health_url":  {"S": f"{chat_url}/health"},
                        "stack_name":  {"S": cdk.Aws.STACK_NAME},
                    },
                },
            ),
            on_delete=cr.AwsSdkCall(
                service="DynamoDB", action="deleteItem",
                parameters={
                    "TableName": feature_registry_table_name,
                    "Key": {"name": {"S": "chat"}},
                },
            ),
            policy=cr.AwsCustomResourcePolicy.from_statements([
                iam.PolicyStatement(
                    actions=["dynamodb:PutItem", "dynamodb:DeleteItem"],
                    resources=[feature_registry_table_arn],
                ),
            ]),
        )
        register.node.add_dependency(distribution)

        cdk.CfnOutput(self, "ChatUrl", value=chat_url)
