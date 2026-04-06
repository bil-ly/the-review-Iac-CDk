"""
Secrets Stack - KMS + Secrets Manager
=======================================
Handles encryption and secret storage.

Why Secrets Manager over environment variables?
- Secrets are encrypted at rest with KMS
- Automatic rotation support
- Audit trail via CloudTrail (who accessed what secret, when)
- No secrets in code, Docker images, or environment configs
- At BMW, vehicle data encryption is mandatory - KMS is how you do it
"""
import json
from aws_cdk import (
    Stack,
    RemovalPolicy,
    aws_kms as kms,
    aws_secretsmanager as secretsmanager,
    CfnOutput,
)
from constructs import Construct


class SecretsStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ---------------------------------------------------------------
        # KMS Key - Customer Managed Key for encrypting everything
        # ---------------------------------------------------------------
        # Why a custom KMS key instead of AWS-managed keys?
        # - Full control over key policy (who can encrypt/decrypt)
        # - Key rotation on your schedule
        # - Required for compliance (BMW handles sensitive vehicle data)
        # - Can grant cross-account access if needed
        self.kms_key = kms.Key(
            self,
            "TheReviewKey",
            alias="alias/thereview-master",
            description="Master encryption key for TheReview application",
            enable_key_rotation=True,  # Automatic annual rotation
            removal_policy=RemovalPolicy.DESTROY,  # For teardown
        )

        # ---------------------------------------------------------------
        # Secrets Manager - Application Secrets
        # ---------------------------------------------------------------
        # Store database credentials, JWT secrets, API keys
        self.db_secret = secretsmanager.Secret(
            self,
            "DatabaseCredentials",
            secret_name="thereview/database",
            description="PostgreSQL database credentials",
            encryption_key=self.kms_key,
            generate_secret_string=secretsmanager.SecretStringGenerator(
                secret_string_template=json.dumps({
                    "username": "thereview_app",
                    "host": "will-be-updated-by-rds",
                    "port": "5432",
                    "dbname": "thereview_reviews",
                }),
                generate_string_key="password",
                exclude_punctuation=True,
                password_length=32,
            ),
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.jwt_secret = secretsmanager.Secret(
            self,
            "JwtSecret",
            secret_name="thereview/jwt",
            description="JWT signing secret",
            encryption_key=self.kms_key,
            generate_secret_string=secretsmanager.SecretStringGenerator(
                generate_string_key="secret_key",
                secret_string_template=json.dumps({
                    "algorithm": "HS256",
                    "access_token_expire_minutes": "30",
                    "refresh_token_expire_days": "7",
                }),
                password_length=64,
            ),
            removal_policy=RemovalPolicy.DESTROY,
        )

        # ---------------------------------------------------------------
        # Outputs
        # ---------------------------------------------------------------
        CfnOutput(self, "KmsKeyArn", value=self.kms_key.key_arn)
        CfnOutput(self, "DbSecretArn", value=self.db_secret.secret_arn)
        CfnOutput(self, "JwtSecretArn", value=self.jwt_secret.secret_arn)
