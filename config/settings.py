"""
Configuration settings for multi-cloud microservices deployment.
Provides environment-specific configurations and validation.
"""

from typing import Dict, Any, Optional
import pulumi
from pydantic import BaseModel, Field, validator


class AWSConfig(BaseModel):
    """AWS-specific configuration."""
    region: str = Field(default="us-west-2", description="AWS region")
    availability_zones: list[str] = Field(default_factory=lambda: ["us-west-2a", "us-west-2b"])
    vpc_cidr: str = Field(default="10.0.0.0/16", description="VPC CIDR block")
    private_subnet_cidrs: list[str] = Field(default_factory=lambda: ["10.0.1.0/24", "10.0.2.0/24"])
    public_subnet_cidrs: list[str] = Field(default_factory=lambda: ["10.0.101.0/24", "10.0.102.0/24"])

    @validator('vpc_cidr')
    def validate_cidr(cls, v):
        # Basic CIDR validation
        if not v or '/' not in v:
            raise ValueError('Invalid CIDR format')
        return v


class GCPConfig(BaseModel):
    """GCP-specific configuration."""
    project_id: str = Field(description="GCP project ID")
    region: str = Field(default="us-central1", description="GCP region")
    zones: list[str] = Field(default_factory=lambda: ["us-central1-a", "us-central1-b"])
    vpc_cidr: str = Field(default="192.168.0.0/16", description="VPC CIDR block")
    private_subnet_cidr: str = Field(default="192.168.1.0/24", description="Private subnet CIDR")
    public_subnet_cidr: str = Field(default="192.168.101.0/24", description="Public subnet CIDR")


class MicroserviceConfig(BaseModel):
    """Configuration for individual microservices."""
    name: str
    image: str
    port: int = 3000
    cpu: float = 0.5
    memory: str = "512Mi"
    replicas: int = 2
    environment_vars: Dict[str, str] = Field(default_factory=dict)
    health_check_path: str = "/health"


class GlobalConfig(BaseModel):
    """Global configuration for the entire deployment."""
    project_name: str = Field(default="microservices-multicloud")
    environment: str = Field(default="dev")
    aws: AWSConfig = Field(default_factory=AWSConfig)
    gcp: GCPConfig

    # Security settings
    enable_encryption: bool = Field(default=True)
    enable_network_policies: bool = Field(default=True)
    enable_monitoring: bool = Field(default=True)
    enable_drift_detection: bool = Field(default=True)

    # Failover settings
    enable_cross_cloud_failover: bool = Field(default=True)
    failover_threshold: int = Field(default=3, description="Health check failures before failover")

    # Microservices
    microservices: Dict[str, MicroserviceConfig] = Field(default_factory=dict)


def get_config() -> GlobalConfig:
    """Get configuration from Pulumi config and environment."""
    config = pulumi.Config()

    # Get basic settings
    environment = config.get("environment") or "dev"
    project_name = config.get("projectName") or "microservices-multicloud"

    # AWS configuration
    aws_region = config.get("aws:region") or "us-west-2"
    aws_config = AWSConfig(region=aws_region)

    # GCP configuration
    gcp_project = config.require("gcp:project")
    gcp_region = config.get("gcp:region") or "us-central1"
    gcp_config = GCPConfig(project_id=gcp_project, region=gcp_region)

    # Define microservices
    microservices = {
        "api-gateway": MicroserviceConfig(
            name="api-gateway",
            image="microservices/api-gateway:latest",
            port=8080,
            cpu=1.0,
            memory="1Gi",
            replicas=3,
            environment_vars={
                "NODE_ENV": environment,
                "PORT": "8080"
            }
        ),
        "user-service": MicroserviceConfig(
            name="user-service",
            image="microservices/user-service:latest",
            port=3001,
            environment_vars={
                "NODE_ENV": environment,
                "PORT": "3001",
                "DATABASE_TYPE": "postgres"
            }
        ),
        "order-service": MicroserviceConfig(
            name="order-service",
            image="microservices/order-service:latest",
            port=3002,
            environment_vars={
                "NODE_ENV": environment,
                "PORT": "3002",
                "DATABASE_TYPE": "postgres"
            }
        ),
        "notification-service": MicroserviceConfig(
            name="notification-service",
            image="microservices/notification-service:latest",
            port=3003,
            cpu=0.25,
            memory="256Mi",
            environment_vars={
                "NODE_ENV": environment,
                "PORT": "3003"
            }
        )
    }

    return GlobalConfig(
        project_name=project_name,
        environment=environment,
        aws=aws_config,
        gcp=gcp_config,
        microservices=microservices
    )


def get_tags(config: GlobalConfig, additional_tags: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Generate consistent tags for all resources."""
    base_tags = {
        "Project": config.project_name,
        "Environment": config.environment,
        "ManagedBy": "Pulumi",
        "Architecture": "MultiCloud"
    }

    if additional_tags:
        base_tags.update(additional_tags)

    return base_tags


def get_labels(config: GlobalConfig, additional_labels: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Generate consistent labels for GCP resources."""
    base_labels = {
        "project": config.project_name.replace("_", "-"),
        "environment": config.environment,
        "managed-by": "pulumi",
        "architecture": "multicloud"
    }

    if additional_labels:
        base_labels.update(additional_labels)

    return base_labels