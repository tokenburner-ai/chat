#!/usr/bin/env python3
"""Chat stack — CDK entry point."""

import os
import aws_cdk as cdk
from stack import ChatStack

app = cdk.App()
env = cdk.Environment(
    account=os.environ.get("CDK_DEFAULT_ACCOUNT"),
    region=os.environ.get("CDK_DEFAULT_REGION", "us-west-2"),
)
ChatStack(app, "tokenburner-chat", env=env)
app.synth()
