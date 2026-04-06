"""
Network Stack - VPC Foundation
===============================
Creates the VPC that all other resources live in.

Why a dedicated VPC instead of the default VPC?
- Default VPC has all public subnets (security risk)
- Custom VPC lets us control subnet layout, NAT, and security groups
- Production pattern: private subnets for databases/containers, public for load balancers
"""
from aws_cdk import (
    Stack,
    aws_ec2 as ec2,
    CfnOutput,
)
from constructs import Construct


class NetworkStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ---------------------------------------------------------------
        # VPC with public and private subnets across 2 AZs
        # ---------------------------------------------------------------
        # Why 2 AZs? High availability at minimum cost.
        # AWS best practice: always deploy across multiple AZs.
        # At BMW, this would be 3 AZs for production workloads.
        self.vpc = ec2.Vpc(
            self,
            "TheReviewVpc",
            vpc_name="thereview-vpc",
            max_azs=2,
            nat_gateways=1,  # 1 NAT gateway (saves cost vs 1-per-AZ)
            subnet_configuration=[
                # Public subnets: ALB, NAT Gateway sit here
                ec2.SubnetConfiguration(
                    name="Public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
                # Private subnets: ECS tasks, databases, Lambda
                ec2.SubnetConfiguration(
                    name="Private",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24,
                ),
            ],
        )

        # ---------------------------------------------------------------
        # Outputs - other stacks and debugging
        # ---------------------------------------------------------------
        CfnOutput(self, "VpcId", value=self.vpc.vpc_id)
        CfnOutput(
            self,
            "PrivateSubnets",
            value=",".join([s.subnet_id for s in self.vpc.private_subnets]),
        )
        CfnOutput(
            self,
            "PublicSubnets",
            value=",".join([s.subnet_id for s in self.vpc.public_subnets]),
        )
