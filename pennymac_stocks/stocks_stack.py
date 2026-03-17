from __future__ import annotations

from aws_cdk import (
    Stack,
    Duration,
    RemovalPolicy,
    CfnOutput,
    Tags,
)
from constructs import Construct

from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_lambda as _lambda
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_apigateway as apigw
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from aws_cdk import aws_secretsmanager as secretsmanager
from aws_cdk import aws_cloudwatch as cloudwatch


class PennymacStocksStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        Tags.of(self).add("project", "pennymac-tre-stocks")
        Tags.of(self).add("owner", "varun")

        watchlist = "AAPL,MSFT,GOOGL,AMZN,TSLA,NVDA"
        secret_name = "pennymac/stocks/massive_api_key"
        api_base_url = "https://api.massive.com"

        table = dynamodb.Table(
            self,
            "WinnersTable",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )

        raw_bucket = s3.Bucket(
            self,
            "RawSnapshotsBucket",
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        ingest_fn = _lambda.Function(
            self,
            "IngestFn",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="app.handler",
            code=_lambda.Code.from_asset("lambda/ingest"),
            timeout=Duration.seconds(30),
            memory_size=256,
            environment={
                "TABLE_NAME": table.table_name,
                "RAW_BUCKET": raw_bucket.bucket_name,
                "WATCHLIST": watchlist,
                "API_BASE_URL": api_base_url,
                "SECRET_NAME": secret_name,
            },
        )
        table.grant_write_data(ingest_fn)
        raw_bucket.grant_put(ingest_fn)

        stock_api_secret = secretsmanager.Secret.from_secret_name_v2(
            self,
            "StockApiSecret",
            secret_name,
        )
        stock_api_secret.grant_read(ingest_fn)

        rule = events.Rule(
            self,
            "DailyIngestSchedule",
            schedule=events.Schedule.cron(minute="5", hour="22"),
        )
        rule.add_target(targets.LambdaFunction(ingest_fn))

        api_fn = _lambda.Function(
            self,
            "ApiFn",
            runtime=_lambda.Runtime.PYTHON_3_11,
            handler="app.handler",
            code=_lambda.Code.from_asset("lambda/api"),
            timeout=Duration.seconds(15),
            memory_size=256,
            environment={
                "TABLE_NAME": table.table_name,
            },
        )
        table.grant_read_data(api_fn)

        api = apigw.RestApi(
            self,
            "StocksApi",
            deploy_options=apigw.StageOptions(stage_name="prod"),
            default_cors_preflight_options=apigw.CorsOptions(
                allow_origins=apigw.Cors.ALL_ORIGINS,
                allow_methods=["GET", "OPTIONS"],
                allow_headers=["Content-Type"],
            ),
        )

        movers = api.root.add_resource("movers")
        movers.add_method("GET", apigw.LambdaIntegration(api_fn))

        website_bucket = s3.Bucket(
            self,
            "WebsiteBucket",
            website_index_document="index.html",
            public_read_access=True,
            block_public_access=s3.BlockPublicAccess(
                block_public_acls=False,
                ignore_public_acls=False,
                block_public_policy=False,
                restrict_public_buckets=False,
            ),
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        s3deploy.BucketDeployment(
            self,
            "DeployWebsite",
            destination_bucket=website_bucket,
            sources=[
                s3deploy.Source.asset("frontend"),
                s3deploy.Source.data(
                    "config.js",
                    f'window.__CONFIG__ = {{ apiBaseUrl: "{api.url}" }};'
                ),
            ],
        )

        cloudwatch.Alarm(
            self,
            "IngestLambdaErrorsAlarm",
            metric=ingest_fn.metric_errors(period=Duration.minutes(5), statistic="sum"),
            threshold=1,
            evaluation_periods=1,
            alarm_description="Alarm if the ingest lambda throws errors.",
        )

        cloudwatch.Alarm(
            self,
            "IngestLambdaThrottlesAlarm",
            metric=ingest_fn.metric_throttles(period=Duration.minutes(5), statistic="sum"),
            threshold=1,
            evaluation_periods=1,
            alarm_description="Alarm if the ingest lambda gets throttled.",
        )

        CfnOutput(self, "ApiBaseUrl", value=api.url)
        CfnOutput(self, "WebsiteUrl", value=website_bucket.bucket_website_url)
        CfnOutput(self, "DynamoTableName", value=table.table_name)
        CfnOutput(self, "RawSnapshotsBucketName", value=raw_bucket.bucket_name)