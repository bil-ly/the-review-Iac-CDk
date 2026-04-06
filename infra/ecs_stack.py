"""
ECS Stack - Containerized Application Deployment
==================================================
Deploys the FastAPI backend on ECS Fargate.

Why ECS Fargate over EC2 or Lambda?
- Fargate = serverless containers. No EC2 instances to manage.
- Your app already has a Dockerfile - Fargate runs it as-is.
- Unlike Lambda (15 min timeout, limited runtime), Fargate runs
  long-lived processes (web servers, Kafka consumers).
- At BMW, ECS is in their required skills list for exactly this reason:
  containerized microservices that need persistent connections.

Why Fargate over ECS on EC2?
- No cluster capacity planning
- No OS patching
- Pay per task, not per instance
- Simpler IAM (no EC2 instance roles)
"""
from aws_cdk import (
    Stack,
    Duration,
    aws_ec2 as ec2,
    aws_ecs as ecs,
    aws_ecs_patterns as ecs_patterns,
    aws_logs as logs,
    RemovalPolicy,
    CfnOutput,
)
from constructs import Construct


class EcsStack(Stack):

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        vpc: ec2.IVpc,
        db_endpoint: str = "localhost",
        db_port: str = "5432",
        redis_endpoint: str = "localhost",
        redis_port: str = "6379",
        mongodb_url: str = "mongodb://localhost:27017/",
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ---------------------------------------------------------------
        # ECS Cluster
        # ---------------------------------------------------------------
        self.cluster = ecs.Cluster(
            self,
            "TheReviewCluster",
            cluster_name="thereview-cluster",
            vpc=vpc,
            container_insights_v2=ecs.ContainerInsights.ENABLED,
        )

        # ---------------------------------------------------------------
        # CloudWatch Log Group for container logs
        # ---------------------------------------------------------------
        log_group = logs.LogGroup(
            self,
            "ApiLogGroup",
            log_group_name="/ecs/thereview-api",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # ---------------------------------------------------------------
        # Fargate Service with Application Load Balancer
        # ---------------------------------------------------------------
        self.fargate_service = ecs_patterns.ApplicationLoadBalancedFargateService(
            self,
            "TheReviewApi",
            cluster=self.cluster,
            service_name="thereview-api",
            cpu=512,
            memory_limit_mib=1024,
            desired_count=1,
            task_image_options=ecs_patterns.ApplicationLoadBalancedTaskImageOptions(
                image=ecs.ContainerImage.from_asset(
                    "../backend",
                    file="Dockerfile",
                    build_args={"BUILDKIT_INLINE_CACHE": "1"},
                    target="production",
                ),
                container_port=8000,
                container_name="thereview-api",
                command=["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--log-level", "info"],
                environment={
                    "ENVIRONMENT": "production",
                    "APP_NAME": "TheReview",
                    "DOMAIN": "localhost",
                    # Database - now pointing to RDS
                    "POSTGRES_HOST": db_endpoint,
                    "POSTGRES_PORT": db_port,
                    "POSTGRES_DB": "thereview_reviews",
                    "POSTGRES_USER": "thereview_app",
                    "POSTGRES_PASSWORD": "TheReview2026!",
                    # Redis - now pointing to ElastiCache
                    "REDIS_HOST": f"redis://{redis_endpoint}:{redis_port}",
                    # MongoDB - pointing to Atlas free tier
                    "MONGODB_URL": mongodb_url,
                    "MONGO_DATABASE_NAME": "THE-REVIEW-USERS",
                    # Telemetry off for now
                    "ENABLE_TELEMETRY": "false",
                    "ENABLE_METRICS": "false",
                },
                log_driver=ecs.LogDrivers.aws_logs(
                    stream_prefix="api",
                    log_group=log_group,
                ),
            ),
            public_load_balancer=True,
            assign_public_ip=False,
        )

        # ---------------------------------------------------------------
        # Health check configuration
        # ---------------------------------------------------------------
        self.fargate_service.target_group.configure_health_check(
            path="/health",
            healthy_http_codes="200",
            interval=Duration.seconds(30),
            timeout=Duration.seconds(5),
        )

        # ---------------------------------------------------------------
        # Outputs
        # ---------------------------------------------------------------
        CfnOutput(
            self,
            "LoadBalancerDns",
            value=self.fargate_service.load_balancer.load_balancer_dns_name,
            description="URL to access TheReview API",
        )
        CfnOutput(self, "ClusterName", value=self.cluster.cluster_name)
        CfnOutput(
            self,
            "ServiceName",
            value=self.fargate_service.service.service_name,
        )
