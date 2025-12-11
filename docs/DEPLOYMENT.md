# Deployment Guide

This guide provides step-by-step instructions for deploying the multi-cloud microservices architecture.

## 🚀 Pre-Deployment Checklist

### ✅ Prerequisites Verification

1. **Tools Installation**
   ```bash
   # Check Pulumi version
   pulumi version
   # Should be >= 3.100.0

   # Check Python version
   python --version
   # Should be >= 3.9

   # Check AWS CLI
   aws --version
   # Should be >= 2.0

   # Check GCP CLI
   gcloud --version
   # Should be latest
   ```

2. **Cloud Account Access**
   ```bash
   # Verify AWS access
   aws sts get-caller-identity

   # Verify GCP access
   gcloud auth list
   gcloud projects list
   ```

3. **Required APIs and Services**
   ```bash
   # Enable GCP APIs
   gcloud services enable compute.googleapis.com
   gcloud services enable container.googleapis.com
   gcloud services enable run.googleapis.com
   gcloud services enable cloudkms.googleapis.com
   gcloud services enable monitoring.googleapis.com
   gcloud services enable logging.googleapis.com
   gcloud services enable cloudasset.googleapis.com
   gcloud services enable cloudresourcemanager.googleapis.com
   gcloud services enable iam.googleapis.com
   gcloud services enable secretmanager.googleapis.com
   ```

### 🔐 Secrets Configuration

1. **AWS Credentials**
   ```bash
   # Option 1: Environment variables
   export AWS_ACCESS_KEY_ID=your_access_key
   export AWS_SECRET_ACCESS_KEY=your_secret_key
   export AWS_DEFAULT_REGION=us-west-2

   # Option 2: AWS CLI configuration
   aws configure
   ```

2. **GCP Service Account**
   ```bash
   # Create service account
   gcloud iam service-accounts create pulumi-deployer \
     --display-name="Pulumi Deployer"

   # Grant necessary roles
   gcloud projects add-iam-policy-binding your-project \
     --member="serviceAccount:pulumi-deployer@your-project.iam.gserviceaccount.com" \
     --role="roles/editor"

   # Create and download key
   gcloud iam service-accounts keys create key.json \
     --iam-account=pulumi-deployer@your-project.iam.gserviceaccount.com

   # Set environment variable
   export GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json
   ```

3. **Pulumi Access Token**
   ```bash
   # Get token from https://app.pulumi.com/settings/tokens
   export PULUMI_ACCESS_TOKEN=your_pulumi_token
   ```

## 🏗️ Environment Setup

### Development Environment

1. **Initialize Stack**
   ```bash
   pulumi stack init dev
   ```

2. **Configure Settings**
   ```bash
   pulumi config set aws:region us-west-2
   pulumi config set gcp:project your-gcp-project-dev
   pulumi config set gcp:region us-central1
   pulumi config set environment dev
   pulumi config set microservices-multicloud:projectName microservices-multicloud
   ```

3. **Optional: Set Secrets**
   ```bash
   # Database passwords, API keys, etc.
   pulumi config set --secret database:password your_secure_password
   pulumi config set --secret api:keys your_api_keys
   ```

### Staging Environment

1. **Initialize Stack**
   ```bash
   pulumi stack init staging
   ```

2. **Configure Settings**
   ```bash
   pulumi config set aws:region us-west-2
   pulumi config set gcp:project your-gcp-project-staging
   pulumi config set gcp:region us-central1
   pulumi config set environment staging
   pulumi config set microservices-multicloud:projectName microservices-multicloud
   ```

### Production Environment

1. **Initialize Stack**
   ```bash
   pulumi stack init prod
   ```

2. **Configure Settings**
   ```bash
   pulumi config set aws:region us-west-2
   pulumi config set gcp:project your-gcp-project-prod
   pulumi config set gcp:region us-central1
   pulumi config set environment prod
   pulumi config set microservices-multicloud:projectName microservices-multicloud
   ```

## 📦 Infrastructure Deployment

### Step 1: Validate Configuration

```bash
# Switch to desired environment
pulumi stack select dev

# Validate configuration
pulumi preview

# Check for any configuration issues
pulumi config
```

### Step 2: Deploy Core Infrastructure

```bash
# Deploy with detailed logging
pulumi up --verbose

# Expected resources:
# - AWS VPC and networking (15-20 resources)
# - GCP VPC and networking (10-15 resources)
# - Encryption keys (2-4 resources)
# - IAM roles and policies (20-30 resources)
# - Total: ~50-70 resources
```

### Step 3: Verify Core Deployment

```bash
# Check stack outputs
pulumi stack output

# Verify AWS resources
aws ec2 describe-vpcs --filters "Name=tag:Project,Values=microservices-multicloud"
aws ecs list-clusters

# Verify GCP resources
gcloud compute networks list
gcloud run services list
```

### Step 4: Deploy Application Services

```bash
# The services are deployed as part of the main stack
# Verify service deployment
aws ecs list-services --cluster microservices-multicloud-dev-cluster
gcloud run services list --filter="metadata.labels.environment=dev"
```

### Step 5: Configure DNS and Failover

```bash
# Verify Route 53 configuration
aws route53 list-hosted-zones
aws route53 list-health-checks

# Test DNS resolution
nslookup api.microservices-multicloud-dev.com
```

## 🔧 Post-Deployment Configuration

### 1. Update DNS Records

If you have a custom domain, update your DNS provider to point to the Route 53 name servers:

```bash
# Get name servers
aws route53 get-hosted-zone --id Z1234567890ABC

# Update your domain's DNS settings to use these name servers
```

### 2. Configure SSL Certificates

```bash
# For custom domains, request SSL certificates
aws acm request-certificate \
  --domain-name api.yourdomain.com \
  --validation-method DNS \
  --region us-west-2

# For GCP
gcloud compute ssl-certificates create your-ssl-cert \
  --domains=api.yourdomain.com \
  --global
```

### 3. Set up Monitoring Alerts

```bash
# Verify CloudWatch alarms
aws cloudwatch describe-alarms

# Verify GCP alert policies
gcloud alpha monitoring policies list
```

### 4. Configure Backup and Disaster Recovery

```bash
# Enable automated backups for databases
# Configure cross-region replication
# Set up disaster recovery procedures
```

## 🧪 Testing Deployment

### 1. Health Checks

```bash
# Test AWS endpoints
curl -f https://aws-api-gateway.microservices-multicloud-dev.com/health
curl -f https://aws-user-service.microservices-multicloud-dev.com/health
curl -f https://aws-order-service.microservices-multicloud-dev.com/health
curl -f https://aws-notification-service.microservices-multicloud-dev.com/health

# Test GCP endpoints
curl -f https://gcp-api-gateway.microservices-multicloud-dev.com/health
curl -f https://gcp-user-service.microservices-multicloud-dev.com/health
curl -f https://gcp-order-service.microservices-multicloud-dev.com/health
curl -f https://gcp-notification-service.microservices-multicloud-dev.com/health
```

### 2. Failover Testing

```bash
# Test primary endpoint (should route to AWS)
curl -f https://api.microservices-multicloud-dev.com/health

# Test latency-based routing
curl -f https://latency.microservices-multicloud-dev.com/health

# Test weighted routing
curl -f https://weighted.microservices-multicloud-dev.com/health
```

### 3. Security Testing

```bash
# Test security headers
curl -I https://api.microservices-multicloud-dev.com/

# Test rate limiting
for i in {1..101}; do
  curl https://api.microservices-multicloud-dev.com/
done
```

### 4. Performance Testing

```bash
# Install Apache Bench
sudo apt-get install apache2-utils

# Basic load test
ab -n 1000 -c 10 https://api.microservices-multicloud-dev.com/

# Or use wrk for more advanced testing
wrk -t10 -c100 -d30s https://api.microservices-multicloud-dev.com/
```

## 🔄 Rolling Updates

### Application Updates

1. **Build New Images**
   ```bash
   # Build updated microservice
   cd microservices/api-gateway
   docker build -t api-gateway:v2 .
   docker tag api-gateway:v2 your-registry/api-gateway:v2
   docker push your-registry/api-gateway:v2
   ```

2. **Update ECS Services**
   ```bash
   # Update task definition with new image
   aws ecs update-service \
     --cluster microservices-multicloud-dev-cluster \
     --service microservices-multicloud-dev-api-gateway \
     --force-new-deployment
   ```

3. **Update Cloud Run Services**
   ```bash
   gcloud run deploy microservices-multicloud-dev-api-gateway \
     --image=your-registry/api-gateway:v2 \
     --region=us-central1
   ```

### Infrastructure Updates

1. **Preview Changes**
   ```bash
   pulumi preview
   ```

2. **Apply Updates**
   ```bash
   pulumi up
   ```

3. **Rollback if Needed**
   ```bash
   # View update history
   pulumi history

   # Rollback to previous version
   pulumi rollback
   ```

## 🚨 Troubleshooting

### Common Deployment Issues

1. **Permission Denied Errors**
   ```bash
   # Check AWS permissions
   aws iam get-user-policy --user-name your-user --policy-name AdministratorAccess

   # Check GCP permissions
   gcloud projects get-iam-policy your-project
   ```

2. **Resource Already Exists**
   ```bash
   # Import existing resource
   pulumi import aws:ec2/vpc:Vpc existing-vpc vpc-12345

   # Or delete and recreate
   aws ec2 delete-vpc --vpc-id vpc-12345
   ```

3. **Pulumi State Issues**
   ```bash
   # Refresh state
   pulumi refresh

   # Export state for backup
   pulumi stack export > backup.json

   # Import state if corrupted
   pulumi stack import backup.json
   ```

4. **Network Connectivity Issues**
   ```bash
   # Check VPC peering/VPN status
   aws ec2 describe-vpc-peering-connections
   gcloud compute vpn-tunnels describe tunnel-name --region=us-central1

   # Test connectivity
   ping 10.0.1.10  # AWS private IP
   ping 192.168.1.10  # GCP private IP
   ```

### Health Check Failures

1. **Service Not Responding**
   ```bash
   # Check service logs
   aws logs tail /ecs/microservices-multicloud-dev-api-gateway --follow
   gcloud logging read "resource.type=cloud_run_revision"
   ```

2. **Load Balancer Issues**
   ```bash
   # Check ALB target health
   aws elbv2 describe-target-health --target-group-arn arn:aws:...

   # Check GCP load balancer
   gcloud compute backend-services get-health backend-service-name --global
   ```

### Performance Issues

1. **High Latency**
   ```bash
   # Check CloudWatch metrics
   aws cloudwatch get-metric-statistics \
     --namespace AWS/ApplicationELB \
     --metric-name TargetResponseTime \
     --start-time 2023-01-01T00:00:00Z \
     --end-time 2023-01-01T23:59:59Z \
     --period 300 \
     --statistics Average
   ```

2. **Resource Constraints**
   ```bash
   # Check ECS service utilization
   aws ecs describe-services \
     --cluster cluster-name \
     --services service-name

   # Check Cloud Run metrics
   gcloud monitoring metrics list \
     --filter="metric.type=run.googleapis.com/container/cpu/utilizations"
   ```

## 📊 Monitoring and Maintenance

### Daily Operations

1. **Check Service Health**
   ```bash
   # Automated health checks via monitoring dashboards
   # AWS CloudWatch Dashboard
   # GCP Cloud Monitoring Dashboard
   ```

2. **Review Logs**
   ```bash
   # Check for errors and warnings
   aws logs filter-log-events \
     --log-group-name /ecs/microservices-multicloud-dev-api-gateway \
     --filter-pattern "ERROR"

   gcloud logging read "severity>=WARNING"
   ```

3. **Monitor Costs**
   ```bash
   # AWS Cost Explorer
   aws ce get-cost-and-usage \
     --time-period Start=2023-01-01,End=2023-01-31 \
     --granularity MONTHLY \
     --metrics BlendedCost

   # GCP Billing
   gcloud billing projects describe your-project
   ```

### Weekly Operations

1. **Security Reviews**
   ```bash
   # Check GuardDuty findings
   aws guardduty list-findings --detector-id detector-id

   # Review Security Hub findings
   aws securityhub get-findings
   ```

2. **Performance Reviews**
   ```bash
   # Analyze performance trends
   # Review auto-scaling events
   # Check for optimization opportunities
   ```

3. **Backup Verification**
   ```bash
   # Verify backup completeness
   # Test restore procedures
   ```

### Monthly Operations

1. **Update Dependencies**
   ```bash
   # Update Pulumi
   pulumi upgrade

   # Update Python dependencies
   pip install -r requirements.txt --upgrade

   # Update Node.js dependencies
   cd microservices/api-gateway
   npm update
   ```

2. **Security Patching**
   ```bash
   # Update base Docker images
   # Apply OS patches
   # Update cloud provider services
   ```

3. **Capacity Planning**
   ```bash
   # Review growth trends
   # Plan for resource scaling
   # Optimize costs
   ```

## 🔄 Disaster Recovery

### Backup Procedures

1. **Infrastructure as Code**
   ```bash
   # Pulumi state is automatically backed up
   # Git repository contains all infrastructure code
   ```

2. **Application Data**
   ```bash
   # Database backups
   # File storage backups
   # Configuration backups
   ```

### Recovery Procedures

1. **Complete Environment Recreation**
   ```bash
   # Clone repository
   git clone <repository-url>

   # Restore Pulumi state
   pulumi stack import backup.json

   # Deploy infrastructure
   pulumi up
   ```

2. **Service-Level Recovery**
   ```bash
   # Individual service restoration
   # Database restoration
   # Traffic rerouting
   ```

## 📋 Deployment Checklist

### Pre-Deployment

- [ ] Prerequisites verified
- [ ] Credentials configured
- [ ] Configuration validated
- [ ] Backup created
- [ ] Team notified

### During Deployment

- [ ] Preview reviewed
- [ ] Deployment monitoring
- [ ] Health checks passing
- [ ] Performance metrics normal
- [ ] Error rates acceptable

### Post-Deployment

- [ ] All services healthy
- [ ] Monitoring configured
- [ ] Documentation updated
- [ ] Team notified
- [ ] Deployment documented

## 🆘 Emergency Procedures

### Rollback Procedures

1. **Infrastructure Rollback**
   ```bash
   pulumi rollback
   ```

2. **Application Rollback**
   ```bash
   # AWS ECS
   aws ecs update-service \
     --cluster cluster-name \
     --service service-name \
     --task-definition previous-task-definition

   # GCP Cloud Run
   gcloud run services update-traffic service-name \
     --to-revisions=previous-revision=100
   ```

### Incident Response

1. **Immediate Response**
   - Assess impact and scope
   - Implement immediate mitigation
   - Notify stakeholders

2. **Investigation**
   - Collect logs and metrics
   - Identify root cause
   - Document findings

3. **Resolution**
   - Implement permanent fix
   - Verify resolution
   - Update procedures

For additional support, contact the DevOps team or create an incident ticket.