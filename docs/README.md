# Multi-Cloud Microservices Architecture

Production-ready Pulumi project deploying Node.js microservices across AWS and GCP with secure-by-default networking, cross-cloud failover, and comprehensive monitoring.

## 🏗️ Architecture Overview

This project implements a robust multi-cloud microservices architecture that spans AWS and GCP, providing:

- **High Availability**: Automatic failover between AWS and GCP
- **Secure Networking**: Private subnets, VPN connectivity, and least-privilege IAM
- **Comprehensive Monitoring**: CloudWatch, Cloud Operations, and custom metrics
- **Production-Ready**: CI/CD, drift detection, and compliance monitoring

### Key Components

- **AWS Infrastructure**: ECS Fargate, Application Load Balancer, VPC, Transit Gateway
- **GCP Infrastructure**: Cloud Run, Global Load Balancer, VPC, Cloud VPN
- **Cross-Cloud Connectivity**: AWS Interconnect with Transit Gateway and Cloud VPN
- **DNS & Failover**: Route 53 with health checks and traffic routing policies
- **Security**: KMS encryption, least-privilege IAM, security groups, and firewall rules
- **Monitoring**: Multi-cloud observability with alerting and dashboards

## 📋 Prerequisites

### Required Tools

- [Pulumi CLI](https://www.pulumi.com/docs/get-started/install/) (v3.100.0+)
- [Python](https://www.python.org/downloads/) (3.9+)
- [AWS CLI](https://aws.amazon.com/cli/) (v2.0+)
- [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) (latest)
- [Node.js](https://nodejs.org/) (18+) for microservices
- [Docker](https://docs.docker.com/get-docker/) for containerization

### Cloud Accounts & Permissions

#### AWS Requirements

- AWS account with administrative access
- AWS CLI configured with credentials
- Following services enabled:
  - ECS, VPC, Route 53, KMS, CloudWatch
  - Config, GuardDuty, Security Hub
  - Lambda, SNS, S3

#### GCP Requirements

- GCP project with billing enabled
- Service account with Project Owner role
- Following APIs enabled:
  ```bash
  gcloud services enable compute.googleapis.com
  gcloud services enable container.googleapis.com
  gcloud services enable run.googleapis.com
  gcloud services enable cloudkms.googleapis.com
  gcloud services enable monitoring.googleapis.com
  gcloud services enable logging.googleapis.com
  gcloud services enable cloudasset.googleapis.com
  ```

### Secret Management

Configure the following secrets in your environment:

#### AWS Credentials
```bash
export AWS_ACCESS_KEY_ID=your_aws_access_key
export AWS_SECRET_ACCESS_KEY=your_aws_secret_key
export AWS_DEFAULT_REGION=us-west-2
```

#### GCP Credentials
```bash
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account-key.json
export GOOGLE_PROJECT=your-gcp-project-id
```

#### Pulumi Access Token
```bash
export PULUMI_ACCESS_TOKEN=your_pulumi_token
```

## 🚀 Quick Start

### 1. Clone and Setup

```bash
git clone <repository-url>
cd microservices-multicloud
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Pulumi

```bash
# Initialize Pulumi project
pulumi login

# Create and configure development stack
pulumi stack init dev
pulumi config set aws:region us-west-2
pulumi config set gcp:project your-gcp-project-dev
pulumi config set gcp:region us-central1
pulumi config set environment dev
```

### 3. Deploy Infrastructure

```bash
# Preview deployment
pulumi preview

# Deploy to development
pulumi up
```

### 4. Verify Deployment

```bash
# Check stack outputs
pulumi stack output

# Test health endpoints
curl https://api.microservices-multicloud-dev.com/health
```

## 🏗️ Project Structure

```
microservices-multicloud/
├── components/              # Reusable infrastructure components
│   ├── aws/                # AWS-specific components
│   │   ├── network.py      # VPC, subnets, security groups
│   │   ├── iam.py          # IAM roles and policies
│   │   └── ecs.py          # ECS cluster and services
│   ├── gcp/                # GCP-specific components
│   │   ├── network.py      # VPC, subnets, firewall rules
│   │   ├── iam.py          # Service accounts and IAM
│   │   └── cloudrun.py     # Cloud Run services
│   └── shared/             # Cross-cloud components
│       ├── encryption.py   # KMS keys and encryption
│       ├── failover.py     # DNS failover and traffic routing
│       ├── monitoring.py   # Cross-cloud monitoring
│       └── compliance.py   # Drift detection and compliance
├── config/                 # Configuration management
│   └── settings.py         # Global configuration and validation
├── stacks/                 # Environment-specific configurations
│   ├── dev/
│   ├── staging/
│   └── prod/
├── microservices/          # Node.js microservices
│   ├── api-gateway/        # API Gateway service
│   ├── user-service/       # User management service
│   ├── order-service/      # Order processing service
│   └── notification-service/ # Notification service
├── ci-cd/                  # CI/CD pipeline definitions
│   └── .github/workflows/  # GitHub Actions workflows
├── docs/                   # Documentation
├── scripts/                # Utility scripts
└── __main__.py             # Main Pulumi program
```

## 🌐 Multi-Cloud Architecture

### Network Architecture

```
┌─────────────────┐    VPN/Interconnect    ┌─────────────────┐
│      AWS        │◄──────────────────────►│      GCP        │
│  us-west-2      │                        │  us-central1    │
│                 │                        │                 │
│ ┌─────────────┐ │                        │ ┌─────────────┐ │
│ │     VPC     │ │                        │ │     VPC     │ │
│ │10.0.0.0/16  │ │                        │ │192.168.0.0/16│ │
│ │             │ │                        │ │             │ │
│ │ ┌─────────┐ │ │                        │ │ ┌─────────┐ │ │
│ │ │Private  │ │ │                        │ │ │Private  │ │ │
│ │ │Subnets  │ │ │                        │ │ │Subnet   │ │ │
│ │ │         │ │ │                        │ │ │         │ │ │
│ │ │  ECS    │ │ │                        │ │ │Cloud Run│ │ │
│ │ │Services │ │ │                        │ │ │Services │ │ │
│ │ └─────────┘ │ │                        │ │ └─────────┘ │ │
│ └─────────────┘ │                        │ └─────────────┘ │
│                 │                        │                 │
│ ┌─────────────┐ │                        │ ┌─────────────┐ │
│ │     ALB     │ │                        │ │Global LB    │ │
│ └─────────────┘ │                        │ └─────────────┘ │
└─────────────────┘                        └─────────────────┘
          │                                          │
          │              Route 53 DNS                │
          └──────────────► Failover ◄────────────────┘
```

### Service Communication

1. **External Traffic**: Route 53 → Primary (AWS ALB) → Secondary (GCP Global LB)
2. **Internal Communication**: Service mesh with cross-cloud connectivity
3. **Data Synchronization**: Event-driven architecture with message queues

### Failover Strategy

- **Primary**: AWS (us-west-2)
- **Secondary**: GCP (us-central1)
- **DNS TTL**: 60 seconds for fast failover
- **Health Checks**: Every 30 seconds with 3-failure threshold

## 🔧 Configuration

### Environment Variables

| Variable | Description | Required | Default |
|----------|-------------|----------|---------|
| `AWS_REGION` | AWS deployment region | Yes | `us-west-2` |
| `GCP_PROJECT` | GCP project ID | Yes | - |
| `GCP_REGION` | GCP deployment region | Yes | `us-central1` |
| `ENVIRONMENT` | Deployment environment | Yes | `dev` |

### Pulumi Configuration

Configure each stack with environment-specific settings:

```bash
# Development
pulumi config set aws:region us-west-2
pulumi config set gcp:project myproject-dev
pulumi config set environment dev

# Staging
pulumi config set gcp:project myproject-staging
pulumi config set environment staging

# Production
pulumi config set gcp:project myproject-prod
pulumi config set environment prod
```

### Infrastructure Customization

Modify `config/settings.py` to customize:
- Network CIDR ranges
- Service configurations
- Security settings
- Monitoring thresholds

## 🔐 Security Features

### Encryption

- **AWS KMS**: Automatic key rotation, CloudWatch logs encryption
- **GCP KMS**: Regional keys with rotation policies
- **Transit Encryption**: All inter-service communication encrypted

### Network Security

- **Private Subnets**: All services deployed in private subnets
- **Security Groups**: Least-privilege access controls
- **Firewall Rules**: GCP firewall rules with deny-by-default
- **VPN Connectivity**: Encrypted cross-cloud communication

### Identity & Access Management

- **AWS IAM**: Service-specific roles with minimal permissions
- **GCP Service Accounts**: Custom roles with principle of least privilege
- **Cross-Service Auth**: JWT-based authentication between services

### Compliance & Monitoring

- **AWS Config**: Resource compliance monitoring
- **Security Hub**: Centralized security findings
- **GuardDuty**: Threat detection
- **Cloud Security Command Center**: GCP security monitoring

## 📊 Monitoring & Observability

### Metrics & Dashboards

#### AWS CloudWatch
- ECS service metrics (CPU, memory, tasks)
- Application Load Balancer metrics
- Custom application metrics
- Cross-cloud health status

#### GCP Cloud Operations
- Cloud Run service metrics
- Global Load Balancer metrics
- Custom metrics via API
- Log-based metrics

### Alerting

#### Critical Alerts
- Service health failures
- High error rates (>5%)
- Resource utilization (>80%)
- Security violations

#### Notification Channels
- Slack integration
- Email notifications
- PagerDuty escalation (production)

### Log Aggregation

- **Centralized Logging**: CloudWatch and Cloud Logging
- **Structured Logs**: JSON format with correlation IDs
- **Log Retention**: 30 days (dev/staging), 90 days (prod)
- **Security Logs**: Extended retention for audit trails

## 🔄 CI/CD Pipeline

### Pipeline Stages

1. **Security Scan**: Bandit, Safety, Checkov
2. **Validation**: Pulumi preview and configuration validation
3. **Testing**: Unit tests, integration tests, security tests
4. **Build**: Docker image creation with multi-arch support
5. **Deploy**: Environment-specific deployments
6. **Monitor**: Post-deployment health checks

### Branch Strategy

- `main`: Production deployments
- `develop`: Development deployments
- `feature/*`: Feature development with PR previews

### Deployment Environments

```mermaid
graph LR
    A[Feature Branch] --> B[Pull Request]
    B --> C[Development]
    C --> D[Staging]
    D --> E[Production]
```

### Automated Testing

- **Unit Tests**: Service-level testing
- **Integration Tests**: Cross-service communication
- **Security Tests**: Container and dependency scanning
- **Smoke Tests**: Post-deployment health verification

## 🐛 Troubleshooting

### Common Issues

#### Deployment Failures

1. **AWS Permission Issues**
   ```bash
   # Check AWS credentials
   aws sts get-caller-identity

   # Verify required permissions
   aws iam get-user-policy --user-name your-user --policy-name your-policy
   ```

2. **GCP Permission Issues**
   ```bash
   # Check GCP authentication
   gcloud auth list

   # Verify project access
   gcloud projects get-iam-policy your-project
   ```

3. **Pulumi State Issues**
   ```bash
   # Refresh state
   pulumi refresh

   # Import existing resources
   pulumi import aws:ec2/vpc:Vpc vpc-name vpc-12345
   ```

#### Connectivity Issues

1. **Cross-Cloud VPN**
   ```bash
   # Check VPN status (AWS)
   aws ec2 describe-vpn-connections

   # Check VPN status (GCP)
   gcloud compute vpn-tunnels list
   ```

2. **DNS Resolution**
   ```bash
   # Test DNS resolution
   nslookup api.microservices-multicloud-dev.com

   # Check Route 53 health checks
   aws route53 get-health-check --health-check-id check-id
   ```

#### Service Health Issues

1. **Check Service Status**
   ```bash
   # AWS ECS services
   aws ecs describe-services --cluster cluster-name --services service-name

   # GCP Cloud Run services
   gcloud run services describe service-name --region=us-central1
   ```

2. **View Logs**
   ```bash
   # AWS CloudWatch logs
   aws logs tail /ecs/service-name --follow

   # GCP Cloud Logging
   gcloud logging read "resource.type=cloud_run_revision"
   ```

### Support Resources

- [Pulumi Documentation](https://www.pulumi.com/docs/)
- [AWS Documentation](https://docs.aws.amazon.com/)
- [GCP Documentation](https://cloud.google.com/docs)
- [Project Issues](https://github.com/your-org/microservices-multicloud/issues)

## 📈 Performance Optimization

### Cost Optimization

1. **Use Spot Instances**: Configure ECS with Fargate Spot
2. **Right-Sizing**: Monitor and adjust resource allocations
3. **Reserved Capacity**: Purchase reserved instances for production
4. **Auto-Scaling**: Configure based on demand patterns

### Performance Tuning

1. **Connection Pooling**: Optimize database connections
2. **Caching**: Implement Redis/Memcached for frequent data
3. **CDN**: Use CloudFront and Cloud CDN for static content
4. **Load Balancing**: Optimize routing algorithms

## 🔮 Future Enhancements

### Planned Features

- [ ] **Service Mesh**: Implement Istio for advanced traffic management
- [ ] **GitOps**: Migrate to ArgoCD for declarative deployments
- [ ] **Multi-Region**: Expand to additional AWS and GCP regions
- [ ] **Data Pipeline**: Implement real-time data synchronization
- [ ] **AI/ML**: Add ML model serving capabilities

### Scalability Roadmap

1. **Horizontal Scaling**: Auto-scaling based on metrics
2. **Database Sharding**: Implement database partitioning
3. **Event Sourcing**: Migrate to event-driven architecture
4. **Microservice Decomposition**: Further service breakdown

## 📝 Contributing

Please see [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on:
- Code style and standards
- Testing requirements
- Pull request process
- Security considerations

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🆘 Support

For support and questions:
- Create an [issue](https://github.com/your-org/microservices-multicloud/issues)
- Join our [Slack workspace](https://your-workspace.slack.com)
- Contact the team at devops@yourcompany.com