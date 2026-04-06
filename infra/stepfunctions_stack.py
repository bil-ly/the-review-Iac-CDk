"""
Step Functions Stack - Workflow Orchestration
===============================================
Orchestrates a multi-step review processing pipeline.

Why Step Functions over coding the workflow in your app?
- Visual execution graph (show in interview!)
- Built-in retry, error handling, timeouts per step
- Each step is independent (Lambda, ECS task, API call, etc.)
- Execution history and audit trail
- No orchestration code to maintain

At BMW: "Process vehicle data" might be:
  1. Validate incoming data (Lambda)
  2. Enrich with master data (Lambda)
  3. Store in data warehouse (Lambda)
  4. Notify downstream systems (SNS)
  5. If any step fails → send to error queue

Our equivalent for TheReview:
  1. Validate review content (check for spam/profanity)
  2. Analyze sentiment (positive/negative/neutral)
  3. Store processed review
  4. Notify subscribers
  If validation fails → reject review
"""
import json
from aws_cdk import (
    Stack,
    Duration,
    RemovalPolicy,
    aws_stepfunctions as sfn,
    aws_stepfunctions_tasks as tasks,
    aws_lambda as lambda_,
    aws_logs as logs,
    CfnOutput,
)
from constructs import Construct


class StepFunctionsStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ===============================================================
        # Lambda Functions for each pipeline step
        # ===============================================================

        validate_fn = lambda_.Function(
            self,
            "ValidateReview",
            function_name="thereview-validate-review",
            runtime=lambda_.Runtime.PYTHON_3_13,
            handler="index.handler",
            code=lambda_.Code.from_inline(VALIDATE_CODE),
            timeout=Duration.seconds(10),
            memory_size=128,
        )

        analyze_fn = lambda_.Function(
            self,
            "AnalyzeSentiment",
            function_name="thereview-analyze-sentiment",
            runtime=lambda_.Runtime.PYTHON_3_13,
            handler="index.handler",
            code=lambda_.Code.from_inline(ANALYZE_CODE),
            timeout=Duration.seconds(10),
            memory_size=128,
        )

        store_fn = lambda_.Function(
            self,
            "StoreReview",
            function_name="thereview-store-review",
            runtime=lambda_.Runtime.PYTHON_3_13,
            handler="index.handler",
            code=lambda_.Code.from_inline(STORE_CODE),
            timeout=Duration.seconds(10),
            memory_size=128,
        )

        notify_fn = lambda_.Function(
            self,
            "NotifySubscribers",
            function_name="thereview-notify-subscribers",
            runtime=lambda_.Runtime.PYTHON_3_13,
            handler="index.handler",
            code=lambda_.Code.from_inline(NOTIFY_CODE),
            timeout=Duration.seconds(10),
            memory_size=128,
        )

        # ===============================================================
        # Step Functions State Machine Definition
        # ===============================================================

        # Step 1: Validate the review
        validate_step = tasks.LambdaInvoke(
            self,
            "ValidateReviewStep",
            lambda_function=validate_fn,
            result_path="$.validation",
            retry_on_service_exceptions=True,
        )

        # Step 2: Analyze sentiment
        analyze_step = tasks.LambdaInvoke(
            self,
            "AnalyzeSentimentStep",
            lambda_function=analyze_fn,
            result_path="$.sentiment",
            retry_on_service_exceptions=True,
        )

        # Step 3: Store in database
        store_step = tasks.LambdaInvoke(
            self,
            "StoreReviewStep",
            lambda_function=store_fn,
            result_path="$.storage",
            retry_on_service_exceptions=True,
        )

        # Step 4: Notify subscribers
        notify_step = tasks.LambdaInvoke(
            self,
            "NotifySubscribersStep",
            lambda_function=notify_fn,
            result_path="$.notification",
            retry_on_service_exceptions=True,
        )

        # Error handler - review rejected
        rejected_state = sfn.Pass(
            self,
            "ReviewRejected",
            result=sfn.Result.from_object({
                "status": "rejected",
                "reason": "Review failed validation",
            }),
        )

        # Success state
        success_state = sfn.Succeed(self, "ReviewProcessed")

        # ===============================================================
        # Wire the state machine
        # ===============================================================
        # Validate → check result → if valid: analyze → store → notify → done
        #                         → if invalid: reject

        # Choice state: is the review valid?
        is_valid = sfn.Choice(self, "IsReviewValid?")

        # Define the workflow
        definition = (
            validate_step
            .next(
                is_valid
                .when(
                    sfn.Condition.string_equals("$.validation.Payload.status", "valid"),
                    analyze_step
                    .next(store_step)
                    .next(notify_step)
                    .next(success_state),
                )
                .otherwise(rejected_state)
            )
        )

        # Log group for state machine execution logs
        sm_log_group = logs.LogGroup(
            self,
            "StateMachineLogGroup",
            log_group_name="/stepfunctions/thereview-review-pipeline",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # Create the state machine
        self.state_machine = sfn.StateMachine(
            self,
            "ReviewPipeline",
            state_machine_name="thereview-review-pipeline",
            definition_body=sfn.DefinitionBody.from_chainable(definition),
            timeout=Duration.minutes(5),
            logs=sfn.LogOptions(
                destination=sm_log_group,
                level=sfn.LogLevel.ALL,
            ),
            tracing_enabled=True,  # X-Ray tracing
        )

        # ===============================================================
        # Outputs
        # ===============================================================
        CfnOutput(
            self,
            "StateMachineArn",
            value=self.state_machine.state_machine_arn,
        )
        CfnOutput(
            self,
            "StateMachineUrl",
            value=f"https://eu-north-1.console.aws.amazon.com/states/home?region=eu-north-1#/statemachines/view/{self.state_machine.state_machine_arn}",
            description="Step Functions console URL",
        )


# ===================================================================
# Lambda Handler Code for each step
# ===================================================================

VALIDATE_CODE = """
import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

BANNED_WORDS = ["spam", "fake", "scam"]

def handler(event, context):
    \"\"\"
    Step 1: Validate the review content.
    Checks for required fields and banned words.
    \"\"\"
    logger.info(f"Validating review: {json.dumps(event)}")

    title = event.get("title", "")
    rating = event.get("rating", 0)
    content = event.get("content", "")

    # Check required fields
    if not title or not rating:
        return {"status": "invalid", "reason": "Missing required fields"}

    # Check rating range
    if not (1 <= rating <= 5):
        return {"status": "invalid", "reason": "Rating must be 1-5"}

    # Check for banned words
    text = f"{title} {content}".lower()
    for word in BANNED_WORDS:
        if word in text:
            return {"status": "invalid", "reason": f"Contains banned word: {word}"}

    return {"status": "valid", "review_id": event.get("review_id", "unknown")}
"""

ANALYZE_CODE = """
import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

POSITIVE_WORDS = ["amazing", "great", "excellent", "love", "fantastic", "awesome"]
NEGATIVE_WORDS = ["terrible", "awful", "hate", "worst", "horrible", "bad"]

def handler(event, context):
    \"\"\"
    Step 2: Simple sentiment analysis.
    In production, you'd use AWS Comprehend or a ML model.
    \"\"\"
    title = event.get("title", "").lower()
    content = event.get("content", "").lower()
    text = f"{title} {content}"

    pos_count = sum(1 for w in POSITIVE_WORDS if w in text)
    neg_count = sum(1 for w in NEGATIVE_WORDS if w in text)

    if pos_count > neg_count:
        sentiment = "positive"
    elif neg_count > pos_count:
        sentiment = "negative"
    else:
        sentiment = "neutral"

    score = event.get("rating", 3) / 5.0

    logger.info(f"Sentiment: {sentiment}, score: {score}")

    return {
        "sentiment": sentiment,
        "confidence": score,
        "positive_words": pos_count,
        "negative_words": neg_count,
    }
"""

STORE_CODE = """
import json
import logging
from datetime import datetime

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def handler(event, context):
    \"\"\"
    Step 3: Store the processed review.
    In production, this would write to RDS/DynamoDB.
    \"\"\"
    review_id = event.get("review_id", "unknown")

    stored_record = {
        "review_id": review_id,
        "processed_at": datetime.utcnow().isoformat(),
        "status": "stored",
    }

    logger.info(f"Stored review: {json.dumps(stored_record)}")

    return stored_record
"""

NOTIFY_CODE = """
import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def handler(event, context):
    \"\"\"
    Step 4: Notify subscribers about the new review.
    In production, this would publish to SNS or send via SES.
    \"\"\"
    review_id = event.get("review_id", "unknown")

    logger.info(f"Notifying subscribers about review: {review_id}")

    # In production:
    # - Publish to SNS topic
    # - Send email via SES
    # - Push notification via SNS mobile push

    return {
        "notified": True,
        "channels": ["email", "push", "in-app"],
        "review_id": review_id,
    }
"""
