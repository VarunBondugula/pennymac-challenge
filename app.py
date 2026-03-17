#!/usr/bin/env python3
import os
import aws_cdk as cdk
from pennymac_stocks.stocks_stack import PennymacStocksStack

app = cdk.App()

PennymacStocksStack(
    app,
    "PennymacStocksStack",
    env=cdk.Environment(
        account=os.getenv("CDK_DEFAULT_ACCOUNT"),
        region=os.getenv("CDK_DEFAULT_REGION"),
    ),
)

app.synth()