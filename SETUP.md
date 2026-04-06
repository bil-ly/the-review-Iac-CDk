# TheReview - AWS CDK Infrastructure Setup Guide
> Study guide for BMW Full Stack Developer interview. Everything here was deployed hands-on.

---

## Architecture Overview

```
                          ┌─────────────────────────────────────┐
                          │           CloudFront CDN             │
                          │   https://dgqbhfkog47r7.cloudfront.net  │
                          └──────┬──────────────┬───────────────┘
                                 │              │
                          /static/*        /api/* /auth/*
                                 │              │
                          ┌──────▼──────┐ ┌─────▼──────────────┐
                          │  S3 Bucket  │ │  Application Load  │
                          │  (Flutter   │ │  Balancer (ALB)    │
                          │   Web App)  │ │                    │
                          └─────────────┘ └─────┬──────────────┘
                                                │
                                    ┌───────────▼───────────────┐
                                    │   ECS Fargate Service     │
                                    │   (FastAPI container)     │
                                    │   Private Subnet          │
                                    └──┬────────┬────────┬──────┘
                                       │        │        │
                                 ┌─────▼──┐ ┌───▼───┐ ┌──▼──────────┐
                                 │  RDS   │ │ Redis │ │  MongoDB    │
                                 │Postgres│ │ElastiC│ │  Atlas      │
                                 │Private │ │Private│ │  (External) │
                                 └────────┘ └───────┘ └─────────────┘

    ┌──────────────────────────────────────────────────────────────────┐
    │  Event-Driven Pipeline                                          │
    │  SNS Topics → SQS Queues → Lambda Functions                     │
    │  (review-created, review-updated, user-registered)              │
    └──────────────────────────────────────────────────────────────────┘

    ┌──────────────────────────────────────────────────────────────────┐
    │  Step Functions State Machine                                    │
    │  Validate → Choice → Analyze Sentiment → Store → Notify         │
    └──────────────────────────────────────────────────────────────────┘

    ┌──────────────────────────────────────────────────────────────────┐
    │  Observability: CloudWatch Dashboard + Alarms + Log Groups       │
    │  Security: KMS Customer Managed Key + Secrets Manager            │
    └──────────────────────────────────────────────────────────────────┘
```

---

## Prerequisites

### 1. AWS Account & IAM
```bash
# Created IAM user with AdministratorAccess (for learning only)
# In production: use least-privilege policies per service
aws configure
# Region: eu-north-1 (Stockholm)
# Output: json
```

**BMW talking point:** "I understand the principle of least privilege. For production, I'd create scoped IAM policies per service - ECS task roles only get the permissions they need, not admin access."

### 2. Install CDK
```bash
npm install -g aws-cdk
cdk --version
```

### 3. Bootstrap CDK
```bash
# One-time setup per account/region - creates S3 bucket + IAM roles for CDK
cdk bootstrap aws://886452735849/eu-north-1
```
**What bootstrap does:** Creates a CloudFormation stack (`CDKToolkit`) with an S3 bucket for assets (Docker images, Lambda code), IAM roles for deployment, and an ECR repository.

---

## Project Setup

```bash
mkdir infra && cd infra
cdk init app --language python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Multi-Stack Architecture
We use **multiple focused stacks** instead of one monolith:

```
app.py                          # CDK app entry point
infra/
  network_stack.py              # VPC, subnets, NAT gateway
  secrets_stack.py              # KMS key, Secrets Manager
  data_stack.py                 # RDS PostgreSQL, ElastiCache Redis
  ecs_stack.py                  # ECS Fargate, ALB, ECR
  storage_stack.py              # S3, CloudFront
  events_stack.py               # SNS, SQS, Lambda
  stepfunctions_stack.py        # Step Functions state machine
  monitoring_stack.py           # CloudWatch dashboard, alarms
```

**Why multiple stacks?**
- Independent deployment (update ECS without touching the database)
- Blast radius control (a failed ECS deploy doesn't break your VPC)
- Clear ownership boundaries (data team owns data_stack, etc.)
- Parallel deployment where possible

**Stack dependency order:**
```
NetworkStack → DataStack → EcsStack
             → SecretsStack
             → StorageStack
             → EventsStack → StepFunctionsStack
             → MonitoringStack
```

---

## Stack-by-Stack Breakdown

### 1. NetworkStack (VPC)

**What it creates:**
- VPC spanning 2 Availability Zones
- 2 Public subnets (for ALB)
- 2 Private subnets with egress (for ECS tasks, RDS, Redis)
- 1 NAT Gateway (allows private subnets to reach internet)
- Internet Gateway

**Why NAT Gateway?**
ECS tasks in private subnets need internet access to pull Docker images from ECR and connect to external services (MongoDB Atlas). NAT Gateway provides outbound internet without exposing tasks to inbound traffic.

**Key CDK code:**
```python
self.vpc = ec2.Vpc(
    self, "TheReviewVpc",
    max_azs=2,              # 2 Availability Zones for redundancy
    nat_gateways=1,          # 1 to save cost ($32/month)
    subnet_configuration=[
        ec2.SubnetConfiguration(name="Public", subnet_type=ec2.SubnetType.PUBLIC),
        ec2.SubnetConfiguration(name="Private", subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
    ],
)
```

**BMW talking point:** "I used 2 AZs for high availability. If one AZ goes down, the ALB routes to the other. I used 1 NAT gateway to save cost - in production I'd use 2 (one per AZ) for fault tolerance."

---

### 2. SecretsStack (KMS + Secrets Manager)

**What it creates:**
- KMS Customer Managed Key (CMK) with auto-rotation
- Secrets Manager secrets for DB credentials and JWT

**Why KMS over default encryption?**
- Customer managed keys give you control over key rotation, access policies, and audit trails
- You can see who accessed which secret in CloudTrail
- Required for compliance (GDPR, SOC2)

**Key CDK code:**
```python
self.master_key = kms.Key(
    self, "MasterKey",
    alias="alias/thereview-master",
    enable_key_rotation=True,    # Auto-rotate every year
    removal_policy=RemovalPolicy.DESTROY,
)

secrets.Secret(
    self, "DbCredentials",
    secret_name="thereview/db-credentials",
    encryption_key=self.master_key,
    generate_secret_string=secrets.SecretStringGenerator(
        secret_string_template='{"username":"thereview_app"}',
        generate_string_key="password",
    ),
)
```

**BMW talking point:** "I used customer managed KMS keys with automatic rotation. In production, ECS tasks would pull secrets at runtime via the Secrets Manager integration rather than hardcoding them as environment variables."

---

### 3. DataStack (RDS + ElastiCache)

**What it creates:**
- RDS PostgreSQL 15 (db.t3.micro, free tier)
- ElastiCache Redis (cache.t3.micro, free tier)
- Security groups allowing only VPC traffic

**Why managed databases?**
- Automated backups and point-in-time recovery
- Multi-AZ failover (one toggle for production)
- Automated patching
- CloudWatch monitoring built-in
- "At BMW, you'd never run a database in a container in production"

**L1 vs L2 constructs:**
- RDS uses **L2** (`rds.DatabaseInstance`) - high-level, sensible defaults
- ElastiCache uses **L1** (`elasticache.CfnCacheCluster`) - raw CloudFormation, no L2 exists yet

```python
# L2 construct (RDS) - high level, handles subnet groups automatically
self.database = rds.DatabaseInstance(self, "TheReviewDb",
    engine=rds.DatabaseInstanceEngine.postgres(version=rds.PostgresEngineVersion.VER_15),
    instance_type=ec2.InstanceType.of(ec2.InstanceClass.T3, ec2.InstanceSize.MICRO),
    vpc=vpc,
    vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
)

# L1 construct (ElastiCache) - raw CloudFormation, must manage subnet group yourself
redis_subnet_group = elasticache.CfnSubnetGroup(self, "RedisSubnetGroup",
    cache_subnet_group_name="thereview-redis-subnets",
    subnet_ids=[s.subnet_id for s in vpc.private_subnets],
)
```

**BMW talking point:** "I understand the CDK construct levels. L1 maps 1:1 to CloudFormation resources. L2 adds sensible defaults and convenience methods. L3 are opinionated patterns that create multiple resources. When an L2 doesn't exist (like ElastiCache), you drop down to L1."

---

### 4. EcsStack (Fargate + ALB)

**What it creates:**
- ECS Cluster with Container Insights
- Fargate Service with Application Load Balancer (L3 pattern)
- Docker image built from local Dockerfile → pushed to ECR
- CloudWatch Log Group for container logs
- Health check configuration

**Why Fargate over EC2?**
- No cluster capacity planning
- No OS patching
- Pay per task, not per instance
- Simpler IAM (no EC2 instance roles)

**Key CDK code (L3 pattern):**
```python
# This single construct creates: ALB + Target Group + ECS Service + Task Def + Security Groups
self.fargate_service = ecs_patterns.ApplicationLoadBalancedFargateService(
    self, "TheReviewApi",
    cluster=self.cluster,
    cpu=512, memory_limit_mib=1024,
    desired_count=1,
    task_image_options=ecs_patterns.ApplicationLoadBalancedTaskImageOptions(
        image=ecs.ContainerImage.from_asset("../backend"),  # Builds Docker image locally
        container_port=8000,
        environment={
            "ENVIRONMENT": "production",
            "POSTGRES_HOST": db_endpoint,        # Cross-stack reference
            "REDIS_HOST": f"redis://{redis_endpoint}:{redis_port}",
            "MONGODB_URL": mongodb_url,          # Atlas connection string
        },
    ),
)
```

**Docker image flow:**
1. CDK builds the Docker image from `../backend/Dockerfile`
2. Pushes it to ECR (Elastic Container Registry)
3. ECS pulls from ECR to run the task

**BMW talking point:** "I used the L3 ApplicationLoadBalancedFargateService pattern which creates 6+ resources in one construct. The Docker image is built locally by CDK and pushed to ECR automatically. In production with CI/CD, you'd use CodePipeline to build images and CodeDeploy for blue/green deployments."

---

### 5. StorageStack (S3 + CloudFront)

**What it creates:**
- S3 bucket (BlockPublicAccess.BLOCK_ALL) for Flutter web frontend
- CloudFront distribution with Origin Access Identity (OAI)
- Multi-origin pattern: S3 for frontend, ALB for API

**The mixed content problem we solved:**
```
Browser (HTTPS) → CloudFront (HTTPS) → ALB (HTTP) ← blocked!
```
Browsers block HTTPS pages from making HTTP requests. Solution: put both frontend AND API behind CloudFront:
```
Browser → CloudFront → /static/* → S3 (frontend)
                     → /api/*   → ALB (backend)
                     → /auth/*  → ALB (backend)
```

**Key CDK code:**
```python
# Default behavior: S3 (frontend)
distribution = cloudfront.Distribution(self, "CDN",
    default_behavior=cloudfront.BehaviorOptions(origin=origins.S3Origin(bucket)),
)

# Additional behavior: ALB (API)
distribution.add_behavior("/api/*",
    origins.HttpOrigin(alb_dns_name),
    allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
    cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,  # Don't cache API responses
)
```

**Frontend deployment:**
```bash
cd frontend && flutter build web
aws s3 sync build/web s3://thereview-frontend-886452735849 --delete
aws cloudfront create-invalidation --distribution-id E3I3V2UI14IPXW --paths "/*"
```

**BMW talking point:** "I used CloudFront as a reverse proxy for both the frontend and API to solve mixed content issues. The S3 bucket has all public access blocked - CloudFront accesses it via an OAI. API responses are never cached (CachePolicy.CACHING_DISABLED)."

---

### 6. EventsStack (SNS + SQS + Lambda)

**What it creates:**
- 3 SNS Topics: review-created, review-updated, user-registered
- 3 SQS Queues: analytics-queue, notifications-queue, dead-letter-queue
- 2 Lambda Functions: analytics-processor, notification-processor
- SNS → SQS subscriptions (fan-out pattern)
- SQS → Lambda event source mappings

**Fan-out pattern:**
```
SNS Topic (review-created)
    ├── → SQS (analytics-queue) → Lambda (analytics-processor)
    └── → SQS (notifications-queue) → Lambda (notification-processor)
```

One event, multiple consumers. Each consumer processes independently. If analytics fails, notifications still work.

**Dead Letter Queue (DLQ):**
Messages that fail processing 3 times get moved to the DLQ for investigation instead of being lost.

```python
dlq = sqs.Queue(self, "DLQ", queue_name="thereview-dlq")

analytics_queue = sqs.Queue(self, "AnalyticsQueue",
    dead_letter_queue=sqs.DeadLetterQueue(max_receive_count=3, queue=dlq),
)
```

**BMW talking point:** "I implemented the SNS fan-out pattern where a single event triggers multiple independent consumers via SQS. The DLQ ensures no messages are lost - after 3 failed processing attempts, messages go to the DLQ for investigation. This is exactly the pattern BMW uses for event-driven microservices."

---

### 7. StepFunctionsStack

**What it creates:**
- 4 Lambda functions: validate, analyze-sentiment, store, notify
- State machine with Choice state for branching logic
- X-Ray tracing and CloudWatch logging

**State machine flow:**
```
Start → Validate Review → Choice (valid?)
                            ├── Yes → Analyze Sentiment → Store Review → Notify → Success
                            └── No  → Rejected
```

**Key CDK code:**
```python
# Choice state - branching logic
choice = sfn.Choice(self, "IsValid?")
choice.when(sfn.Condition.boolean_equals("$.valid", True), analyze_step)
choice.otherwise(rejected_state)

# Chain
definition = validate_step.next(choice)

sfn.StateMachine(self, "ReviewPipeline",
    definition_body=sfn.DefinitionBody.from_chainable(definition),
    tracing_enabled=True,  # X-Ray
)
```

**BMW talking point:** "Step Functions orchestrate multi-step workflows with built-in error handling and retry logic. Each step is a Lambda function that can be tested independently. X-Ray tracing gives you end-to-end visibility across the entire workflow."

---

### 8. MonitoringStack (CloudWatch)

**What it creates:**
- CloudWatch Dashboard (TheReview-Overview)
- Metric filter on ECS log group (counts ERROR occurrences)
- Alarm on DLQ depth (fires when messages accumulate)

**Key CDK code:**
```python
# Alarm: DLQ has messages = something is broken
cloudwatch.Alarm(self, "DlqAlarm",
    metric=dlq_metric,
    threshold=1,
    evaluation_periods=1,
    alarm_description="Messages in DLQ - processing failures detected",
)
```

**BMW talking point:** "I set up proactive monitoring with CloudWatch. The DLQ alarm catches processing failures before they become customer-impacting. In production, I'd add SNS notifications to page on-call engineers when alarms fire."

---

## Deployment Commands

```bash
cd infra && source .venv/bin/activate

# Preview what will be created/changed
cdk diff TheReview-Network

# Generate CloudFormation template (useful for debugging)
cdk synth TheReview-Network

# Deploy a single stack
cdk deploy TheReview-Network --require-approval never

# Deploy all stacks (respects dependency order)
cdk deploy --all --require-approval never

# Tear down everything
cdk destroy --all
```

### Bypassing CloudFormation for ECS Updates
When CloudFormation is too slow (stuck rollbacks), update ECS directly:
```bash
# Register new task definition
aws ecs register-task-definition --cli-input-json file://taskdef.json

# Force new deployment
aws ecs update-service --cluster thereview-cluster --service thereview-api \
    --task-definition thereview-api:5 --force-new-deployment
```

---

## Errors We Hit & How We Fixed Them

### 1. Docker Entrypoint Infinite Loop
**Problem:** `pg_isready` looped forever waiting for localhost Postgres on ECS.
**Fix:** Made entrypoint environment-aware - skip service checks when `ENVIRONMENT=production`.

### 2. Mixed Content (HTTPS → HTTP)
**Problem:** CloudFront (HTTPS) frontend calling ALB (HTTP) blocked by browser.
**Fix:** Added ALB as additional CloudFront origin for `/api/*` paths.

### 3. ECS OOM Crash Loop
**Problem:** Dockerfile CMD ran 4 Uvicorn workers in 512 MB → workers killed by OOM.
**Fix:** Increased to 512 CPU / 1024 MB, override CMD to 1 worker.

### 4. CloudFormation Stuck Rollback
**Problem:** CDK Ctrl+C doesn't stop CloudFormation. Rollback gets stuck on unstable ECS service.
**Fix:** `aws cloudformation continue-update-rollback --resources-to-skip` to unstick, then bypass CF entirely.

### 5. DocumentDB Not Available on Free Plan
**Problem:** AWS free plan only supports `aurora-postgresql`, not DocumentDB.
**Fix:** Use MongoDB Atlas free tier instead (external to AWS, connects via NAT gateway).

### 6. ElastiCache L1 Naming
**Problem:** Used `subnet_group_name` instead of `cache_subnet_group_name` (L1 construct follows CloudFormation naming exactly).
**Fix:** Always check CloudFormation docs for L1 property names.

---

## Key Concepts for BMW Interview

### Infrastructure as Code (IaC)
"I used CDK (Python) which synthesizes to CloudFormation templates. Benefits: version controlled, repeatable, reviewable in PRs, self-documenting."

### Immutable Infrastructure
"ECS Fargate tasks are immutable - you don't SSH in and modify them. You build a new Docker image, register a new task definition, and deploy. If it fails, roll back to the previous version."

### VPC Networking
"Public subnets for internet-facing resources (ALB). Private subnets for everything else (ECS, RDS, Redis). NAT gateway provides outbound internet for private subnets without exposing them."

### Container Orchestration
"ECS manages container lifecycle - health checks, auto-restart, rolling deployments. Fargate abstracts the underlying EC2 instances entirely. EKS is for when you need Kubernetes-specific features."

### Event-Driven Architecture
"SNS/SQS fan-out decouples producers from consumers. The review service publishes an event and doesn't care who processes it. Adding a new consumer is just adding another SQS subscription."

### Managed Services vs Self-Hosted
"RDS over PostgreSQL in a container because: automated backups, failover, patching. Same for ElastiCache. The undifferentiated heavy lifting should be AWS's problem, not yours."

### CloudFormation Lifecycle
"CDK → CloudFormation template → CloudFormation executes it. CF tracks all resources, handles dependency ordering, and rolls back on failure. Downside: slow rollbacks for ECS service updates."

---

## AWS Services Used (BMW Required Skills)

| Service | What We Used It For |
|---------|-------------------|
| **SNS** | 3 event topics (fan-out pattern) |
| **SQS** | Analytics + notifications queues + DLQ |
| **S3** | Flutter web frontend hosting |
| **ECS** | Fargate service running FastAPI container |
| **Lambda** | Event processors + Step Function steps |
| **KMS** | Customer managed encryption key |
| **Secrets Manager** | DB credentials + JWT secrets |
| **CloudWatch** | Dashboard, alarms, log groups, metric filters |
| **CDK** | 9 stacks, Python, multi-stack architecture |
| **IAM** | Task roles, execution roles, KMS policies |
| **Step Functions** | Review processing pipeline with Choice state |
| **CloudFront** | CDN + reverse proxy (mixed content fix) |
| **RDS** | Managed PostgreSQL for review data |
| **ElastiCache** | Managed Redis for caching/2FA |
| **ECR** | Docker image registry |
| **VPC** | Network isolation, public/private subnets |

---

## What I'd Do Differently in Production

1. **Secrets:** Use `rds.Credentials.from_generated_secret()` + ECS secrets integration instead of env vars
2. **CI/CD:** CodePipeline → CodeBuild → CodeDeploy for blue/green ECS deployments
3. **Multi-AZ:** 2 NAT gateways, Multi-AZ RDS, Redis cluster mode
4. **WAF:** AWS WAF on CloudFront for DDoS/bot protection
5. **Route 53:** Custom domain with SSL certificate from ACM
6. **Auto-scaling:** ECS service auto-scaling based on CPU/memory metrics
7. **Tagging:** Cost allocation tags on every resource
8. **Monitoring:** SNS notifications on CloudWatch alarms → PagerDuty/Slack
