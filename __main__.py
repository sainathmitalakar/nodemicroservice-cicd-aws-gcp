"""
Main Pulumi program for multi-cloud microservices deployment.
Orchestrates the deployment of infrastructure components across AWS and GCP.
"""

import pulumi
from config.settings import get_config

# Import components
from components.shared.encryption import EncryptionKeys
from components.aws.network import VPCNetwork as AWSVPCNetwork, TransitGateway
from components.aws.iam import IAMRoles
from components.aws.ecs import ECSCluster
from components.gcp.network import VPCNetwork as GCPVPCNetwork, CloudVPN
from components.gcp.iam import ServiceAccounts, IAMPolicies
from components.gcp.cloudrun import CloudRunServices
from components.shared.failover import CrossCloudFailover, GlobalTrafficManager
from components.shared.monitoring import MonitoringStack
from components.shared.compliance import DriftDetection, SecurityCompliance


def main():
    """Main deployment function."""

    # Get configuration
    config = get_config()

    # Create encryption keys (shared across both clouds)
    encryption_keys = EncryptionKeys(
        "encryption-keys",
        config
    )

    # Deploy AWS infrastructure
    aws_vpc = AWSVPCNetwork(
        "aws-vpc-network",
        config
    )

    aws_iam = IAMRoles(
        "aws-iam-roles",
        config,
        encryption_keys.aws_kms_key_arn
    )

    aws_ecs = ECSCluster(
        "aws-ecs-cluster",
        config,
        aws_vpc,
        aws_iam,
        encryption_keys.aws_kms_key_arn
    )

    # Deploy GCP infrastructure
    gcp_vpc = GCPVPCNetwork(
        "gcp-vpc-network",
        config
    )

    gcp_iam = ServiceAccounts(
        "gcp-service-accounts",
        config
    )

    gcp_iam_policies = IAMPolicies(
        "gcp-iam-policies",
        config,
        gcp_iam
    )

    gcp_cloudrun = CloudRunServices(
        "gcp-cloudrun-services",
        config,
        gcp_vpc,
        gcp_iam,
        encryption_keys.gcp_crypto_key_id
    )

    # Create Transit Gateway for cross-cloud connectivity
    transit_gateway = TransitGateway(
        "aws-transit-gateway",
        config,
        aws_vpc
    )

    # Create Cloud VPN for GCP to AWS connectivity
    cloud_vpn = CloudVPN(
        "gcp-cloud-vpn",
        config,
        gcp_vpc,
        # In a real deployment, you would get this from the AWS VPN gateway
        pulumi.Output.from_input("203.0.113.12")  # Placeholder IP
    )

    # Set up cross-cloud failover and traffic management
    cross_cloud_failover = CrossCloudFailover(
        "cross-cloud-failover",
        config,
        aws_ecs.alb.dns_name,
        aws_ecs.alb.zone_id,
        gcp_cloudrun.load_balancer.ip_address
    )

    global_traffic_manager = GlobalTrafficManager(
        "global-traffic-manager",
        config,
        cross_cloud_failover.hosted_zone.zone_id,
        aws_ecs.alb.dns_name,
        aws_ecs.alb.zone_id,
        gcp_cloudrun.load_balancer.ip_address
    )

    # Set up comprehensive monitoring
    monitoring_stack = MonitoringStack(
        "monitoring-stack",
        config,
        encryption_keys.aws_kms_key_arn,
        encryption_keys.gcp_crypto_key_id
    )

    # Set up drift detection and compliance monitoring
    drift_detection = DriftDetection(
        "drift-detection",
        config,
        encryption_keys.aws_kms_key_arn
    )

    security_compliance = SecurityCompliance(
        "security-compliance",
        config
    )

    # Export important outputs
    pulumi.export("aws_vpc_id", aws_vpc.vpc.id)
    pulumi.export("gcp_vpc_name", gcp_vpc.vpc.name)
    pulumi.export("aws_cluster_name", aws_ecs.cluster.name)
    pulumi.export("aws_alb_dns", aws_ecs.alb.dns_name)
    pulumi.export("gcp_load_balancer_ip", gcp_cloudrun.load_balancer.ip_address)
    pulumi.export("primary_dns_endpoint", f"api.{config.project_name}-{config.environment}.com")
    pulumi.export("latency_optimized_endpoint", f"latency.{config.project_name}-{config.environment}.com")
    pulumi.export("weighted_endpoint", f"weighted.{config.project_name}-{config.environment}.com")

    # Export monitoring endpoints
    pulumi.export("aws_dashboard_names", [dash.dashboard_name for dash in monitoring_stack.aws_dashboards.values()])
    pulumi.export("gcp_dashboard_names", [dash.name for dash in monitoring_stack.gcp_dashboards.values()])

    # Export security and compliance
    pulumi.export("aws_config_recorder", drift_detection.aws_config["recorder"].name)
    pulumi.export("guardduty_detector_id", security_compliance.aws_security["guardduty"].id)

    # Export service endpoints for each cloud
    for service_name in config.microservices.keys():
        pulumi.export(f"aws_{service_name}_endpoint", f"aws-{service_name}.{config.project_name}-{config.environment}.com")
        pulumi.export(f"gcp_{service_name}_endpoint", f"gcp-{service_name}.{config.project_name}-{config.environment}.com")


if __name__ == "__main__":
    main()