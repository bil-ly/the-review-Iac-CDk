#!/usr/bin/env python3
"""
TheReview - AWS CDK Infrastructure
===================================
Multi-stack architecture following AWS best practices.

Stack dependency order:
  NetworkStack → DataStack → EcsStack
               → SecretsStack
               → StorageStack
               → EventsStack → StepFunctionsStack
               → MonitoringStack
"""
import os
import aws_cdk as cdk

from infra.network_stack import NetworkStack
from infra.secrets_stack import SecretsStack
from infra.data_stack import DataStack
from infra.ecs_stack import EcsStack
from infra.storage_stack import StorageStack
from infra.events_stack import EventsStack
from infra.stepfunctions_stack import StepFunctionsStack
from infra.monitoring_stack import MonitoringStack

app = cdk.App()

# Pin to our account and region - required for VPC lookups, ECS, etc.
env = cdk.Environment(
    account="886452735849",
    region="eu-north-1",
)

# --- Foundation ---
network = NetworkStack(app, "TheReview-Network", env=env)

secrets = SecretsStack(app, "TheReview-Secrets", env=env)

# --- Data Layer ---
data = DataStack(
    app, "TheReview-Data",
    vpc=network.vpc,
    env=env,
)

# --- Application ---
ecs = EcsStack(
    app, "TheReview-ECS",
    vpc=network.vpc,
    db_endpoint=data.db_endpoint,
    db_port=data.db_port,
    redis_endpoint=data.redis_cluster.attr_redis_endpoint_address,
    redis_port=data.redis_cluster.attr_redis_endpoint_port,
    # MongoDB Atlas free tier - replace with your connection string
    mongodb_url=os.environ.get("MONGODB_ATLAS_URL", "mongodb://localhost:27017/"),
    env=env,
)

storage = StorageStack(app, "TheReview-Storage", env=env)

# --- Events ---
events = EventsStack(app, "TheReview-Events", env=env)

# --- Workflows ---
stepfunctions = StepFunctionsStack(app, "TheReview-StepFunctions", env=env)

# --- Observability ---
monitoring = MonitoringStack(app, "TheReview-Monitoring", env=env)

app.synth()
