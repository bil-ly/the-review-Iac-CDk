"""
Data Stack - RDS PostgreSQL + ElastiCache Redis
==================================================
Managed database services in private subnets.

Why RDS over running PostgreSQL in a container?
- Automated backups, point-in-time recovery
- Multi-AZ failover (one click for production)
- Automated patching and maintenance windows
- Monitoring built into CloudWatch
- At BMW, you'd never run a database in a container in production

Why ElastiCache over running Redis in a container?
- Same reasons: managed backups, failover, patching
- Cluster mode for horizontal scaling
- Encryption at rest and in transit
"""
import aws_cdk as cdk
from aws_cdk import (
    Stack,
    RemovalPolicy,
    Duration,
    aws_ec2 as ec2,
    aws_rds as rds,
    aws_elasticache as elasticache,
    CfnOutput,
)
from constructs import Construct


class DataStack(Stack):

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        vpc: ec2.IVpc,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ---------------------------------------------------------------
        # Security Group for RDS
        # ---------------------------------------------------------------
        self.rds_sg = ec2.SecurityGroup(
            self,
            "RdsSecurityGroup",
            vpc=vpc,
            security_group_name="thereview-rds-sg",
            description="Allow PostgreSQL access from ECS tasks",
            allow_all_outbound=False,
        )

        # Allow inbound PostgreSQL from anywhere in the VPC
        self.rds_sg.add_ingress_rule(
            peer=ec2.Peer.ipv4(vpc.vpc_cidr_block),
            connection=ec2.Port.tcp(5432),
            description="PostgreSQL from VPC",
        )

        # ---------------------------------------------------------------
        # Security Group for ElastiCache
        # ---------------------------------------------------------------
        self.redis_sg = ec2.SecurityGroup(
            self,
            "RedisSecurityGroup",
            vpc=vpc,
            security_group_name="thereview-redis-sg",
            description="Allow Redis access from ECS tasks",
            allow_all_outbound=False,
        )

        self.redis_sg.add_ingress_rule(
            peer=ec2.Peer.ipv4(vpc.vpc_cidr_block),
            connection=ec2.Port.tcp(6379),
            description="Redis from VPC",
        )

        # ---------------------------------------------------------------
        # RDS PostgreSQL (Free Tier: db.t3.micro)
        # ---------------------------------------------------------------
        self.database = rds.DatabaseInstance(
            self,
            "TheReviewDb",
            instance_identifier="thereview-db",
            engine=rds.DatabaseInstanceEngine.postgres(
                version=rds.PostgresEngineVersion.VER_15,
            ),
            instance_type=ec2.InstanceType.of(
                ec2.InstanceClass.T3,
                ec2.InstanceSize.MICRO,
            ),
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(
                subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
            ),
            security_groups=[self.rds_sg],
            database_name="thereview_reviews",
            credentials=rds.Credentials.from_password(
                username="thereview_app",
                password=cdk.SecretValue.unsafe_plain_text("TheReview2026!"),
            ),
            allocated_storage=20,  # Free tier: 20 GB
            max_allocated_storage=20,
            multi_az=False,  # Free tier: single AZ only
            publicly_accessible=False,
            deletion_protection=False,  # For easy teardown
            removal_policy=RemovalPolicy.DESTROY,
            backup_retention=Duration.days(1),
        )

        # Store the endpoint for ECS
        self.db_endpoint = self.database.db_instance_endpoint_address
        self.db_port = self.database.db_instance_endpoint_port

        # ---------------------------------------------------------------
        # ElastiCache Redis (Free Tier: cache.t3.micro)
        # ---------------------------------------------------------------
        # Subnet group - tells ElastiCache which subnets to use
        redis_subnet_group = elasticache.CfnSubnetGroup(
            self,
            "RedisSubnetGroup",
            cache_subnet_group_name="thereview-redis-subnets",
            description="Subnets for TheReview Redis",
            subnet_ids=[s.subnet_id for s in vpc.private_subnets],
        )

        self.redis_cluster = elasticache.CfnCacheCluster(
            self,
            "TheReviewRedis",
            cluster_name="thereview-redis",
            engine="redis",
            cache_node_type="cache.t3.micro",
            num_cache_nodes=1,
            cache_subnet_group_name=redis_subnet_group.cache_subnet_group_name,
            vpc_security_group_ids=[self.redis_sg.security_group_id],
        )

        self.redis_cluster.add_dependency(redis_subnet_group)

        # ---------------------------------------------------------------
        # Outputs
        # ---------------------------------------------------------------
        CfnOutput(self, "DbEndpoint", value=self.db_endpoint)
        CfnOutput(self, "DbPort", value=self.db_port)
        CfnOutput(
            self,
            "RedisEndpoint",
            value=self.redis_cluster.attr_redis_endpoint_address,
        )
        CfnOutput(
            self,
            "RedisPort",
            value=self.redis_cluster.attr_redis_endpoint_port,
        )
        # In production, credentials would come from Secrets Manager
        # using rds.Credentials.from_generated_secret() + ECS secrets integration
