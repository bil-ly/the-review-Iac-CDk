"""
Storage Stack - S3 + CloudFront
=================================
Hosts the Flutter web frontend and proxies API calls to the backend.

Why S3 + CloudFront instead of a web server?
- S3 static hosting is practically free for low traffic
- CloudFront CDN serves from edge locations worldwide (fast for BMW's global teams)
- No servers to manage, patch, or scale
- CloudFront provides HTTPS, caching, and DDoS protection
- This pattern is standard for SPAs (React, Angular, Flutter Web)

Why route API calls through CloudFront?
- Single domain = no CORS issues, no mixed content (HTTPS everywhere)
- CloudFront handles TLS termination for the API too
- This is the production pattern at companies like BMW
"""
from aws_cdk import (
    Stack,
    RemovalPolicy,
    Duration,
    aws_s3 as s3,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_s3_deployment as s3_deploy,
    aws_elasticloadbalancingv2 as elbv2,
    CfnOutput,
)
from constructs import Construct


class StorageStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, alb_dns_name: str = None, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ---------------------------------------------------------------
        # S3 Bucket for Flutter Web build
        # ---------------------------------------------------------------
        self.website_bucket = s3.Bucket(
            self,
            "WebsiteBucket",
            bucket_name=f"thereview-frontend-886452735849",
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
        )

        # ---------------------------------------------------------------
        # ALB Origin - proxy API requests to backend
        # ---------------------------------------------------------------
        alb_origin = origins.HttpOrigin(
            alb_dns_name or "TheRev-TheRe-DnnqYrsfGRPC-900995881.eu-north-1.elb.amazonaws.com",
            protocol_policy=cloudfront.OriginProtocolPolicy.HTTP_ONLY,
        )

        # ---------------------------------------------------------------
        # CloudFront Distribution
        # ---------------------------------------------------------------
        # Default behavior: serve frontend from S3
        # Additional behaviors: proxy /api/*, /auth/*, /health* to ALB
        self.distribution = cloudfront.Distribution(
            self,
            "WebsiteDistribution",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_identity(
                    self.website_bucket,
                ),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cloudfront.CachePolicy.CACHING_OPTIMIZED,
            ),
            additional_behaviors={
                # Route API calls to the ALB
                "/api/*": cloudfront.BehaviorOptions(
                    origin=alb_origin,
                    viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                    cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
                    origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER,
                    allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
                ),
                "/auth/*": cloudfront.BehaviorOptions(
                    origin=alb_origin,
                    viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                    cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
                    origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER,
                    allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
                ),
                "/health*": cloudfront.BehaviorOptions(
                    origin=alb_origin,
                    viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                    cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
                    origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER,
                    allowed_methods=cloudfront.AllowedMethods.ALLOW_GET_HEAD,
                ),
            },
            default_root_object="index.html",
            error_responses=[
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_page_path="/index.html",
                    response_http_status=200,
                    ttl=Duration.seconds(0),
                ),
                cloudfront.ErrorResponse(
                    http_status=403,
                    response_page_path="/index.html",
                    response_http_status=200,
                    ttl=Duration.seconds(0),
                ),
            ],
        )

        # ---------------------------------------------------------------
        # Outputs
        # ---------------------------------------------------------------
        CfnOutput(self, "BucketName", value=self.website_bucket.bucket_name)
        CfnOutput(
            self,
            "DistributionUrl",
            value=f"https://{self.distribution.distribution_domain_name}",
            description="CloudFront URL for the frontend",
        )
        CfnOutput(
            self,
            "DistributionId",
            value=self.distribution.distribution_id,
        )
