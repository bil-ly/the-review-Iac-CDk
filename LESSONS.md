# TheReview AWS Deployment -- Complete Session Lessons
## BMW Interview Preparation Study Guide

> **Date:** April 2026
> **Project:** TheReview -- A review aggregation platform (FastAPI backend + Flutter web frontend)
> **AWS Account:** billy_production (886452735849)
> **Region:** eu-north-1 (Stockholm)
> **BMW Role Requirements:** SNS, SQS, S3, ECS, Lambda, KMS, Secret Manager, CloudWatch, CDK, IAM, Step Functions, Containerization

This document is a chronological, deeply-explained walkthrough of every step taken to deploy TheReview on AWS. Every error, every fix, every architectural decision is documented with the **why** behind it. Use this as study material the night before the interview.

---

## Table of Contents

1. [Phase 0: Prerequisites and Account Setup](#phase-0-prerequisites-and-account-setup)
2. [Phase 1: CDK Project Setup](#phase-1-cdk-project-setup)
3. [Phase 2: Stack Structure Design](#phase-2-stack-structure-design)
4. [Phase 3: Network Stack (VPC)](#phase-3-network-stack-vpc)
5. [Phase 4: Secrets Stack (KMS + Secrets Manager)](#phase-4-secrets-stack-kms--secrets-manager)
6. [Phase 5: Storage Stack (S3 + CloudFront)](#phase-5-storage-stack-s3--cloudfront)
7. [Phase 6: Events Stack (SNS + SQS + Lambda)](#phase-6-events-stack-sns--sqs--lambda)
8. [Phase 7: ECS Stack (Fargate + ECR)](#phase-7-ecs-stack-fargate--ecr)
9. [Phase 8: Step Functions](#phase-8-step-functions)
10. [Phase 9: CloudWatch Monitoring](#phase-9-cloudwatch-monitoring)
11. [Phase 10: Frontend Deployment](#phase-10-frontend-deployment)
12. [Phase 11: Adding RDS + ElastiCache](#phase-11-adding-rds--elasticache)
13. [Errors and Lessons Learned](#errors-and-lessons-learned)
14. [Complete Architecture Diagram](#complete-architecture-diagram)
15. [BMW Interview Talking Points](#bmw-interview-talking-points)
16. [How They All Work Together](#how-they-all-work-together)
17. [What I Would Do Differently in Production](#what-i-would-do-differently-in-production)

---

## Phase 0: Prerequisites and Account Setup

### Step 0.1: Created AWS Account

Created a new AWS account named **billy_production** and selected the **eu-north-1 (Stockholm)** region. Stockholm was chosen because it is geographically close to BMW's European operations and provides low latency for EU-based users.

**Why a dedicated account?** In enterprise environments like BMW, you never deploy into the root/management account. AWS Organizations is used to create separate accounts for dev, staging, and production. This provides blast-radius isolation -- if something goes wrong in dev, production is untouched.

### Step 0.2: Created IAM User

Created an IAM user named **bllly.cpp** through the AWS Console. This user was intended for programmatic access (CLI) and console access.

**What is IAM?** Identity and Access Management is the service that controls WHO can do WHAT on WHICH resources. Every single AWS API call is authorized through IAM. It is the foundation of everything in AWS.

### Step 0.3: SECURITY INCIDENT -- Access Keys Exposed

**What happened:** During setup, the IAM user's access key ID and secret access key were accidentally shared in a chat conversation.

**Why this is critical:**
- AWS access keys are equivalent to a username + password for your entire AWS account
- Anyone with those keys can create resources, delete resources, access data, and rack up charges
- Automated bots scan public repositories and chat logs for AWS keys -- compromised keys can be exploited within minutes
- AWS reports that credential leakage is the #1 cause of cloud security incidents

**What we did immediately:**
1. Went to IAM Console -> Users -> bllly.cpp -> Security Credentials
2. Deactivated the compromised access key
3. Deleted the compromised access key
4. Generated a brand new access key pair
5. Updated local `~/.aws/credentials` with the new key

**What to check after key exposure:**
- AWS CloudTrail logs for any unauthorized API calls during the exposure window
- Any resources created that you did not create (crypto miners are common)
- Any IAM changes (new users, new roles, policy attachments)

**BMW Interview Talking Point:**
> "I had a real-world security incident where credentials were accidentally exposed. I immediately rotated the keys, audited CloudTrail for unauthorized access, and used it as a lesson to implement proper secrets management. In production, I would use IAM Identity Center with temporary credentials rather than long-lived access keys, and enforce MFA on all human users. AWS recommends never using long-lived credentials -- temporary credentials via IAM roles and STS AssumeRole are the standard."

**Commands to rotate keys:**
```bash
# Delete old key
aws iam delete-access-key --user-name bllly.cpp --access-key-id AKIA...OLD

# Create new key
aws iam create-access-key --user-name bllly.cpp

# Update local config
aws configure
# Enter new Access Key ID and Secret Access Key
```

### Step 0.4: IAM Permissions -- Principle of Least Privilege

Initially, the IAM user **bllly.cpp** had ZERO permissions. The only permission attached was `IAMUserChangePassword`, which is the default self-service password policy. Attempting any AWS operation (even `aws s3 ls`) returned:

```
An error occurred (AccessDenied) when calling the ListBuckets operation:
Access Denied
```

**What is Principle of Least Privilege?**
Every user and service should have the absolute minimum permissions required to do their job -- nothing more. If a developer only needs to read S3 buckets, they should not have permission to delete them. If a Lambda function only needs to write to one DynamoDB table, it should not have access to any other table.

**Why it matters at BMW:**
- BMW handles sensitive vehicle data (telemetry, customer information, connected car data)
- A compromised service with excessive permissions can access/destroy data it should never touch
- Compliance frameworks (ISO 27001, GDPR) mandate least privilege
- AWS Well-Architected Framework lists it as a security pillar fundamental

### Step 0.5: Added AdministratorAccess Policy

To proceed with learning, we attached the **AdministratorAccess** managed policy to the user. This grants full access to every AWS service and resource.

```
Policy ARN: arn:aws:iam::aws:policy/AdministratorAccess
Effect: Allow
Action: *
Resource: *
```

**Why this is OK for learning but NOT for production:**

| Learning Environment | Production (BMW) |
|---|---|
| AdministratorAccess for speed | Scoped policies per role |
| Single IAM user | IAM Identity Center (SSO) |
| Long-lived access keys | Temporary credentials (STS) |
| One AWS account | Multi-account via AWS Organizations |
| No MFA required | MFA enforced on all human access |

**What BMW would use instead:**
- **IAM Identity Center (formerly AWS SSO):** Federated identity from corporate Active Directory. Employees sign in with their BMW credentials, get temporary 1-hour AWS credentials
- **Permission Sets:** Pre-defined sets of permissions mapped to job roles (Developer, DevOps, ReadOnly)
- **Service Control Policies (SCPs):** Organization-level guardrails that restrict what ANY user can do, even administrators
- **IAM Roles for services:** Every Lambda, ECS task, EC2 instance uses a role -- never hardcoded credentials

### Step 0.6: Installed AWS CLI

```bash
# Download and install AWS CLI v2
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
unzip awscliv2.zip
sudo ./aws/install

# Verify
aws --version
# aws-cli/2.x.x Python/3.x.x Linux/x86_64

# Configure with credentials
aws configure
# AWS Access Key ID: AKIA...
# AWS Secret Access Key: ****
# Default region name: eu-north-1
# Default output format: json
```

**What `aws configure` creates:**
- `~/.aws/credentials` -- stores access key ID and secret access key
- `~/.aws/config` -- stores region and output format

**Why eu-north-1?** Stockholm data center. BMW operates primarily in Europe, so EU regions minimize latency and satisfy GDPR data residency requirements.

### Step 0.7: Installed AWS CDK

```bash
# CDK requires Node.js
npm install -g aws-cdk

# Verify
cdk --version
```

**What is AWS CDK?** Cloud Development Kit -- Infrastructure as Code (IaC) using real programming languages (Python, TypeScript, Java, Go) instead of YAML/JSON templates. CDK synthesizes your code into CloudFormation templates, which AWS then executes.

**CDK vs Terraform vs CloudFormation:**

| Feature | CDK | Terraform | CloudFormation |
|---|---|---|---|
| Language | Python, TS, Java, Go | HCL | YAML/JSON |
| Abstraction | High (L2/L3 constructs) | Medium | Low |
| State | CloudFormation manages | Terraform state file | CloudFormation manages |
| AWS-native | Yes | No (multi-cloud) | Yes |
| Loops/conditionals | Full language power | HCL limitations | Limited |

---

## Phase 1: CDK Project Setup

### Step 1.1: Created Infrastructure Directory

```bash
mkdir infra
cd infra
```

**Why a separate `infra/` directory?** The project structure is:
```
TheReview/
  backend/       # FastAPI Python application
  frontend/      # Flutter web/mobile application
  infra/         # AWS CDK infrastructure code
```

Separating infrastructure from application code is a best practice because:
- Different teams may own infrastructure vs application code
- Infrastructure has different testing, review, and deployment cycles
- CDK has its own dependencies (aws-cdk-lib) that should not pollute the app's requirements
- You can version and deploy infrastructure independently

### Step 1.2: Initialized CDK Project

```bash
cdk init app --language python
```

This generated:
- `app.py` -- Entry point, defines stacks
- `infra/` -- Python package for stack definitions
- `cdk.json` -- CDK configuration
- `requirements.txt` -- Python dependencies
- `.venv/` -- Virtual environment

**Why Python for CDK?** The backend is already Python (FastAPI), so the team can write and review infrastructure code in the same language. TypeScript is the other popular choice (CDK was originally written in TypeScript), but Python keeps the entire project in one language.

### Step 1.3: Fixed Virtual Environment Issues

The generated `.venv` was broken -- it had no `activate` script. This is a known issue with some CDK init versions.

**Fix:**
```bash
# Remove broken venv
rm -rf .venv

# Recreate properly
python3 -m venv .venv

# Activate
source .venv/bin/activate

# Install CDK dependencies
pip install -r requirements.txt
```

**Lesson:** Always verify your virtual environment works before installing dependencies. A broken venv will cause confusing import errors later.

### Step 1.4: CDK Bootstrap

```bash
cdk bootstrap aws://886452735849/eu-north-1
```

**What bootstrapping does:**
CDK bootstrap creates a CloudFormation stack called **CDKToolkit** in your account/region. This stack provisions the resources CDK needs to deploy your stacks:

1. **S3 Bucket** (`cdk-hnb659fds-assets-886452735849-eu-north-1`) -- Stores CloudFormation templates, Lambda code ZIPs, and Docker image build contexts
2. **ECR Repository** (`cdk-hnb659fds-container-assets-886452735849-eu-north-1`) -- Stores Docker images built by CDK
3. **IAM Roles** -- Roles that CloudFormation assumes during deployment:
   - `cdk-hnb659fds-cfn-exec-role` -- CloudFormation execution role
   - `cdk-hnb659fds-deploy-role` -- CDK deploy role
   - `cdk-hnb659fds-file-publish-role` -- Asset publishing role
   - `cdk-hnb659fds-image-publish-role` -- Docker image publishing role
4. **SSM Parameter** -- Stores the bootstrap version for upgrade detection

**Bootstrap initially FAILED** because the IAM user had no permissions at this point. The error was:

```
An error occurred (AccessDeniedException) when calling CreateStack
```

This was the concrete lesson about IAM: without permissions, you cannot do ANYTHING in AWS. Even deploying the tooling that enables deployments requires permissions.

### Step 1.5: Chose Multi-Stack Architecture

Rather than putting all resources in a single stack, we split them into 8 independent stacks.

**Why multi-stack over single-stack?**

| Single Stack | Multi-Stack |
|---|---|
| One deployment deploys everything | Deploy only what changed |
| One failure rolls back everything | Failure isolated to one stack |
| One person owns everything | Different teams can own different stacks |
| Hits CloudFormation resource limits faster | Each stack has its own 500-resource limit |
| Longer deploy times | Parallel deployment possible |

**Real-world analogy:** At BMW, the networking team owns VPC/subnets, the security team owns KMS/Secrets, the platform team owns ECS/RDS, and the application team owns Lambda/Step Functions. Multi-stack maps naturally to team ownership.

---

## Phase 2: Stack Structure Design

### The Dependency Graph

```
                    app.py (orchestrator)
                         |
          +--------------+---------------+
          |              |               |
    NetworkStack    SecretsStack    StorageStack
          |                              |
     +----+----+                   (CloudFront +
     |         |                     S3 bucket)
  DataStack  EcsStack
  (RDS +     (Fargate +
  Redis)      ALB)

          EventsStack -------> StepFunctionsStack
        (SNS+SQS+Lambda)      (State Machine)

              MonitoringStack
            (CloudWatch Dashboard)
```

### Why Order Matters

CloudFormation deploys resources within a stack in dependency order. Across stacks, CDK respects explicit dependencies. Here is why order matters:

1. **NetworkStack must deploy first** -- The VPC is the "house" that everything else lives in. You cannot place an ECS task, RDS instance, or Lambda in a VPC that does not exist yet.

2. **DataStack depends on NetworkStack** -- RDS and ElastiCache need VPC subnets and security groups to know where to deploy and what traffic to allow.

3. **EcsStack depends on NetworkStack AND DataStack** -- The Fargate service needs the VPC for networking AND the database/cache endpoints for environment variables.

4. **SecretsStack, StorageStack, EventsStack have NO VPC dependency** -- These are regional services that do not live inside a VPC. They CAN deploy in parallel with NetworkStack.

### The app.py Wiring

```python
# app.py - This is the CDK entry point

# Foundation
network = NetworkStack(app, "TheReview-Network", env=env)
secrets = SecretsStack(app, "TheReview-Secrets", env=env)

# Data Layer - DEPENDS on network (needs VPC)
data = DataStack(app, "TheReview-Data", vpc=network.vpc, env=env)

# Application - DEPENDS on network AND data
ecs = EcsStack(
    app, "TheReview-ECS",
    vpc=network.vpc,
    db_endpoint=data.db_endpoint,
    db_port=data.db_port,
    redis_endpoint=data.redis_cluster.attr_redis_endpoint_address,
    redis_port=data.redis_cluster.attr_redis_endpoint_port,
    env=env,
)

# These are independent -- no VPC needed
storage = StorageStack(app, "TheReview-Storage", env=env)
events = EventsStack(app, "TheReview-Events", env=env)
stepfunctions = StepFunctionsStack(app, "TheReview-StepFunctions", env=env)
monitoring = MonitoringStack(app, "TheReview-Monitoring", env=env)
```

Notice how `data = DataStack(..., vpc=network.vpc)` passes the VPC object from the NetworkStack into the DataStack. This creates a CloudFormation cross-stack reference -- CDK automatically creates an Export in the Network stack and an ImportValue in the Data stack.

---

## Phase 3: Network Stack (VPC)

### What We Built

A custom VPC with 2 Availability Zones, public and private subnets, and a NAT Gateway.

### The Code Explained

```python
self.vpc = ec2.Vpc(
    self, "TheReviewVpc",
    vpc_name="thereview-vpc",
    max_azs=2,              # Use 2 Availability Zones
    nat_gateways=1,         # 1 NAT Gateway (cost optimization)
    subnet_configuration=[
        ec2.SubnetConfiguration(
            name="Public",
            subnet_type=ec2.SubnetType.PUBLIC,
            cidr_mask=24,   # 256 IP addresses per subnet
        ),
        ec2.SubnetConfiguration(
            name="Private",
            subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
            cidr_mask=24,
        ),
    ],
)
```

### Network Architecture Diagram

```
                       eu-north-1 (Stockholm)
  +================================================================+
  |                         VPC: 10.0.0.0/16                        |
  |                                                                  |
  |  +--- AZ: eu-north-1a ---+    +--- AZ: eu-north-1b ---+       |
  |  |                        |    |                        |       |
  |  |  Public: 10.0.0.0/24  |    |  Public: 10.0.1.0/24  |       |
  |  |  +------------------+  |    |  +------------------+  |       |
  |  |  | Internet Gateway |  |    |  |                  |  |       |
  |  |  | NAT Gateway      |  |    |  |  (no NAT here - |  |       |
  |  |  | ALB              |  |    |  |   cost saving)   |  |       |
  |  |  +------------------+  |    |  +------------------+  |       |
  |  |                        |    |                        |       |
  |  |  Private: 10.0.2.0/24 |    |  Private: 10.0.3.0/24 |       |
  |  |  +------------------+  |    |  +------------------+  |       |
  |  |  | ECS Tasks        |  |    |  | ECS Tasks        |  |       |
  |  |  | RDS Primary      |  |    |  | (failover AZ)    |  |       |
  |  |  | ElastiCache      |  |    |  |                  |  |       |
  |  |  +------------------+  |    |  +------------------+  |       |
  |  +------------------------+    +------------------------+       |
  +================================================================+
```

### Key Concepts Explained

**Public vs Private Subnets:**
- **Public subnet:** Has a route to the Internet Gateway. Resources here get public IP addresses and can be reached from the internet. The ALB (load balancer) sits here because users need to reach it.
- **Private subnet:** Has NO route to the Internet Gateway. Resources here are invisible from the internet. Databases and application containers sit here because they should never be directly accessible from the internet.

**NAT Gateway:**
- Private subnets have no internet access by default. But containers need to pull Docker images, call external APIs, etc.
- A NAT Gateway sits in a PUBLIC subnet and provides outbound-only internet access for private subnets
- Traffic flow: Private subnet -> NAT Gateway (in public subnet) -> Internet Gateway -> Internet
- NAT is one-way: internet CANNOT initiate connections to private resources
- NAT Gateways cost ~$32/month + data processing charges. We use 1 instead of 1-per-AZ to save money. In production (BMW), you would have 1 per AZ for redundancy.

**Why 2 Availability Zones:**
- An Availability Zone (AZ) is a physically separate data center within a region
- If one AZ goes down (power failure, flood, network issue), services in the other AZ continue running
- AWS SLA for multi-AZ architectures is 99.99% uptime
- 2 AZs is the minimum for high availability. BMW production would use 3.
- CIDR mask /24 gives 256 addresses per subnet (minus 5 reserved by AWS = 251 usable)

**Why databases and containers go in private subnets:**
- Databases contain sensitive data -- they should NEVER have a public IP
- Containers run application code with access to secrets -- attack surface must be minimized
- The only public-facing resource is the load balancer, which forwards traffic to private containers
- This is defense in depth: even if the load balancer is compromised, the attacker cannot reach the database directly

### Deployment

```bash
cdk deploy TheReview-Network
```

Deployed in approximately 2.5 minutes. Resources created by CloudFormation:
- 1 VPC
- 1 Internet Gateway (+ VPC Gateway Attachment)
- 1 NAT Gateway (+ 1 Elastic IP)
- 4 Subnets (2 public, 2 private)
- 4 Route Tables (one per subnet)
- Routes: public subnets -> IGW, private subnets -> NAT Gateway

---

## Phase 4: Secrets Stack (KMS + Secrets Manager)

### What We Built

A Customer Managed KMS encryption key with automatic rotation, and two Secrets Manager secrets (database credentials and JWT signing key).

### The Code Explained

**KMS Key:**
```python
self.kms_key = kms.Key(
    self, "TheReviewKey",
    alias="alias/thereview-master",
    description="Master encryption key for TheReview application",
    enable_key_rotation=True,   # Automatic annual rotation
    removal_policy=RemovalPolicy.DESTROY,
)
```

**Secrets Manager Secrets:**
```python
self.db_secret = secretsmanager.Secret(
    self, "DatabaseCredentials",
    secret_name="thereview/database",
    encryption_key=self.kms_key,  # Encrypted with OUR key, not AWS default
    generate_secret_string=secretsmanager.SecretStringGenerator(
        secret_string_template=json.dumps({
            "username": "thereview_app",
            "host": "will-be-updated-by-rds",
            "port": "5432",
            "dbname": "thereview_reviews",
        }),
        generate_string_key="password",    # Auto-generate this field
        exclude_punctuation=True,
        password_length=32,
    ),
)
```

### Key Concepts Explained

**KMS (Key Management Service):**
KMS manages encryption keys. Every encrypted resource in AWS (S3, RDS, Secrets Manager, EBS, etc.) uses a KMS key under the hood.

**AWS-Managed Keys vs Customer Managed Keys (CMKs):**

| AWS-Managed | Customer Managed (What We Used) |
|---|---|
| AWS creates and manages it | You create and control it |
| Cannot view or modify key policy | Full control over key policy |
| Automatic rotation (not configurable) | Rotation on your schedule |
| Cannot disable or delete | Can disable/delete |
| Free | $1/month per key |
| Cannot share cross-account | Can grant cross-account access |

**Why we used a CMK:** In enterprise environments (BMW), you MUST have full control over encryption keys for compliance. You need to know exactly who can encrypt/decrypt, and you need the ability to revoke access instantly.

**Secrets Manager vs Environment Variables:**

| Environment Variables | Secrets Manager |
|---|---|
| Stored in plain text in task definition | Encrypted at rest with KMS |
| Visible to anyone who can view the task | Access controlled by IAM policy |
| No audit trail | Full CloudTrail audit (who accessed what, when) |
| Manual rotation | Automatic rotation with Lambda |
| Checked into code/config sometimes | Never in code |
| Free | $0.40/secret/month |

**BMW Context:** Vehicle data encryption is mandatory. Connected cars send telemetry data (location, speed, diagnostics) that must be encrypted in transit and at rest. KMS is how you manage those encryption keys. Secrets Manager stores the API keys and database credentials that vehicle data processing services need.

### Deployment

```bash
cdk deploy TheReview-Secrets
```

Resources created:
- 1 KMS Key (with alias `alias/thereview-master`)
- 1 KMS Key Policy (defines who can administer and use the key)
- 2 Secrets Manager Secrets (database credentials, JWT secret)

---

## Phase 5: Storage Stack (S3 + CloudFront)

### What We Built

An S3 bucket for the Flutter web frontend (completely private, no public website hosting), a CloudFront distribution that serves the frontend AND proxies API calls to the backend.

### The Code Explained

**S3 Bucket (Private):**
```python
self.website_bucket = s3.Bucket(
    self, "WebsiteBucket",
    bucket_name="thereview-frontend-886452735849",
    block_public_access=s3.BlockPublicAccess.BLOCK_ALL,  # NO public access
    encryption=s3.BucketEncryption.S3_MANAGED,
)
```

**CloudFront Distribution with API Proxy:**
```python
self.distribution = cloudfront.Distribution(
    self, "WebsiteDistribution",
    default_behavior=cloudfront.BehaviorOptions(
        origin=origins.S3BucketOrigin.with_origin_access_identity(
            self.website_bucket,
        ),
        viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
    ),
    additional_behaviors={
        "/api/*": cloudfront.BehaviorOptions(
            origin=alb_origin,                          # Route to ALB
            cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,  # No caching for API
            allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,   # GET, POST, PUT, DELETE
        ),
        "/auth/*": cloudfront.BehaviorOptions(origin=alb_origin, ...),
        "/health*": cloudfront.BehaviorOptions(origin=alb_origin, ...),
    },
    error_responses=[
        # SPA routing: 404 -> index.html (let Flutter handle routes)
        cloudfront.ErrorResponse(http_status=404, response_page_path="/index.html", ...),
        cloudfront.ErrorResponse(http_status=403, response_page_path="/index.html", ...),
    ],
)
```

### Key Concepts Explained

**Why S3 is Private + CloudFront OAI (Origin Access Identity):**
- The old pattern was to enable S3 static website hosting (makes bucket public). This is a security risk -- anyone with the S3 URL can access your files.
- The modern pattern: S3 bucket is COMPLETELY private (`BlockPublicAccess.BLOCK_ALL`). CloudFront uses an Origin Access Identity (OAI) -- a special CloudFront "user" that S3 trusts.
- Only CloudFront can read from the bucket. Users access files through CloudFront, never directly from S3.
- This means ALL traffic goes through CloudFront, which provides HTTPS, caching, DDoS protection, and access logging.

**SPA (Single Page Application) Error Responses:**
```python
cloudfront.ErrorResponse(
    http_status=404,
    response_page_path="/index.html",
    response_http_status=200,
)
```
Flutter web is a Single Page Application. When a user navigates to `/reviews/123`, there is no file at that S3 path -- S3 returns 404. CloudFront intercepts the 404 and returns `index.html` instead, and Flutter's router handles the path client-side.

**HTTPS Redirect:**
```python
viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS
```
If anyone tries HTTP, CloudFront automatically redirects to HTTPS. No unencrypted traffic. This is mandatory for any application handling user data.

### Deployment

```bash
cdk deploy TheReview-Storage
```

Resources created:
- 1 S3 Bucket (private, encrypted)
- 1 CloudFront Origin Access Identity
- 1 S3 Bucket Policy (allows OAI read access)
- 1 CloudFront Distribution (with S3 + ALB origins)

---

## Phase 6: Events Stack (SNS + SQS + Lambda)

### What We Built

A complete event-driven architecture: 3 SNS topics for domain events, 2 SQS queues for processing, 1 Dead Letter Queue for failures, and 2 Lambda functions for consuming events.

### The Code Explained

**SNS Topics (Event Publishers):**
```python
self.review_created_topic = sns.Topic(
    self, "ReviewCreatedTopic",
    topic_name="thereview-review-created",
)
self.review_updated_topic = sns.Topic(
    self, "ReviewUpdatedTopic",
    topic_name="thereview-review-updated",
)
self.user_registered_topic = sns.Topic(
    self, "UserRegisteredTopic",
    topic_name="thereview-user-registered",
)
```

**Dead Letter Queue:**
```python
self.dlq = sqs.Queue(
    self, "DeadLetterQueue",
    queue_name="thereview-dlq",
    retention_period=Duration.days(14),  # Keep failed messages for 14 days
)
```

**SQS Queues with DLQ:**
```python
self.analytics_queue = sqs.Queue(
    self, "AnalyticsQueue",
    queue_name="thereview-analytics",
    visibility_timeout=Duration.seconds(60),
    dead_letter_queue=sqs.DeadLetterQueue(
        max_receive_count=3,    # Try 3 times, then send to DLQ
        queue=self.dlq,
    ),
)
```

**Fan-out Wiring (SNS -> SQS):**
```python
# One SNS topic fans out to MULTIPLE SQS queues
self.review_created_topic.add_subscription(
    sns_subs.SqsSubscription(self.analytics_queue)
)
self.review_created_topic.add_subscription(
    sns_subs.SqsSubscription(self.notification_queue)
)
```

**Lambda Consumers (SQS -> Lambda):**
```python
self.analytics_lambda.add_event_source(
    lambda_events.SqsEventSource(
        self.analytics_queue,
        batch_size=10,                           # Process 10 messages per invocation
        max_batching_window=Duration.seconds(5), # Wait up to 5s to fill batch
    )
)
```

### Key Concepts Explained

**SNS vs SQS vs Kafka -- When to Use Each (BMW Will Ask This):**

| | SNS | SQS | Kafka |
|---|---|---|---|
| **Pattern** | Pub/Sub (fan-out) | Queue (point-to-point) | Streaming (log) |
| **Delivery** | Push to subscribers | Pull by consumers | Pull by consumers |
| **Retention** | No retention | Up to 14 days | Configurable (days to forever) |
| **Ordering** | No (unless FIFO) | No (unless FIFO) | Yes (per partition) |
| **Replay** | No | No | Yes (consumers can re-read) |
| **Throughput** | Millions/sec | Thousands/sec | Millions/sec |
| **Use case** | Notify multiple services | Decouple producer/consumer | High-volume data streaming |
| **Managed** | Fully | Fully | Partially (MSK) |
| **Cost** | $0.50/million | $0.40/million | $0.10/hr per broker |

**When to use what at BMW:**
- **SNS:** "Vehicle received new software update" -> notify dashboard, notify owner app, notify fleet manager
- **SQS:** "Process this vehicle diagnostic report" -> one worker picks it up, processes it, acknowledges it
- **Kafka (MSK):** "Stream of vehicle telemetry data" (100K events/sec) -> multiple consumers read at their own pace, can replay historical data

**The Fan-Out Pattern:**

```
                      +---> SQS (analytics)  ---> Lambda (analytics-processor)
                      |
SNS (review-created) -+
                      |
                      +---> SQS (notifications) ---> Lambda (notification-processor)
```

One event published to SNS gets delivered to ALL subscribed queues simultaneously. Each queue processes the message independently. If analytics processing fails, notification processing is unaffected.

**Dead Letter Queue (DLQ):**

When a message in SQS fails to process, it becomes visible again after the `visibility_timeout`. The consumer picks it up and tries again. After `max_receive_count` failures (we set 3), SQS automatically moves the message to the DLQ.

Why this matters:
- Failed messages do not block the queue (other messages continue processing)
- You can inspect DLQ messages to debug what went wrong
- You can replay DLQ messages after fixing the bug
- CloudWatch alarms on DLQ depth alert you to processing failures

**Visibility Timeout:**

When a consumer reads a message from SQS, the message becomes "invisible" to other consumers for the `visibility_timeout` duration. This prevents two consumers from processing the same message. If the consumer finishes and deletes the message before the timeout, great. If the consumer crashes, the message becomes visible again and another consumer picks it up.

Our settings:
- Analytics queue: 60 seconds (processing might be slow)
- Notification queue: 30 seconds (notifications should be fast)
- Rule of thumb: visibility timeout should be > your Lambda timeout

### Testing the Pipeline

We tested the entire SNS -> SQS -> Lambda pipeline end-to-end:

```bash
# Step 1: Publish a message to SNS
aws sns publish \
  --topic-arn arn:aws:sns:eu-north-1:886452735849:thereview-review-created \
  --message '{"event_type":"review_created","review_id":"test-123","rating":5}' \
  --region eu-north-1

# Step 2: Check SQS (should be empty -- Lambda consumed the messages)
aws sqs get-queue-attributes \
  --queue-url https://sqs.eu-north-1.amazonaws.com/886452735849/thereview-analytics \
  --attribute-names ApproximateNumberOfMessages

# Result: "ApproximateNumberOfMessages": "0"
# This proves Lambda consumed the message!

# Step 3: Check Lambda logs
aws logs describe-log-groups --log-group-name-prefix /aws/lambda/thereview
# Confirmed log groups exist for both Lambda functions
```

**What happened in detail:**
1. `aws sns publish` sent a JSON message to the `review-created` SNS topic
2. SNS immediately delivered copies to BOTH the analytics queue AND the notification queue
3. Lambda's SQS event source mapping detected new messages in both queues
4. Both Lambda functions were invoked (one per queue)
5. Each Lambda processed the message and returned success
6. Lambda automatically deleted the messages from SQS (since processing succeeded)
7. When we checked queue depth, it was 0 -- confirming end-to-end success

### Deployment

```bash
cdk deploy TheReview-Events
```

Resources created:
- 3 SNS Topics
- 3 SQS Queues (analytics, notifications, DLQ)
- 2 SNS Subscriptions (SQS protocol)
- 2 Lambda Functions
- 2 Lambda Event Source Mappings
- IAM Roles and Policies (Lambda execution roles with SQS permissions)
- CloudWatch Log Groups (auto-created by Lambda)

---

## Phase 7: ECS Stack (Fargate + ECR)

### What We Built

A containerized deployment of the FastAPI backend on ECS Fargate, behind an Application Load Balancer, with the Docker image automatically built and pushed to ECR by CDK.

### The Code Explained

**Docker Image from Source:**
```python
image=ecs.ContainerImage.from_asset(
    "../backend",           # Path to Dockerfile directory
    file="Dockerfile",
    build_args={"BUILDKIT_INLINE_CACHE": "1"},
    target="production",    # Multi-stage build target
),
```

CDK does something remarkable here: during `cdk deploy`, it:
1. Builds the Docker image locally from `../backend/Dockerfile` (targeting the `production` stage)
2. Tags it with a content hash
3. Pushes it to the ECR repository created during bootstrap
4. References the ECR image URI in the ECS task definition

You do NOT need to manually build and push Docker images.

**Fargate Service with ALB:**
```python
self.fargate_service = ecs_patterns.ApplicationLoadBalancedFargateService(
    self, "TheReviewApi",
    cluster=self.cluster,
    cpu=512,                    # 0.5 vCPU
    memory_limit_mib=1024,     # 1 GB RAM
    desired_count=1,            # 1 running task
    task_image_options=ecs_patterns.ApplicationLoadBalancedTaskImageOptions(
        container_port=8000,
        environment={
            "ENVIRONMENT": "production",
            "POSTGRES_HOST": db_endpoint,       # RDS endpoint
            "POSTGRES_PORT": db_port,
            "REDIS_HOST": f"redis://{redis_endpoint}:{redis_port}",
        },
    ),
    public_load_balancer=True,
    assign_public_ip=False,     # Tasks in private subnet
)
```

### Key Concepts Explained

**ECS Fargate vs EC2 vs Lambda:**

| | ECS Fargate (What We Used) | ECS on EC2 | Lambda |
|---|---|---|---|
| **You manage** | Nothing (serverless containers) | EC2 instances, OS, patching | Nothing |
| **Runs** | Long-lived containers | Long-lived containers | Short functions (15 min max) |
| **Startup** | 30-60 seconds | Depends on instance | Milliseconds (cold start) |
| **Scaling** | Per task | Per instance + task | Per request |
| **Cost** | Per vCPU-second + GB-second | Per instance hour | Per invocation + duration |
| **Use case** | Web servers, APIs, workers | GPU, custom AMI, spot | Event processing, webhooks |

**Why Fargate for TheReview:** The FastAPI app is a long-running web server that needs persistent connections to PostgreSQL and Redis. Lambda has a 15-minute timeout and connection limits. Fargate runs the existing Dockerfile with zero changes.

**Task Execution Role vs Task Role (Two Different IAM Roles):**

This is a critical distinction that interviewers love to ask about.

```
+-----------------------------------------------------------+
|  ECS Service                                               |
|                                                            |
|  +--- Task Execution Role ---+  +--- Task Role ---+       |
|  | Used by ECS AGENT to:     |  | Used by YOUR CODE to:  |
|  | - Pull image from ECR     |  | - Call S3 APIs         |
|  | - Push logs to CloudWatch |  | - Publish to SNS       |
|  | - Read secrets from SM    |  | - Read from DynamoDB   |
|  +---------------------------+  +------------------------+ |
|                                                            |
|  +--- Container ---+                                       |
|  | FastAPI app      |                                      |
|  | (your code)      |                                      |
|  +------------------+                                      |
+-----------------------------------------------------------+
```

- **Task Execution Role:** Used by the ECS agent (the infrastructure), NOT your code. It needs permissions to pull Docker images from ECR, send logs to CloudWatch, and optionally retrieve secrets from Secrets Manager to inject into the container.
- **Task Role:** Used by the application code running INSIDE the container. If your FastAPI app needs to publish to SNS or read from S3, the Task Role needs those permissions.

CDK's `ApplicationLoadBalancedFargateService` creates the Execution Role automatically. The Task Role needs to be configured if your app calls AWS APIs.

### The Docker Entrypoint Problem

**Problem:** The original `docker-entrypoint.sh` ran `pg_isready` in a loop waiting for PostgreSQL, `curl` waiting for MongoDB, and `curl` waiting for Redis:

```bash
# This looped FOREVER on ECS because services were not at those hostnames
until pg_isready -h "${POSTGRES_HOST:-postgres}" ...; do
    sleep 2
done
```

On ECS Fargate, the container starts immediately. RDS/ElastiCache are managed services at different endpoints. The entrypoint script was waiting for `postgres` (the Docker Compose service name) which does not exist on ECS. The container never got past the health check wait loop, ECS kept restarting it, and the deployment failed.

**Fix:** Made the entrypoint production-aware:

```bash
if [ "${ENVIRONMENT:-development}" = "production" ]; then
  echo "Production mode - skipping service wait checks and migrations"
else
  # Dev-only: wait for local Docker Compose services
  until pg_isready -h "${POSTGRES_HOST:-postgres}" ...; do
    sleep 2
  done
  # ... etc
fi

exec "$@"
```

In production mode, it skips ALL service wait checks and migrations, and immediately runs the application. ECS health checks handle readiness. Database migrations would be run separately (e.g., via a one-off ECS task or CI/CD pipeline).

### Health Check

```python
self.fargate_service.target_group.configure_health_check(
    path="/health",
    healthy_http_codes="200",
    interval=Duration.seconds(30),
    timeout=Duration.seconds(5),
)
```

The ALB pings `/health` every 30 seconds. The FastAPI endpoint is intentionally simple:

```python
@app.get("/health")
async def health_check():
    return {"status": "ok"}
```

No database dependency in the health check. Why? If the database is temporarily unavailable, you do NOT want the ALB to kill your containers. The container itself is healthy -- it just cannot reach the DB. A separate `/health/ready` endpoint checks all dependencies.

### First Proof of Life

After deployment, the ALB DNS name was:
```
TheRev-TheRe-DnnqYrsfGRPC-900995881.eu-north-1.elb.amazonaws.com
```

```bash
curl http://TheRev-TheRe-DnnqYrsfGRPC-900995881.eu-north-1.elb.amazonaws.com/health
# {"status":"ok"}
```

The FastAPI app was running on AWS.

### Deployment

```bash
cdk deploy TheReview-ECS
```

Resources created:
- 1 ECS Cluster (with Container Insights enabled)
- 1 ECR Image (built and pushed by CDK)
- 1 ECS Task Definition (CPU, memory, container config, environment variables)
- 1 ECS Service (desired count, deployment configuration)
- 1 Application Load Balancer (internet-facing, in public subnets)
- 1 ALB Target Group (health check configuration)
- 1 ALB Listener (port 80)
- 2 Security Groups (ALB and ECS tasks)
- 1 CloudWatch Log Group (`/ecs/thereview-api`)
- IAM Roles (Task Execution Role, Task Role)

---

## Phase 8: Step Functions

### What We Built

A state machine that orchestrates a multi-step review processing pipeline: Validate -> Choice (valid?) -> Analyze Sentiment -> Store -> Notify -> Success / Rejected.

### The Code Explained

**Four Lambda Functions (one per step):**
```python
validate_fn = lambda_.Function(
    self, "ValidateReview",
    function_name="thereview-validate-review",
    runtime=lambda_.Runtime.PYTHON_3_13,
    handler="index.handler",
    code=lambda_.Code.from_inline(VALIDATE_CODE),  # Inline Python code
)
# ... analyze_fn, store_fn, notify_fn similarly
```

**State Machine Wiring:**
```python
# Step definitions
validate_step = tasks.LambdaInvoke(self, "ValidateReviewStep",
    lambda_function=validate_fn,
    result_path="$.validation",
    retry_on_service_exceptions=True,
)

# Choice state
is_valid = sfn.Choice(self, "IsReviewValid?")

# Wire the workflow
definition = (
    validate_step
    .next(
        is_valid
        .when(
            sfn.Condition.string_equals(
                "$.validation.Payload.status", "valid"
            ),
            analyze_step.next(store_step).next(notify_step).next(success_state),
        )
        .otherwise(rejected_state)
    )
)
```

### The State Machine Flow

```
  +------------------+
  | Start Execution  |
  +--------+---------+
           |
           v
  +------------------+
  | Validate Review  |  <-- Lambda: checks required fields, banned words
  +--------+---------+
           |
           v
  +------------------+
  | Is Review Valid?  |  <-- Choice: checks $.validation.Payload.status
  +--+------------+---+
     |            |
   "valid"    otherwise
     |            |
     v            v
  +---------+  +-----------+
  | Analyze |  | Rejected  |  <-- Pass state: returns rejection reason
  +---------+  +-----------+
     |
     v
  +---------+
  |  Store  |  <-- Lambda: writes to database (simulated)
  +---------+
     |
     v
  +---------+
  | Notify  |  <-- Lambda: sends notifications (simulated)
  +---------+
     |
     v
  +----------+
  | Success  |
  +----------+
```

### Testing

**Test 1: Valid review (traverses full pipeline)**
```bash
aws stepfunctions start-execution \
  --state-machine-arn arn:aws:states:eu-north-1:886452735849:stateMachine:thereview-review-pipeline \
  --input '{"review_id":"test-1","title":"Amazing Product","rating":5,"content":"Absolutely loved it"}'

# Result: SUCCESS
# Execution went: Validate -> Valid -> Analyze -> Store -> Notify -> Success
# Sentiment: "positive" (detected "amazing" and "loved")
```

**Test 2: Spam review (rejected at validation)**
```bash
aws stepfunctions start-execution \
  --state-machine-arn arn:aws:states:eu-north-1:886452735849:stateMachine:thereview-review-pipeline \
  --input '{"review_id":"test-2","title":"This is spam","rating":1,"content":"Fake review"}'

# Result: Validate -> Invalid -> Rejected
# Reason: "Contains banned word: spam"
```

### Why Step Functions Over Coding Workflow in App

| In-App Workflow | Step Functions |
|---|---|
| Code is coupled -- one module calls the next | Each step is independent (Lambda, ECS, API) |
| Error handling is your responsibility | Built-in retry with exponential backoff |
| No visibility into execution state | Visual execution graph in console |
| Hard to debug (add logging everywhere) | Full execution history with input/output per step |
| No timeout per step | Configurable timeout per step |
| No audit trail | Every execution recorded |
| Changing flow requires code change | Change flow by modifying state machine definition |

**BMW Use Case -- Vehicle Data Processing Pipeline:**
```
1. Receive vehicle telemetry data (Lambda)
2. Validate data format (Lambda)
3. Enrich with master data from DynamoDB (Lambda)
4. Run anomaly detection (SageMaker endpoint)
5. If anomaly detected -> alert fleet manager (SNS)
6. Store in data warehouse (Redshift/S3)
7. Update real-time dashboard (Lambda)

If any step fails -> retry 3 times -> send to error queue
```

This is EXACTLY what Step Functions is built for.

### Deployment

```bash
cdk deploy TheReview-StepFunctions
```

Resources created:
- 4 Lambda Functions (validate, analyze, store, notify)
- 4 IAM Roles (one per Lambda)
- 1 State Machine
- 1 State Machine IAM Role (with permissions to invoke all 4 Lambdas)
- 1 CloudWatch Log Group (`/stepfunctions/thereview-review-pipeline`)

---

## Phase 9: CloudWatch Monitoring

### What We Built

A CloudWatch Dashboard with operational widgets, a metric filter that counts errors in logs, and a CloudWatch Alarm on the Dead Letter Queue.

### The Code Explained

**Metric Filter (turns log entries into metrics):**
```python
error_metric = self.app_log_group.add_metric_filter(
    "ErrorCount",
    filter_pattern=logs.FilterPattern.any_term("ERROR", "error", "Exception"),
    metric_name="ApplicationErrors",
    metric_namespace="TheReview",
    metric_value="1",
)
```

This scans every log entry in the `/thereview/application` log group. If any entry contains "ERROR", "error", or "Exception", it increments the `ApplicationErrors` custom metric by 1. This metric can then be graphed and alarmed on.

**CloudWatch Dashboard:**
```python
dashboard = cloudwatch.Dashboard(
    self, "TheReviewDashboard",
    dashboard_name="TheReview-Overview",
)

# Widgets added:
# 1. Application Errors graph (from metric filter)
# 2. Lambda Invocations graph (analytics + notification processors)
# 3. Lambda Errors graph
# 4. SQS Queue Depth graph (analytics queue + DLQ)
```

**CloudWatch Alarm on DLQ:**
```python
cloudwatch.Alarm(
    self, "DlqAlarm",
    alarm_name="TheReview-DLQ-Messages",
    metric=cloudwatch.Metric(
        namespace="AWS/SQS",
        metric_name="ApproximateNumberOfMessagesVisible",
        dimensions_map={"QueueName": "thereview-dlq"},
    ),
    threshold=1,
    evaluation_periods=1,
    comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
)
```

If even 1 message appears in the DLQ, this alarm fires. In production, you would connect this alarm to an SNS topic that sends email/Slack/PagerDuty notifications.

### Key Concepts Explained

**CloudWatch Logs vs Metrics vs Alarms vs Dashboards:**

| Component | What It Does | Example |
|---|---|---|
| **Logs** | Stores text log entries from services | "ERROR: Database connection failed" |
| **Metrics** | Numeric time-series data points | CPU usage: 45% at 14:30 |
| **Metric Filters** | Converts log patterns into metrics | Count of "ERROR" in logs -> metric |
| **Alarms** | Triggers action when metric crosses threshold | CPU > 80% for 5 minutes -> alert |
| **Dashboards** | Visual display of metrics and logs | Single pane of glass for ops team |

**How they work together:**
1. Your ECS container writes logs to CloudWatch Logs (via the `awslogs` log driver)
2. A Metric Filter scans those logs and creates a metric when it sees "ERROR"
3. A CloudWatch Alarm watches that metric -- if errors spike, it triggers
4. The alarm could notify an SNS topic, which sends to Slack/PagerDuty/email
5. The Dashboard shows all of this in real-time graphs

### Deployment

```bash
cdk deploy TheReview-Monitoring
```

Resources created:
- 1 CloudWatch Log Group (`/thereview/application`)
- 1 Metric Filter (ERROR/Exception pattern)
- 1 CloudWatch Dashboard (4 widgets)
- 1 CloudWatch Alarm (DLQ depth)
- Dashboard URL: `https://eu-north-1.console.aws.amazon.com/cloudwatch/home?region=eu-north-1#dashboards:name=TheReview-Overview`

---

## Phase 10: Frontend Deployment

### Step 10.1: Built Flutter Web

```bash
cd frontend/
flutter build web
```

This produces a `build/web/` directory containing:
- `index.html` -- entry point
- `main.dart.js` -- compiled Dart application
- `flutter.js` -- Flutter web engine
- `assets/` -- fonts, images, icons
- `canvaskit/` -- WebAssembly rendering engine

### Step 10.2: Uploaded to S3

```bash
aws s3 sync build/web/ s3://thereview-frontend-886452735849 --region eu-north-1
```

`s3 sync` uploads only changed files (by comparing checksums), making subsequent deployments fast.

### Step 10.3: CloudFront Cache Invalidation

```bash
aws cloudfront create-invalidation \
  --distribution-id E1234567890 \
  --paths "/*"
```

CloudFront caches files at edge locations worldwide. After uploading new files to S3, you MUST invalidate the cache; otherwise, users will see the old version until the TTL expires. `/*` invalidates everything. In production, you would invalidate specific paths.

### Step 10.4: Frontend Was Live

```
https://dgqbhfkog47r7.cloudfront.net
```

The Flutter web app loaded in the browser.

### Problem 1: Frontend Called localhost:8000

The Flutter app's API service was configured to call `http://localhost:8000` for all API requests. This was the local development URL baked into the Dart code.

**Fix:** Updated `constants.dart` and `api_service.dart` in the Flutter project to point to the ALB URL:

```dart
// Before
static const String baseUrl = 'http://localhost:8000';

// After
static const String baseUrl = 'http://TheRev-TheRe-DnnqYrsfGRPC-900995881.eu-north-1.elb.amazonaws.com';
```

Rebuilt and re-uploaded:
```bash
flutter build web
aws s3 sync build/web/ s3://thereview-frontend-886452735849
aws cloudfront create-invalidation --distribution-id E1234567890 --paths "/*"
```

### Problem 2: Mixed Content Error (HTTPS -> HTTP)

**The Error:**
```
Mixed Content: The page at 'https://dgqbhfkog47r7.cloudfront.net' was loaded
over HTTPS, but then requested 'http://TheRev-TheRe-...elb.amazonaws.com/auth/register'
over HTTP. This request has been blocked; the content must be served over HTTPS.
```

**Why this happens:** The frontend is served over HTTPS (CloudFront). The backend ALB only listens on HTTP (port 80). Browsers block HTTPS pages from making HTTP requests because it is a downgrade in security -- an attacker could intercept the unencrypted API call.

**The Fix -- Route API Through CloudFront:**

Instead of calling the ALB directly, we configured CloudFront with additional behaviors that proxy API calls:

```python
# CloudFront Distribution configuration
additional_behaviors={
    "/api/*": cloudfront.BehaviorOptions(
        origin=origins.HttpOrigin(
            "TheRev-TheRe-DnnqYrsfGRPC-900995881.eu-north-1.elb.amazonaws.com",
            protocol_policy=cloudfront.OriginProtocolPolicy.HTTP_ONLY,
        ),
        viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
        origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER,
        allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
    ),
    "/auth/*": cloudfront.BehaviorOptions(...),
    "/health*": cloudfront.BehaviorOptions(...),
}
```

Then updated Flutter to call the SAME domain (relative paths):

```dart
// After CloudFront proxy
static const String baseUrl = 'https://dgqbhfkog47r7.cloudfront.net';
// /api/* and /auth/* route to ALB through CloudFront
```

**How the fix works:**

```
Browser (HTTPS)
    |
    v
CloudFront (dgqbhfkog47r7.cloudfront.net)
    |
    +-- /index.html, /main.dart.js  -->  S3 Bucket (private)
    |
    +-- /api/*, /auth/*, /health*   -->  ALB (HTTP) --> ECS Fargate
```

- Browser talks to CloudFront over HTTPS (secure)
- CloudFront talks to ALB over HTTP within AWS network (acceptable -- internal traffic)
- Single domain = no CORS issues, no mixed content
- This is the standard production pattern

### After the Fix

After redeploying, the registration error changed from:
```
"Load failed" (mixed content block)
```
to:
```
"Server error: 500" (Internal Server Error)
```

This was PROGRESS. The 500 error proves the full chain works:
```
Browser -> CloudFront -> ALB -> ECS Fargate -> FastAPI -> tried to access DB -> crash (no DB yet)
```

The request made it all the way to the FastAPI application. It returned 500 because the database was not yet configured. This was the signal to add RDS.

---

## Phase 11: Adding RDS + ElastiCache

### What We Built

An RDS PostgreSQL database (db.t3.micro, free tier) and an ElastiCache Redis cluster (cache.t3.micro, free tier), both in private subnets with strict security groups.

### The Code Explained

**RDS PostgreSQL:**
```python
self.database = rds.DatabaseInstance(
    self, "TheReviewDb",
    instance_identifier="thereview-db",
    engine=rds.DatabaseInstanceEngine.postgres(
        version=rds.PostgresEngineVersion.VER_15,
    ),
    instance_type=ec2.InstanceType.of(
        ec2.InstanceClass.T3, ec2.InstanceSize.MICRO,
    ),
    vpc=vpc,
    vpc_subnets=ec2.SubnetSelection(
        subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
    ),
    security_groups=[self.rds_sg],
    database_name="thereview_reviews",
    allocated_storage=20,       # 20 GB (free tier)
    multi_az=False,             # Single AZ (free tier)
    publicly_accessible=False,  # NEVER public
    backup_retention=Duration.days(1),
)
```

**Security Groups:**
```python
# RDS security group - only allow PostgreSQL from within VPC
self.rds_sg = ec2.SecurityGroup(self, "RdsSecurityGroup", vpc=vpc)
self.rds_sg.add_ingress_rule(
    peer=ec2.Peer.ipv4(vpc.vpc_cidr_block),
    connection=ec2.Port.tcp(5432),
    description="PostgreSQL from VPC",
)

# Redis security group - only allow Redis from within VPC
self.redis_sg = ec2.SecurityGroup(self, "RedisSecurityGroup", vpc=vpc)
self.redis_sg.add_ingress_rule(
    peer=ec2.Peer.ipv4(vpc.vpc_cidr_block),
    connection=ec2.Port.tcp(6379),
    description="Redis from VPC",
)
```

**ElastiCache Redis:**
```python
redis_subnet_group = elasticache.CfnSubnetGroup(
    self, "RedisSubnetGroup",
    cache_subnet_group_name="thereview-redis-subnets",
    subnet_ids=[s.subnet_id for s in vpc.private_subnets],
)

self.redis_cluster = elasticache.CfnCacheCluster(
    self, "TheReviewRedis",
    cluster_name="thereview-redis",
    engine="redis",
    cache_node_type="cache.t3.micro",
    num_cache_nodes=1,
    cache_subnet_group_name=redis_subnet_group.cache_subnet_group_name,
    vpc_security_group_ids=[self.redis_sg.security_group_id],
)
```

**Updated ECS to use database endpoints:**
```python
ecs = EcsStack(
    app, "TheReview-ECS",
    vpc=network.vpc,
    db_endpoint=data.db_endpoint,    # RDS endpoint injected
    db_port=data.db_port,
    redis_endpoint=data.redis_cluster.attr_redis_endpoint_address,
    redis_port=data.redis_cluster.attr_redis_endpoint_port,
    env=env,
)
```

### Problem 1: CDK API Naming Issues with ElastiCache

ElastiCache in CDK uses L1 constructs (CfnCacheCluster, CfnSubnetGroup) which are direct CloudFormation mappings. The property names differ from what you might expect:
- It is `cache_subnet_group_name`, not `subnet_group_name`
- It is `attr_redis_endpoint_address`, not `endpoint_address`
- You must use `add_dependency()` to ensure the subnet group is created before the cluster

**Lesson:** Always check the CDK API docs. L1 constructs (Cfn*) have different naming conventions than L2 constructs. ElastiCache does not have L2 constructs in CDK yet.

### Problem 2: ECS Deployment Stuck -- OOM Kills

**What happened:** After updating ECS with database endpoints, the deployment got stuck. The ECS service kept failing to stabilize. Looking at CloudWatch logs:

```
WARNING: 4 Uvicorn workers started
[Worker 1] Started
[Worker 2] Started
[Worker 3] Started
[Worker 4] Started
[Worker 2] Process terminated (OOM)
[Worker 4] Process terminated (OOM)
```

The Dockerfile CMD specified `--workers 4`:
```dockerfile
CMD ["uv", "run", "uvicorn", "app.main:app", "--workers", "4"]
```

The Fargate task was initially configured with 256 CPU / 512 MB RAM. Each Uvicorn worker is a separate Python process. 4 workers x ~150 MB each = 600 MB, exceeding the 512 MB limit. When a process exceeds memory, Linux OOM killer terminates it. Uvicorn restarts the worker, it gets killed again -- infinite loop.

**Fix:** Two changes:
1. Increased Fargate task resources: 512 CPU / 1024 MB RAM
2. Reduced to 1 worker in the ECS task command:

```python
command=["uv", "run", "uvicorn", "app.main:app",
         "--host", "0.0.0.0", "--port", "8000",
         "--workers", "1", "--log-level", "info"],
```

**Why 1 worker is fine for this deployment:** We have `desired_count=1` (single task). For a learning/demo environment, 1 worker handles the load. In production, you would scale horizontally by increasing `desired_count` (more tasks) rather than vertically (more workers per task).

### Problem 3: CloudFormation Rollback Got Stuck

**What happened:** When the ECS deployment failed (OOM), CloudFormation tried to roll back. But the rollback also failed because the ECS service was in an unstable state (containers kept crashing during rollback too). The stack entered `UPDATE_ROLLBACK_FAILED` state -- stuck.

**Fix:**
```bash
aws cloudformation continue-update-rollback \
  --stack-name TheReview-ECS \
  --region eu-north-1
```

This tells CloudFormation: "I know the rollback failed. Skip the resources that are stuck and continue rolling back everything else." After this, the stack returned to `UPDATE_ROLLBACK_COMPLETE`, and we could deploy again.

### Why Ctrl+C on CDK Does Not Stop CloudFormation

When you run `cdk deploy` and press Ctrl+C, it kills the CDK CLI process on your machine. But CloudFormation is an AWS-side service that is ALREADY executing your deployment. It does not know or care that you killed the CLI. The deployment continues in AWS until it succeeds, fails, or times out.

Think of it like ordering food at a restaurant: sending the order to the kitchen (CloudFormation) and then leaving (Ctrl+C) does not stop the kitchen from cooking. You need to go to the CloudFormation console and cancel the stack operation, or use the AWS CLI:

```bash
aws cloudformation cancel-update-stack --stack-name TheReview-ECS
```

### Deployment

```bash
cdk deploy TheReview-Data TheReview-ECS
```

Resources created:
- 1 RDS PostgreSQL Instance (db.t3.micro, private subnet)
- 1 DB Subnet Group
- 1 ElastiCache Redis Cluster (cache.t3.micro, private subnet)
- 1 Cache Subnet Group
- 2 Security Groups (RDS + Redis)
- Updated ECS Task Definition (new environment variables)

---

## Phase 12: Fixing the ECS Deployment (Bypassing CloudFormation)

### The Problem

After Phase 11, we were stuck in a loop:
1. CloudFormation tried to deploy the updated ECS service (with RDS/Redis endpoints)
2. The Fargate task started with **4 Uvicorn workers** in **512 MB RAM**
3. Workers crashed on startup (OOM -- each worker is ~150 MB, 4 x 150 = 600 MB > 512 MB limit)
4. ALB health checks failed during the brief window when all workers were dead
5. ECS killed the task, started a new one -- same crash, infinite loop
6. CloudFormation started rolling back, but the rollback also got stuck
7. We Ctrl+C'd CDK, but CloudFormation kept going server-side
8. Tried to deploy CDK fix (more CPU/memory, 1 worker) but CloudFormation rejected it: `Stack is in UPDATE_IN_PROGRESS state and can not be updated`
9. CloudFormation eventually reached `UPDATE_ROLLBACK_FAILED` -- completely stuck

**Total time stuck: ~45 minutes of ECS crash loops and failed rollbacks.**

### The Fix: Bypass CloudFormation, Update ECS Directly

Instead of waiting for CloudFormation, we operated directly on ECS via CLI. This is a critical operational skill -- when your IaC tool is stuck, you fix the running infrastructure first, then reconcile IaC later.

**Step 1: Stop the crash loop**
```bash
aws ecs update-service \
  --cluster thereview-cluster \
  --service thereview-api \
  --desired-count 0 \
  --region eu-north-1
```

**Step 2: Register a new task definition (revision 3) with the fix**
```bash
aws ecs register-task-definition \
  --family TheReviewECSTheReviewApiTaskDef43D89D1E \
  --task-role-arn "arn:aws:iam::886452735849:role/..." \
  --execution-role-arn "arn:aws:iam::886452735849:role/..." \
  --network-mode awsvpc \
  --requires-compatibilities FARGATE \
  --cpu 512 \        # Doubled from 256
  --memory 1024 \    # Doubled from 512
  --container-definitions '[{
    "name": "thereview-api",
    "image": "886452735849.dkr.ecr.eu-north-1.amazonaws.com/...",
    "command": ["uv", "run", "uvicorn", "app.main:app",
                "--host", "0.0.0.0", "--port", "8000",
                "--workers", "1",      # Reduced from 4 to 1
                "--log-level", "info"],
    "portMappings": [{"containerPort": 8000}],
    "environment": [
      {"name": "POSTGRES_HOST", "value": "thereview-db.ct6k42sok6dm.eu-north-1.rds.amazonaws.com"},
      {"name": "REDIS_HOST", "value": "redis://thereview-redis.vidyo9.0001.eun1.cache.amazonaws.com:6379"},
      ...
    ],
    "logConfiguration": {"logDriver": "awslogs", ...}
  }]'
```

**Step 3: Update the service to use the new task definition**
```bash
aws ecs update-service \
  --cluster thereview-cluster \
  --service thereview-api \
  --task-definition TheReviewECSTheReviewApiTaskDef43D89D1E:3 \
  --desired-count 1 \
  --force-new-deployment \
  --region eu-north-1
```

### Result

Within 2 minutes:
```
service thereview-api deployment completed.
service thereview-api has reached a steady state.
service thereview-api has started 1 tasks.
```

Health check passed:
```bash
$ curl http://TheRev-TheRe-DnnqYrsfGRPC-900995881.eu-north-1.elb.amazonaws.com/health
{"status":"ok"}
```

### What We Changed (Summary)

| Setting | Before (Broken) | After (Fixed) |
|---------|-----------------|---------------|
| CPU | 256 (0.25 vCPU) | 512 (0.5 vCPU) |
| Memory | 512 MB | 1024 MB |
| Workers | 4 (Dockerfile default) | 1 (ECS command override) |
| Task Def Revision | 2 | 3 |

### Key Lessons from This Phase

1. **Right-size your containers:** Each Uvicorn worker is a full Python process. `workers x memory_per_worker` must be less than the Fargate memory limit with headroom.

2. **Override CMD in the task definition:** You don't need to change the Dockerfile. ECS `command` overrides the Docker CMD. Different environments can use different worker counts.

3. **Bypass CloudFormation when needed:** When IaC is stuck, fix the infrastructure directly. Then update the CDK code to match and redeploy later to reconcile.

4. **ECS deployment circuit breakers:** We should have enabled these from the start. They automatically roll back failed deployments without getting stuck:
```python
self.fargate_service = ecs_patterns.ApplicationLoadBalancedFargateService(
    ...,
    circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
)
```

### BMW Interview Talking Point

> "During deployment, I encountered an OOM issue -- 4 Uvicorn workers exceeded the Fargate task's 512 MB limit. CloudFormation got stuck in a rollback loop. Rather than waiting, I bypassed CloudFormation and directly registered a new ECS task definition via CLI with corrected memory (1024 MB) and reduced workers (1). The service stabilized within 2 minutes. This taught me the importance of right-sizing containers, enabling deployment circuit breakers, and knowing when to operate directly on infrastructure when IaC tools are stuck."

---

## Errors and Lessons Learned

Every error we hit, what caused it, and the lesson learned.

### Error 1: No IAM Permissions
```
AccessDeniedException: User is not authorized to perform: cloudformation:CreateStack
```
**Cause:** IAM user had no policies attached.
**Lesson:** IAM is the foundation. Without permissions, nothing works. Always start by understanding what permissions your user/role needs.
**BMW Talking Point:** Principle of least privilege -- start with zero permissions and add only what is needed.

### Error 2: Shared Access Keys in Chat
**Cause:** Human error during setup.
**Lesson:** Rotate keys IMMEDIATELY. Use temporary credentials (IAM Identity Center, STS AssumeRole) in production. Never put credentials in chat, code, or version control.
**BMW Talking Point:** Secrets management is not optional. Use IAM Identity Center for humans, IAM Roles for services, and AWS Secrets Manager for application secrets.

### Error 3: Virtual Environment Not Created Properly
```
bash: .venv/bin/activate: No such file or directory
```
**Cause:** CDK init sometimes creates a broken venv.
**Lesson:** Verify your dev environment before coding. `python3 -m venv .venv` is the reliable way.

### Error 4: Bootstrap Failed Without Permissions
**Cause:** Tried to bootstrap before attaching IAM policy.
**Lesson:** CDK bootstrap creates CloudFormation stacks, S3 buckets, ECR repos, and IAM roles. It needs broad permissions. This is why AdministratorAccess was necessary for the learning exercise.

### Error 5: Docker Entrypoint Infinite Loop
```
PostgreSQL is unavailable - sleeping
PostgreSQL is unavailable - sleeping
(forever)
```
**Cause:** The entrypoint script waited for Docker Compose service names (`postgres`, `mongodb`, `redis`) that do not exist on ECS.
**Lesson:** Write environment-aware startup scripts. Check `ENVIRONMENT` variable and skip local-only checks in production. Better yet, use separate entrypoint scripts or make health checks handle readiness.

### Error 6: Mixed Content (HTTPS -> HTTP)
```
Mixed Content: The page was loaded over HTTPS, but requested HTTP
```
**Cause:** Frontend on CloudFront (HTTPS) calling ALB directly (HTTP).
**Lesson:** Route ALL traffic through CloudFront. Use additional behaviors for API paths. Single domain eliminates CORS and mixed content issues. This is the standard production pattern.

### Error 7: CDK API Naming Inconsistencies
```
TypeError: unexpected keyword argument 'subnet_group_name'
```
**Cause:** ElastiCache uses L1 constructs (Cfn*) with CloudFormation property names, not intuitive Python names.
**Lesson:** Always check CDK API documentation. L1 constructs follow CloudFormation naming. L2 constructs have friendlier APIs but not all services have L2 constructs yet.

### Error 8: ECS Workers Crashing (OOM)
```
[Worker] Process terminated (signal: 9 / OOM)
```
**Cause:** 4 Uvicorn workers in 512 MB. Each worker is a full Python process (~150 MB).
**Lesson:** Right-size Fargate tasks. Monitor memory usage. Scale horizontally (more tasks) rather than vertically (more workers per task). Set memory limits with headroom.

### Error 9: CloudFormation Stuck Rollback
```
Stack status: UPDATE_ROLLBACK_FAILED
```
**Cause:** ECS service failed during deployment AND during rollback.
**Lesson:** Use `aws cloudformation continue-update-rollback` to unstick. Consider `--resources-to-skip` if specific resources are blocking the rollback. Always monitor deployments -- do not walk away.

### Error 10: Ctrl+C on CDK Does Not Stop CloudFormation
**Cause:** CDK CLI is a local process. CloudFormation runs server-side in AWS.
**Lesson:** To cancel a deployment, use `aws cloudformation cancel-update-stack` or the CloudFormation console. Ctrl+C only kills the local watcher. The deployment continues regardless.

### Error 11: ECS Service Stuck After Bypassing CloudFormation
```
RESOURCE_ROLLBACK_FAILED
```
**Cause:** CloudFormation tried to roll back the ECS service update, but the service was in an unstable state (containers kept crashing). The rollback itself failed, putting the stack in `UPDATE_ROLLBACK_FAILED`.
**Fix:** Used `aws cloudformation continue-update-rollback --resources-to-skip TheReviewApiService5715565B` to skip the stuck resource. Then fixed the ECS service directly via CLI with a new task definition.
**Lesson:** When CloudFormation is stuck, you have two tools: `cancel-update-stack` (stop an in-progress update) and `continue-update-rollback` (unstick a failed rollback). Sometimes you need to fix resources outside of CloudFormation first, then reconcile later.

---

## What to Avoid Next Time (Mistakes Made and Prevention)

These are concrete actions to take BEFORE deploying next time to avoid every issue we hit.

### 1. NEVER share credentials in any communication channel
**What happened:** Pasted AWS access key + secret key in chat.
**Avoid next time:** Download the `.csv` file when creating the key. Store it locally. Never screenshot, paste, or share credentials anywhere. Use `aws configure` which stores them in `~/.aws/credentials` (local, encrypted by OS).

### 2. Set up IAM permissions BEFORE trying to deploy
**What happened:** Created IAM user, then spent time debugging why bootstrap failed -- it was just missing permissions.
**Avoid next time:** Immediately after creating an IAM user, attach the required policy. For learning: `AdministratorAccess`. For production: a scoped custom policy. Verify with `aws sts get-caller-identity` before doing anything else.

### 3. Verify your local dev environment works before writing infrastructure
**What happened:** CDK init created a broken venv. Wasted time debugging Python environment issues.
**Avoid next time:** After `cdk init`, immediately run:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cdk synth  # Verify it works
```

### 4. Right-size Fargate tasks from the start
**What happened:** Used 256 CPU / 512 MB with 4 Uvicorn workers. Workers OOM'd immediately.
**Avoid next time:** Calculate memory requirements before deploying:
- Base Python process: ~50-80 MB
- Each Uvicorn worker with your dependencies (SQLAlchemy, boto3, kafka, etc.): ~100-150 MB
- Rule: `(workers x 150 MB) + 200 MB headroom = minimum Fargate memory`
- For 1 worker: 512 MB is fine. For 4 workers: need at least 1024 MB.
- **Better yet:** Start with 1 worker and scale horizontally (more tasks) instead of vertically (more workers).

### 5. Override Docker CMD in the task definition, not the Dockerfile
**What happened:** The Dockerfile had `--workers 4` hardcoded for production. This was fine for a beefy server but too much for Fargate.
**Avoid next time:** Keep the Dockerfile generic. Override the command per environment in the ECS task definition:
```python
# ECS stack
command=["uvicorn", "app.main:app", "--workers", "1"]  # Override for Fargate
```
This way the same Docker image works locally (4 workers, lots of RAM) and on Fargate (1 worker, constrained RAM).

### 6. Make startup scripts environment-aware from the beginning
**What happened:** `docker-entrypoint.sh` waited for PostgreSQL, MongoDB, and Redis using Docker Compose service names. On ECS, these don't exist -- the script looped forever.
**Avoid next time:** Write the entrypoint with environments in mind from day one:
```bash
if [ "$ENVIRONMENT" = "production" ]; then
  echo "Production mode - skipping local service checks"
else
  # Wait for local Docker Compose services...
fi
```

### 7. Route API through CloudFront from the start
**What happened:** Frontend on HTTPS (CloudFront) called backend on HTTP (ALB directly). Browser blocked it as mixed content. Had to redesign CloudFront to proxy API calls.
**Avoid next time:** Plan the CloudFront distribution with multiple origins from the beginning:
- Default behavior: S3 (frontend)
- `/api/*`, `/auth/*`: ALB (backend)
This eliminates CORS, mixed content, and gives you HTTPS everywhere with zero extra effort.

### 8. Never Ctrl+C a CDK deploy
**What happened:** Cancelled CDK with Ctrl+C thinking it would stop the deployment. CloudFormation kept going, got stuck, and we couldn't deploy again for 45+ minutes.
**Avoid next time:** Let `cdk deploy` finish, even if it's slow. If you truly need to cancel:
```bash
aws cloudformation cancel-update-stack --stack-name <stack-name>
```
Then wait for `UPDATE_ROLLBACK_COMPLETE` before trying again.

### 9. Enable ECS deployment circuit breakers
**What happened:** ECS kept restarting failing tasks in an infinite loop. No automatic rollback.
**Avoid next time:** Always enable circuit breakers when creating ECS services:
```python
circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True)
```
This tells ECS: "If the new deployment fails health checks X times, automatically roll back to the last working version." No more crash loops.

### 10. Check CDK API docs for L1 construct naming
**What happened:** Used `subnet_group_name` instead of `cache_subnet_group_name` for ElastiCache. Wasted time on trial-and-error.
**Avoid next time:** For L1 constructs (`Cfn*` classes), the property names match CloudFormation, not intuitive Python. Always check:
- CDK Python API reference
- CloudFormation resource documentation
- Use IDE autocomplete (CDK has full type hints)

### 11. Test the Docker image locally before deploying to ECS
**What happened:** Deployed to ECS without testing the production image locally. Discovered the OOM issue only after a 10-minute deployment cycle.
**Avoid next time:**
```bash
docker build --target production -t thereview-api:test .
docker run -p 8000:8000 \
  -e ENVIRONMENT=production \
  -e POSTGRES_HOST=localhost \
  --memory=512m \
  thereview-api:test
```
If it crashes locally with `--memory=512m`, it will crash on Fargate with 512 MB. Test locally first.

### 12. Use `--no-cli-pager` or set AWS_PAGER="" to avoid CLI output getting stuck
**What happened:** Several AWS CLI commands opened a pager (`(END)`) that required pressing `q` to exit, breaking the flow.
**Avoid next time:** Set this globally:
```bash
export AWS_PAGER=""
# Or add to ~/.zshrc:
echo 'export AWS_PAGER=""' >> ~/.zshrc
```

### 13. Don't put passwords in environment variables as plain text
**What happened:** Used `POSTGRES_PASSWORD=TheReview2026!` in the ECS task definition environment. This is visible in the AWS Console and API.
**Avoid next time:** Use ECS secrets integration with Secrets Manager:
```python
secrets={
    "POSTGRES_PASSWORD": ecs.Secret.from_secrets_manager(
        db_secret, "password"
    ),
}
```
ECS pulls the secret at task launch and injects it as an environment variable. The secret never appears in the task definition.

### Summary: Pre-Deployment Checklist

```
Before ANY AWS deployment:
[ ] IAM user/role has correct permissions
[ ] AWS CLI configured and verified (aws sts get-caller-identity)
[ ] CDK bootstrapped (cdk bootstrap)
[ ] CDK synth works (cdk synth --quiet)
[ ] Docker image tested locally with production target and memory constraints
[ ] Entrypoint script is environment-aware
[ ] No hardcoded credentials anywhere
[ ] Fargate CPU/memory calculated based on actual application needs
[ ] CloudFront planned with all origins (frontend + API) from the start
[ ] Deployment circuit breakers enabled on ECS services
[ ] AWS_PAGER="" set to avoid CLI pager issues
```

---

## Complete Architecture Diagram

```
                                 INTERNET
                                    |
                                    v
                         +--------------------+
                         |    CloudFront CDN   |
                         | dgqbhfkog47r7.cf.net|
                         +----+------+----+----+
                              |      |    |
               /index.html   |  /api/*  /auth/*   /health*
               /assets/*     |      |    |
                    |         |      +----+
                    v         |           |
              +----------+    |    +------v--------+
              | S3 Bucket|    |    | ALB (public)  |
              | (private)|    |    | port 80       |
              +----------+    |    +------+--------+
                              |           |
                              |           v
           +==================+===========================+
           |                  VPC: 10.0.0.0/16            |
           |                                               |
           |  +-- Public Subnets --+                      |
           |  | Internet Gateway   |                      |
           |  | NAT Gateway        |                      |
           |  | ALB nodes          |                      |
           |  +--------------------+                      |
           |                                               |
           |  +-- Private Subnets --+                     |
           |  |                     |                     |
           |  |  +--------------+   |                     |
           |  |  | ECS Fargate  |   |                     |
           |  |  | FastAPI      |   |                     |
           |  |  | (1 task)     |   |                     |
           |  |  +------+-------+   |                     |
           |  |         |           |                     |
           |  |    +----+----+      |                     |
           |  |    |         |      |                     |
           |  |    v         v      |                     |
           |  | +------+ +-------+  |                     |
           |  | | RDS  | | Redis |  |                     |
           |  | | PG15 | | Cache |  |                     |
           |  | +------+ +-------+  |                     |
           |  +---------------------+                     |
           +===============================================+

    +-- Serverless (No VPC) ---------------------------------+
    |                                                        |
    |  +-- Events Pipeline --+   +-- Step Functions -------+ |
    |  |                     |   |                         | |
    |  | SNS Topics:         |   |  Validate               | |
    |  |  review-created ----+---+---> Choice (valid?)     | |
    |  |  review-updated     |   |       |          |      | |
    |  |  user-registered    |   |     Analyze    Reject   | |
    |  |        |            |   |       |                 | |
    |  |        v            |   |     Store               | |
    |  | SQS Queues:         |   |       |                 | |
    |  |  analytics ---------+-> |     Notify              | |
    |  |  notifications      |   |       |                 | |
    |  |  dlq (dead letter)  |   |     Success             | |
    |  |        |            |   +-------------------------+ |
    |  |        v            |                               |
    |  | Lambda Functions:   |   +-- Monitoring -----------+ |
    |  |  analytics-proc     |   | CloudWatch Dashboard    | |
    |  |  notification-proc  |   | Metric Filters          | |
    |  +---------------------+   | DLQ Alarm               | |
    |                            +-------------------------+ |
    +--------------------------------------------------------+

    +-- Security --+
    | KMS Key      |
    | (encryption) |
    |              |
    | Secrets Mgr  |
    | (DB creds)   |
    | (JWT secret) |
    +--------------+

    +-- Container Registry --+
    | ECR Repository         |
    | (Docker images)        |
    +------------------------+
```

---

## BMW Interview Talking Points

For each AWS service, here are 2-3 sentences you can say in the interview. Practice saying these out loud.

### IAM (Identity and Access Management)

"I used IAM to create a programmatic user for CLI access and attached scoped policies for deploying infrastructure. In my deployment, I experienced firsthand why principle of least privilege matters -- my user initially had zero permissions, and I had to deliberately add what was needed. For production environments like BMW, I would use IAM Identity Center with federated identities from corporate Active Directory, temporary credentials via STS AssumeRole, and Service Control Policies at the organization level for guardrails."

### ECS (Elastic Container Service)

"I deployed the FastAPI backend on ECS Fargate, which is serverless container orchestration -- no EC2 instances to manage. CDK automatically built the Docker image, pushed it to ECR, and created the task definition with CPU/memory limits, environment variables, and health checks. I learned about the critical distinction between the Task Execution Role (used by the ECS agent for pulling images and pushing logs) and the Task Role (used by the application code for calling AWS APIs like SNS or S3)."

### ECR (Elastic Container Registry)

"ECR is the Docker image registry within AWS. During `cdk deploy`, CDK built my multi-stage Dockerfile targeting the production stage, tagged the image with a content hash, and pushed it to the ECR repository created during bootstrap. The advantage over Docker Hub is IAM-based access control -- only my ECS tasks (via their execution role) can pull images, and I get vulnerability scanning built in."

### S3 (Simple Storage Service)

"I used S3 to host the Flutter web frontend as a static site. Critically, the bucket has BlockPublicAccess enabled -- it is completely private. CloudFront accesses it via an Origin Access Identity, so users never touch S3 directly. This pattern ensures all traffic goes through CloudFront for HTTPS, caching, and DDoS protection. S3 also serves as the asset store during CDK deployments for CloudFormation templates and Lambda code packages."

### CloudFront

"I configured CloudFront as the single entry point for the entire application. The default behavior serves the Flutter SPA from S3, while additional behaviors route /api/*, /auth/*, and /health* to the ALB backend. This solved a mixed-content problem where HTTPS frontend was calling HTTP backend -- CloudFront handles TLS termination and communicates with the ALB over HTTP internally. Error responses are configured to return index.html for 404s, enabling client-side routing in the SPA."

### SNS (Simple Notification Service)

"I created SNS topics for domain events like review-created and user-registered. SNS provides the fan-out pattern -- one published event gets delivered to multiple SQS queues simultaneously. In our architecture, a single review-created event fans out to both the analytics queue and the notification queue. This decouples the publisher from consumers -- the FastAPI app publishes once and does not need to know how many systems are interested."

### SQS (Simple Queue Service)

"I used SQS as a durable buffer between SNS topics and Lambda consumers. Each queue has a visibility timeout (preventing duplicate processing), a dead letter queue (messages that fail 3 times get moved there instead of blocking the queue), and configurable retention. The key advantage over direct SNS-to-Lambda is durability -- if the Lambda function is throttled or erroring, messages wait in the queue instead of being lost. I tested the full pipeline by publishing to SNS and verifying the queue was empty after Lambda consumed the messages."

### Lambda

"I deployed Lambda functions for two patterns: event processing (SQS consumers for analytics and notifications) and Step Functions steps (validate, analyze, store, notify). Lambda's event source mapping with SQS automatically polls the queue, invokes the function with batches of messages, and deletes successfully processed messages. For the analytics processor, I configured batch_size=10 with a 5-second batching window to optimize throughput. The key Lambda consideration is the 15-minute timeout -- for long-running work, I would use ECS Fargate instead."

### Step Functions

"I built a review processing pipeline using Step Functions: Validate, then a Choice state that checks if the review is valid, then Analyze Sentiment, Store, and Notify. I tested it with both valid reviews (which traversed the full pipeline) and spam reviews (which were rejected at validation). The key advantage over coding this workflow in the application is visibility -- every execution is recorded with input/output at each step, there are built-in retries with exponential backoff, and the visual graph in the console makes debugging trivial. For BMW, I would apply this pattern to vehicle data processing pipelines."

### KMS (Key Management Service)

"I created a Customer Managed Key with automatic annual rotation for encrypting all application secrets. The CMK gives full control over the key policy -- I can define exactly which IAM principals can encrypt, decrypt, and administer the key. This is essential for compliance at organizations like BMW where vehicle data encryption is mandatory. The alternative, AWS-managed keys, do not allow custom key policies or cross-account access."

### Secrets Manager

"I used Secrets Manager to store database credentials and JWT signing secrets, encrypted with our custom KMS key. Secrets Manager provides three things that environment variables do not: encryption at rest, IAM-based access control (only specific roles can read specific secrets), and a full CloudTrail audit trail showing who accessed what secret and when. In production, I would use Secrets Manager's automatic rotation feature with a Lambda function that rotates database credentials on a schedule."

### CloudWatch

"I built a CloudWatch monitoring stack with four components: a log group that aggregates container and application logs, a metric filter that counts ERROR and Exception patterns and converts them into a custom metric, a dashboard with graphs for application errors, Lambda invocations, and SQS queue depth, and an alarm on the dead letter queue that fires if any message arrives -- indicating a processing failure somewhere in the event pipeline. At BMW, this alarm would trigger a PagerDuty incident."

### CDK (Cloud Development Kit)

"I used CDK with Python to define all infrastructure as code across 8 stacks. CDK synthesizes Python code into CloudFormation templates, which gives you the declarative deployment and drift detection of CloudFormation with the full power of a programming language -- loops, conditionals, functions, type safety. I chose a multi-stack architecture for blast radius isolation and independent deployment -- the network team can update VPC without touching the application stack. Cross-stack references are handled automatically by CDK through CloudFormation exports."

### VPC/Networking

"I designed a VPC with 2 Availability Zones, each with a public and private subnet. The ALB sits in public subnets (internet-facing), while ECS tasks, RDS, and ElastiCache sit in private subnets (no public IP, no direct internet access). A NAT Gateway in the public subnet provides outbound-only internet access for private resources. Security groups act as virtual firewalls -- the RDS security group only allows port 5432 from within the VPC CIDR, so even if someone compromises the ALB, they cannot reach the database directly."

### RDS (Relational Database Service)

"I deployed RDS PostgreSQL 15 in private subnets on a db.t3.micro instance for the free tier. RDS handles automated backups, point-in-time recovery, OS patching, and monitoring -- things I would have to manage myself if running PostgreSQL in a container. The database is not publicly accessible and is protected by a security group that only allows connections from within the VPC. In production for BMW, I would enable Multi-AZ for automatic failover, use Secrets Manager for credential rotation, and enable encryption at rest with our CMK."

### ElastiCache

"I deployed ElastiCache Redis for caching and session storage, also in private subnets with a dedicated security group. Like RDS, ElastiCache handles the operational burden -- patching, failover, monitoring. Redis serves two purposes in this architecture: caching frequent database queries to reduce RDS load, and storing ephemeral data like 2FA codes and rate-limiting counters. In production, I would enable cluster mode for horizontal scaling and encryption in transit."

---

## How They All Work Together

Here is the narrative of how a complete request flows through the system, touching every service.

### A User Submits a Review

**Step 1: Browser -> CloudFront**
The user is on the Flutter web app at `https://dgqbhfkog47r7.cloudfront.net`. They fill out a review form and click Submit. The Flutter app sends a POST request to `https://dgqbhfkog47r7.cloudfront.net/api/v1/reviews`.

**Step 2: CloudFront -> ALB**
CloudFront sees the `/api/*` path and routes the request to the ALB origin (not S3). CloudFront handles TLS termination and forwards the request to the ALB over HTTP within the AWS network.

**Step 3: ALB -> ECS Fargate**
The ALB receives the request on port 80, checks the health of registered targets (ECS tasks), and forwards the request to a healthy ECS Fargate task running in a private subnet. The ALB does not need to know about Docker or containers -- it just forwards HTTP to the task's IP and port.

**Step 4: FastAPI Processes the Request**
The FastAPI application running inside the container receives the request. It:
- Validates the JWT token (secret stored in Secrets Manager, accessed via environment variable)
- Validates the review data (Pydantic schema)
- Connects to RDS PostgreSQL (endpoint from environment variable) to store the review
- Checks Redis cache (ElastiCache endpoint from environment variable) for any cached data
- Returns 201 Created to the user

**Step 5: Event Published to SNS**
After storing the review, the FastAPI app publishes an event to the `review-created` SNS topic:
```json
{
  "event_type": "review_created",
  "review_id": "abc-123",
  "rating": 5,
  "user_id": "user-456"
}
```

**Step 6: SNS -> SQS (Fan-out)**
SNS delivers the message to ALL subscribed SQS queues simultaneously:
- Analytics queue receives the message
- Notifications queue receives the message

**Step 7: SQS -> Lambda (Event Processing)**
Lambda's event source mapping polls both queues:
- **Analytics Lambda** receives the message from the analytics queue, processes it (update rating counts, calculate averages), and deletes it from the queue
- **Notification Lambda** receives the message from the notifications queue, sends a notification (email via SES, push via SNS), and deletes it from the queue

**Step 8: If Processing Fails**
If the Analytics Lambda throws an error, the message becomes visible again after the visibility timeout (60 seconds). Lambda retries. After 3 failures, SQS moves the message to the Dead Letter Queue.

**Step 9: DLQ Alarm Fires**
CloudWatch detects a message in the DLQ. The alarm transitions to ALARM state. In production, this would trigger an SNS notification to the on-call engineer's phone.

**Step 10: Step Functions Pipeline (Parallel)**
Simultaneously (or triggered by the SNS event), the Step Functions state machine executes:
1. **Validate Lambda** -- checks for spam, profanity, required fields
2. **Choice** -- if valid, continue; if invalid, reject
3. **Analyze Lambda** -- runs sentiment analysis on the review text
4. **Store Lambda** -- stores the enriched review in a data warehouse
5. **Notify Lambda** -- sends notifications about the processed review

**Step 11: Monitoring**
Throughout all of this:
- ECS container logs flow to CloudWatch Logs (`/ecs/thereview-api`)
- Lambda function logs flow to CloudWatch Logs (`/aws/lambda/thereview-*`)
- CloudWatch Metrics track Lambda invocations, errors, duration
- CloudWatch Metrics track SQS queue depth, message age
- The CloudWatch Dashboard displays all of this in real-time
- The Metric Filter counts ERROR patterns in logs

**The KMS + Secrets Manager Layer**
Underneath everything:
- The database password stored in Secrets Manager is encrypted by the KMS CMK
- The JWT secret stored in Secrets Manager is encrypted by the KMS CMK
- Every time a service reads a secret, CloudTrail logs the access
- The KMS key automatically rotates annually

---

## What I Would Do Differently in Production

These are improvements for a production BMW deployment. Mention these in the interview to show you understand the gap between a learning exercise and production.

### 1. Multi-AZ RDS
```python
multi_az=True  # Automatic failover to standby in another AZ
```
Cost doubles, but downtime drops from hours (replace instance) to seconds (automatic DNS failover).

### 2. RDS Credentials from Secrets Manager
```python
credentials=rds.Credentials.from_generated_secret("thereview_app")
# Instead of: rds.Credentials.from_password(... plain text ...)
```
RDS would auto-generate credentials and store them in Secrets Manager. ECS tasks would read secrets at runtime via the Task Execution Role. No passwords in environment variables.

### 3. ECS Deployment Circuit Breaker
```python
deployment_controller=ecs.DeploymentController(type=ecs.DeploymentControllerType.ECS),
circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
```
If a new deployment fails health checks, ECS automatically rolls back to the previous version instead of getting stuck.

### 4. Auto-Scaling
```python
scaling = self.fargate_service.service.auto_scale_task_count(
    min_capacity=2,     # Minimum 2 tasks (one per AZ)
    max_capacity=10,
)
scaling.scale_on_cpu_utilization("CpuScaling", target_utilization_percent=70)
scaling.scale_on_request_count("RequestScaling", requests_per_target=1000)
```

### 5. CI/CD Pipeline
```
GitHub Push -> CodePipeline -> CodeBuild (test + build) -> ECR -> ECS (blue/green deploy)
```
Or GitHub Actions with OIDC federation (no long-lived credentials).

### 6. WAF (Web Application Firewall)
```python
waf = wafv2.CfnWebACL(...)  # Attach to CloudFront
# Block SQL injection, XSS, rate limiting, geo-blocking
```

### 7. Custom Domain + ACM Certificate
```
thereview.bmw-cloud.com -> Route53 -> CloudFront -> (S3 + ALB)
```
With an ACM (AWS Certificate Manager) TLS certificate for the custom domain.

### 8. VPC Endpoints
```python
vpc.add_gateway_endpoint("S3Endpoint", service=ec2.GatewayVpcEndpointAwsService.S3)
vpc.add_interface_endpoint("SecretsEndpoint", service=ec2.InterfaceVpcEndpointAwsService.SECRETS_MANAGER)
```
Traffic to S3 and Secrets Manager stays within the AWS network (faster, cheaper, more secure).

### 9. Proper Logging with Structured JSON
Instead of plain-text log lines, use structured JSON logging so CloudWatch Insights can query fields:
```json
{"timestamp": "2026-04-06T12:00:00Z", "level": "ERROR", "service": "api", "request_id": "abc", "message": "DB connection failed"}
```

### 10. SQS FIFO Queues for Ordering
If message ordering matters (e.g., review-created must come before review-updated), use FIFO queues with message group IDs.

### 11. DLQ Redrive
Configure DLQ redrive to automatically re-process messages after the bug is fixed:
```bash
aws sqs start-message-move-task --source-arn <dlq-arn> --destination-arn <main-queue-arn>
```

### 12. X-Ray Tracing End-to-End
Enable X-Ray on ALB, ECS, Lambda, and Step Functions to trace a single request across all services. This is how you debug latency in a distributed system.

### 13. Separate AWS Accounts
```
AWS Organization
  +-- Management Account (billing, SCPs)
  +-- Dev Account (developers, experimentation)
  +-- Staging Account (pre-production testing)
  +-- Production Account (customer-facing, locked down)
```

### 14. Infrastructure Testing
```python
# CDK unit tests
def test_vpc_has_private_subnets():
    template = Template.from_stack(network_stack)
    template.resource_count_is("AWS::EC2::Subnet", 4)
    template.has_resource_properties("AWS::EC2::Subnet", {
        "MapPublicIpOnLaunch": False
    })
```

### 15. Cost Monitoring
- AWS Budgets with alerts at 50%, 80%, 100% of monthly budget
- Cost allocation tags on every resource
- NAT Gateway data processing charges can be surprising -- monitor them

---

## Quick Reference: Commands Used

```bash
# CDK
cdk bootstrap aws://886452735849/eu-north-1
cdk deploy TheReview-Network
cdk deploy TheReview-Secrets
cdk deploy TheReview-Storage
cdk deploy TheReview-Events
cdk deploy TheReview-ECS
cdk deploy TheReview-StepFunctions
cdk deploy TheReview-Monitoring
cdk deploy TheReview-Data
cdk destroy --all    # Tear down everything

# SNS Test
aws sns publish --topic-arn <arn> --message '{"test": true}'

# SQS Check
aws sqs get-queue-attributes --queue-url <url> --attribute-names ApproximateNumberOfMessages

# Step Functions Test
aws stepfunctions start-execution --state-machine-arn <arn> --input '{"title":"Great","rating":5}'

# Frontend Deploy
flutter build web
aws s3 sync build/web/ s3://thereview-frontend-886452735849
aws cloudfront create-invalidation --distribution-id <id> --paths "/*"

# ECS Debugging
aws ecs describe-services --cluster thereview-cluster --services thereview-api
aws logs tail /ecs/thereview-api --follow

# CloudFormation Recovery
aws cloudformation continue-update-rollback --stack-name TheReview-ECS
aws cloudformation cancel-update-stack --stack-name TheReview-ECS

# IAM Key Rotation
aws iam delete-access-key --user-name bllly.cpp --access-key-id AKIA...
aws iam create-access-key --user-name bllly.cpp
```

---

## Final Checklist Before the Interview

- [ ] Can you explain what EVERY service does and why you chose it?
- [ ] Can you draw the architecture diagram on a whiteboard?
- [ ] Can you explain the flow of a request from browser to database?
- [ ] Can you explain SNS vs SQS vs Kafka and when to use each?
- [ ] Can you explain ECS Fargate vs EC2 vs Lambda?
- [ ] Can you explain the fan-out pattern (SNS -> multiple SQS queues)?
- [ ] Can you explain the DLQ pattern and why it matters?
- [ ] Can you explain why databases go in private subnets?
- [ ] Can you explain Task Execution Role vs Task Role?
- [ ] Can you explain KMS customer managed keys vs AWS managed keys?
- [ ] Can you explain why you chose multi-stack over single-stack?
- [ ] Can you talk about EVERY error you hit and how you fixed it?
- [ ] Can you explain what you would do differently in production?
- [ ] Can you relate each service to a BMW use case (vehicle data, fleet management)?

**You built this. You debugged this. You understand this. Go crush it.**
