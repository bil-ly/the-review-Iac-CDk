"""
Monitoring Stack - CloudWatch
===============================
Centralized observability for the application.

CloudWatch provides:
- Logs: Aggregated container/Lambda logs (replaces checking each container)
- Metrics: CPU, memory, request counts, error rates
- Alarms: Automated alerts when thresholds are breached
- Dashboards: Single pane of glass for operational visibility

At BMW, CloudWatch is the primary monitoring tool. Combined with
your existing OpenTelemetry setup, you'd send OTel traces to
AWS X-Ray and metrics to CloudWatch Metrics.
"""
from aws_cdk import (
    Stack,
    Duration,
    aws_cloudwatch as cloudwatch,
    aws_logs as logs,
    RemovalPolicy,
    CfnOutput,
)
from constructs import Construct


class MonitoringStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ---------------------------------------------------------------
        # Application Log Group (general purpose)
        # ---------------------------------------------------------------
        self.app_log_group = logs.LogGroup(
            self,
            "AppLogGroup",
            log_group_name="/thereview/application",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # ---------------------------------------------------------------
        # Metric Filter - Count errors in logs
        # ---------------------------------------------------------------
        # This scans log entries for "ERROR" and creates a CloudWatch metric.
        # At BMW, you'd filter for specific error patterns in vehicle data processing.
        error_metric = self.app_log_group.add_metric_filter(
            "ErrorCount",
            filter_pattern=logs.FilterPattern.any_term("ERROR", "error", "Exception"),
            metric_name="ApplicationErrors",
            metric_namespace="TheReview",
            metric_value="1",
        )

        # ---------------------------------------------------------------
        # CloudWatch Dashboard
        # ---------------------------------------------------------------
        dashboard = cloudwatch.Dashboard(
            self,
            "TheReviewDashboard",
            dashboard_name="TheReview-Overview",
            default_interval=Duration.hours(3),
        )

        # Add widgets to dashboard
        dashboard.add_widgets(
            # Title
            cloudwatch.TextWidget(
                markdown="# TheReview Application Dashboard\nReal-time monitoring for the review platform.",
                width=24,
                height=1,
            ),
        )

        dashboard.add_widgets(
            # Error metric graph
            cloudwatch.GraphWidget(
                title="Application Errors",
                width=12,
                height=6,
                left=[error_metric.metric()],
            ),
            # Lambda invocations (references the events stack Lambda functions)
            cloudwatch.GraphWidget(
                title="Lambda Invocations",
                width=12,
                height=6,
                left=[
                    cloudwatch.Metric(
                        namespace="AWS/Lambda",
                        metric_name="Invocations",
                        dimensions_map={"FunctionName": "thereview-analytics-processor"},
                        statistic="Sum",
                        period=Duration.minutes(5),
                    ),
                    cloudwatch.Metric(
                        namespace="AWS/Lambda",
                        metric_name="Invocations",
                        dimensions_map={"FunctionName": "thereview-notification-processor"},
                        statistic="Sum",
                        period=Duration.minutes(5),
                    ),
                ],
            ),
        )

        dashboard.add_widgets(
            # Lambda errors
            cloudwatch.GraphWidget(
                title="Lambda Errors",
                width=12,
                height=6,
                left=[
                    cloudwatch.Metric(
                        namespace="AWS/Lambda",
                        metric_name="Errors",
                        dimensions_map={"FunctionName": "thereview-analytics-processor"},
                        statistic="Sum",
                        period=Duration.minutes(5),
                    ),
                ],
            ),
            # SQS queue depth (are messages piling up?)
            cloudwatch.GraphWidget(
                title="SQS Queue Depth",
                width=12,
                height=6,
                left=[
                    cloudwatch.Metric(
                        namespace="AWS/SQS",
                        metric_name="ApproximateNumberOfMessagesVisible",
                        dimensions_map={"QueueName": "thereview-analytics"},
                        statistic="Average",
                        period=Duration.minutes(1),
                    ),
                    cloudwatch.Metric(
                        namespace="AWS/SQS",
                        metric_name="ApproximateNumberOfMessagesVisible",
                        dimensions_map={"QueueName": "thereview-dlq"},
                        statistic="Average",
                        period=Duration.minutes(1),
                    ),
                ],
            ),
        )

        # ---------------------------------------------------------------
        # CloudWatch Alarm - Alert on DLQ messages
        # ---------------------------------------------------------------
        # If messages appear in the DLQ, something is failing.
        # At BMW, this alarm would trigger a PagerDuty/Slack notification.
        cloudwatch.Alarm(
            self,
            "DlqAlarm",
            alarm_name="TheReview-DLQ-Messages",
            alarm_description="Messages in Dead Letter Queue - processing failures detected",
            metric=cloudwatch.Metric(
                namespace="AWS/SQS",
                metric_name="ApproximateNumberOfMessagesVisible",
                dimensions_map={"QueueName": "thereview-dlq"},
                statistic="Sum",
                period=Duration.minutes(5),
            ),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        )

        # ---------------------------------------------------------------
        # Outputs
        # ---------------------------------------------------------------
        CfnOutput(self, "DashboardUrl",
            value=f"https://eu-north-1.console.aws.amazon.com/cloudwatch/home?region=eu-north-1#dashboards:name=TheReview-Overview",
        )
        CfnOutput(self, "LogGroupName", value=self.app_log_group.log_group_name)
