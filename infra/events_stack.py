"""
Events Stack - SNS + SQS + Lambda
====================================
AWS-native event-driven architecture alongside Kafka.

SNS vs SQS vs Kafka - when to use what? (BMW will ask this)

SNS (Simple Notification Service):
  - Fan-out: one event → multiple subscribers
  - Push-based: SNS pushes to subscribers immediately
  - Use case: "New review created" → notify email service, analytics, cache invalidator

SQS (Simple Queue Service):
  - Point-to-point: one consumer processes each message
  - Pull-based: consumers poll the queue
  - Decoupling: producer and consumer don't need to be available at the same time
  - Use case: "Process this review" → one worker picks it up, retries on failure

Common pattern (what BMW uses):
  SNS Topic → SQS Queue → Lambda Consumer
  This gives you fan-out (SNS) + durability (SQS) + serverless processing (Lambda)

Kafka vs SNS+SQS:
  - Kafka: high throughput, message replay, ordering guarantees, complex consumers
  - SNS+SQS: fully managed, simpler, cheaper, integrates with Lambda natively
  - BMW uses SNS+SQS for most event flows, Kafka for high-volume data streams
"""
from aws_cdk import (
    Stack,
    Duration,
    RemovalPolicy,
    aws_sns as sns,
    aws_sqs as sqs,
    aws_sns_subscriptions as sns_subs,
    aws_lambda as lambda_,
    aws_lambda_event_sources as lambda_events,
    aws_logs as logs,
    aws_iam as iam,
    CfnOutput,
)
from constructs import Construct


class EventsStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ===============================================================
        # SNS Topics - Event Publishers
        # ===============================================================
        # Each topic represents a domain event
        self.review_created_topic = sns.Topic(
            self,
            "ReviewCreatedTopic",
            topic_name="thereview-review-created",
            display_name="Review Created Events",
        )

        self.review_updated_topic = sns.Topic(
            self,
            "ReviewUpdatedTopic",
            topic_name="thereview-review-updated",
            display_name="Review Updated Events",
        )

        self.user_registered_topic = sns.Topic(
            self,
            "UserRegisteredTopic",
            topic_name="thereview-user-registered",
            display_name="User Registration Events",
        )

        # ===============================================================
        # SQS Queues - Event Consumers
        # ===============================================================
        # Dead Letter Queue - messages that fail processing go here
        # Why DLQ? So failed messages don't block the main queue.
        # At BMW, you'd have alarms on DLQ depth to catch processing failures.
        self.dlq = sqs.Queue(
            self,
            "DeadLetterQueue",
            queue_name="thereview-dlq",
            retention_period=Duration.days(14),
            removal_policy=RemovalPolicy.DESTROY,
        )

        # Analytics queue - processes review events for analytics
        self.analytics_queue = sqs.Queue(
            self,
            "AnalyticsQueue",
            queue_name="thereview-analytics",
            visibility_timeout=Duration.seconds(60),
            retention_period=Duration.days(7),
            dead_letter_queue=sqs.DeadLetterQueue(
                max_receive_count=3,  # Retry 3 times, then send to DLQ
                queue=self.dlq,
            ),
            removal_policy=RemovalPolicy.DESTROY,
        )

        # Notification queue - sends welcome emails, etc.
        self.notification_queue = sqs.Queue(
            self,
            "NotificationQueue",
            queue_name="thereview-notifications",
            visibility_timeout=Duration.seconds(30),
            dead_letter_queue=sqs.DeadLetterQueue(
                max_receive_count=3,
                queue=self.dlq,
            ),
            removal_policy=RemovalPolicy.DESTROY,
        )

        # ===============================================================
        # Wire SNS → SQS (Fan-out pattern)
        # ===============================================================
        # "Review Created" fans out to both analytics and notifications
        self.review_created_topic.add_subscription(
            sns_subs.SqsSubscription(self.analytics_queue)
        )
        self.review_created_topic.add_subscription(
            sns_subs.SqsSubscription(self.notification_queue)
        )

        # "User Registered" goes to notifications only
        self.user_registered_topic.add_subscription(
            sns_subs.SqsSubscription(self.notification_queue)
        )

        # ===============================================================
        # Lambda Functions - Event Processors
        # ===============================================================
        # Analytics processor - processes review events
        self.analytics_lambda = lambda_.Function(
            self,
            "AnalyticsProcessor",
            function_name="thereview-analytics-processor",
            runtime=lambda_.Runtime.PYTHON_3_13,
            handler="index.handler",
            code=lambda_.Code.from_inline(ANALYTICS_HANDLER_CODE),
            timeout=Duration.seconds(30),
            memory_size=256,
            environment={
                "ENVIRONMENT": "production",
            },
        )

        # Notification processor - handles welcome emails, alerts
        self.notification_lambda = lambda_.Function(
            self,
            "NotificationProcessor",
            function_name="thereview-notification-processor",
            runtime=lambda_.Runtime.PYTHON_3_13,
            handler="index.handler",
            code=lambda_.Code.from_inline(NOTIFICATION_HANDLER_CODE),
            timeout=Duration.seconds(15),
            memory_size=128,
            environment={
                "ENVIRONMENT": "production",
            },
        )

        # ===============================================================
        # Wire SQS → Lambda (Event Source Mapping)
        # ===============================================================
        # Lambda polls SQS and processes messages in batches
        self.analytics_lambda.add_event_source(
            lambda_events.SqsEventSource(
                self.analytics_queue,
                batch_size=10,  # Process up to 10 messages at once
                max_batching_window=Duration.seconds(5),
            )
        )

        self.notification_lambda.add_event_source(
            lambda_events.SqsEventSource(
                self.notification_queue,
                batch_size=1,  # Process one at a time for notifications
            )
        )

        # ===============================================================
        # Outputs
        # ===============================================================
        CfnOutput(self, "ReviewCreatedTopicArn", value=self.review_created_topic.topic_arn)
        CfnOutput(self, "UserRegisteredTopicArn", value=self.user_registered_topic.topic_arn)
        CfnOutput(self, "AnalyticsQueueUrl", value=self.analytics_queue.queue_url)
        CfnOutput(self, "NotificationQueueUrl", value=self.notification_queue.queue_url)
        CfnOutput(self, "DlqUrl", value=self.dlq.queue_url)


# ===================================================================
# Lambda Handler Code (inline for simplicity)
# In production, you'd put these in separate files under a lambda/ dir
# ===================================================================
ANALYTICS_HANDLER_CODE = """
import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def handler(event, context):
    \"\"\"
    Processes review events from SQS for analytics.
    In a real app, this would write to a data warehouse or update metrics.
    \"\"\"
    for record in event['Records']:
        # SQS wraps the SNS message in its own envelope
        body = json.loads(record['body'])

        # If from SNS, the actual message is in 'Message'
        if 'Message' in body:
            message = json.loads(body['Message'])
        else:
            message = body

        logger.info(f"Processing analytics for event: {json.dumps(message)}")

        # Here you'd:
        # - Update review counts
        # - Calculate average ratings
        # - Store in analytics DB
        # - Trigger data pipeline

    return {
        'statusCode': 200,
        'body': json.dumps({'processed': len(event['Records'])})
    }
"""

NOTIFICATION_HANDLER_CODE = """
import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def handler(event, context):
    \"\"\"
    Processes notification events from SQS.
    In a real app, this would send emails via SES or push notifications.
    \"\"\"
    for record in event['Records']:
        body = json.loads(record['body'])

        if 'Message' in body:
            message = json.loads(body['Message'])
        else:
            message = body

        event_type = message.get('event_type', 'unknown')
        logger.info(f"Sending notification for event: {event_type}")

        # Here you'd:
        # - Send welcome email (SES)
        # - Push notification (SNS mobile push)
        # - Slack notification (webhook)

    return {
        'statusCode': 200,
        'body': json.dumps({'notified': len(event['Records'])})
    }
"""
