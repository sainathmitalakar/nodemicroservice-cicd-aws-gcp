"""
Cross-cloud failover and routing components.
Implements health checks, DNS-based failover, and traffic management between AWS and GCP.
"""

from typing import Dict, Any, Optional, List
import pulumi
import pulumi_aws as aws
import pulumi_gcp as gcp
from config.settings import GlobalConfig, get_tags, get_labels


class CrossCloudFailover(pulumi.ComponentResource):
    """
    Cross-cloud failover implementation using Route 53 and Cloud DNS
    with health checks and automatic traffic routing.
    """

    def __init__(self, name: str, config: GlobalConfig,
                 aws_alb_dns: pulumi.Output[str], aws_alb_zone_id: pulumi.Output[str],
                 gcp_lb_ip: pulumi.Output[str], opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:shared:CrossCloudFailover", name, None, opts)

        self.config = config
        self.aws_alb_dns = aws_alb_dns
        self.aws_alb_zone_id = aws_alb_zone_id
        self.gcp_lb_ip = gcp_lb_ip
        self.tags = get_tags(config, {"Component": "Failover"})

        # Create hosted zone
        self.hosted_zone = self._create_hosted_zone()

        # Create health checks
        self.aws_health_check = self._create_aws_health_check()
        self.gcp_health_check = self._create_gcp_health_check()

        # Create Route 53 records with failover routing
        self.dns_records = self._create_failover_records()

        # Create CloudWatch alarms for health check monitoring
        self.cloudwatch_alarms = self._create_cloudwatch_alarms()

        # Register outputs
        self.register_outputs({
            "hosted_zone_id": self.hosted_zone.zone_id,
            "hosted_zone_name": self.hosted_zone.name,
            "aws_health_check_id": self.aws_health_check.id,
            "gcp_health_check_id": self.gcp_health_check.id,
            "primary_dns_record": f"api.{self.config.project_name}-{self.config.environment}.com"
        })

    def _create_hosted_zone(self) -> aws.route53.Zone:
        """Create Route 53 hosted zone for DNS management."""
        return aws.route53.Zone(
            f"{self.config.project_name}-{self.config.environment}-zone",
            name=f"{self.config.project_name}-{self.config.environment}.com",
            comment=f"Hosted zone for {self.config.project_name} {self.config.environment} multi-cloud setup",
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}.com"},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_aws_health_check(self) -> aws.route53.HealthCheck:
        """Create Route 53 health check for AWS ALB."""
        return aws.route53.HealthCheck(
            f"{self.config.project_name}-{self.config.environment}-aws-health-check",
            type="HTTPS",
            resource_path="/api-gateway/health",
            fqdn=self.aws_alb_dns,
            port=443,
            request_interval="30",  # Standard interval
            failure_threshold=self.config.failover_threshold,
            cloudwatch_logs=aws.route53.HealthCheckCloudwatchLogsArgs(
                enable=True,
                region=self.config.aws.region
            ),
            measure_latency=True,
            regions=["us-west-2", "us-east-1", "eu-west-1"],
            tags={**self.tags, "HealthCheckTarget": "AWS-ALB"},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_gcp_health_check(self) -> aws.route53.HealthCheck:
        """Create Route 53 health check for GCP Load Balancer."""
        return aws.route53.HealthCheck(
            f"{self.config.project_name}-{self.config.environment}-gcp-health-check",
            type="HTTPS",
            resource_path="/api-gateway/health",
            ip_address=self.gcp_lb_ip,
            port=443,
            request_interval="30",
            failure_threshold=self.config.failover_threshold,
            cloudwatch_logs=aws.route53.HealthCheckCloudwatchLogsArgs(
                enable=True,
                region=self.config.aws.region
            ),
            measure_latency=True,
            regions=["us-west-2", "us-east-1", "eu-west-1"],
            tags={**self.tags, "HealthCheckTarget": "GCP-LB"},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_failover_records(self) -> Dict[str, aws.route53.Record]:
        """Create DNS records with failover routing policy."""
        dns_records = {}

        # Primary record (AWS)
        dns_records["primary"] = aws.route53.Record(
            f"{self.config.project_name}-{self.config.environment}-primary-record",
            zone_id=self.hosted_zone.zone_id,
            name=f"api.{self.config.project_name}-{self.config.environment}.com",
            type="A",
            set_identifier="aws-primary",
            failover_routing_policies=[
                aws.route53.RecordFailoverRoutingPolicyArgs(
                    type="PRIMARY"
                )
            ],
            aliases=[
                aws.route53.RecordAliasArgs(
                    name=self.aws_alb_dns,
                    zone_id=self.aws_alb_zone_id,
                    evaluate_target_health=True
                )
            ],
            health_check_id=self.aws_health_check.id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Secondary record (GCP)
        dns_records["secondary"] = aws.route53.Record(
            f"{self.config.project_name}-{self.config.environment}-secondary-record",
            zone_id=self.hosted_zone.zone_id,
            name=f"api.{self.config.project_name}-{self.config.environment}.com",
            type="A",
            ttl=60,  # Low TTL for faster failover
            records=[self.gcp_lb_ip],
            set_identifier="gcp-secondary",
            failover_routing_policies=[
                aws.route53.RecordFailoverRoutingPolicyArgs(
                    type="SECONDARY"
                )
            ],
            health_check_id=self.gcp_health_check.id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create individual service records for direct access
        for service_name in self.config.microservices.keys():
            # AWS service record
            dns_records[f"aws-{service_name}"] = aws.route53.Record(
                f"{self.config.project_name}-{self.config.environment}-aws-{service_name}-record",
                zone_id=self.hosted_zone.zone_id,
                name=f"aws-{service_name}.{self.config.project_name}-{self.config.environment}.com",
                type="A",
                aliases=[
                    aws.route53.RecordAliasArgs(
                        name=self.aws_alb_dns,
                        zone_id=self.aws_alb_zone_id,
                        evaluate_target_health=True
                    )
                ],
                opts=pulumi.ResourceOptions(parent=self)
            )

            # GCP service record
            dns_records[f"gcp-{service_name}"] = aws.route53.Record(
                f"{self.config.project_name}-{self.config.environment}-gcp-{service_name}-record",
                zone_id=self.hosted_zone.zone_id,
                name=f"gcp-{service_name}.{self.config.project_name}-{self.config.environment}.com",
                type="A",
                ttl=300,
                records=[self.gcp_lb_ip],
                opts=pulumi.ResourceOptions(parent=self)
            )

        return dns_records

    def _create_cloudwatch_alarms(self) -> Dict[str, aws.cloudwatch.MetricAlarm]:
        """Create CloudWatch alarms for health check monitoring."""
        alarms = {}

        # AWS health check alarm
        alarms["aws-health"] = aws.cloudwatch.MetricAlarm(
            f"{self.config.project_name}-{self.config.environment}-aws-health-alarm",
            alarm_name=f"{self.config.project_name}-{self.config.environment}-aws-health-check-alarm",
            comparison_operator="LessThanThreshold",
            evaluation_periods=2,
            metric_name="HealthCheckStatus",
            namespace="AWS/Route53",
            period=60,
            statistic="Minimum",
            threshold=1,
            alarm_description="AWS health check is failing",
            alarm_actions=[self._create_sns_topic().arn],
            ok_actions=[self._create_sns_topic().arn],
            dimensions={
                "HealthCheckId": self.aws_health_check.id
            },
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # GCP health check alarm
        alarms["gcp-health"] = aws.cloudwatch.MetricAlarm(
            f"{self.config.project_name}-{self.config.environment}-gcp-health-alarm",
            alarm_name=f"{self.config.project_name}-{self.config.environment}-gcp-health-check-alarm",
            comparison_operator="LessThanThreshold",
            evaluation_periods=2,
            metric_name="HealthCheckStatus",
            namespace="AWS/Route53",
            period=60,
            statistic="Minimum",
            threshold=1,
            alarm_description="GCP health check is failing",
            alarm_actions=[self._create_sns_topic().arn],
            ok_actions=[self._create_sns_topic().arn],
            dimensions={
                "HealthCheckId": self.gcp_health_check.id
            },
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return alarms

    def _create_sns_topic(self) -> aws.sns.Topic:
        """Create SNS topic for health check alerts."""
        topic = aws.sns.Topic(
            f"{self.config.project_name}-{self.config.environment}-health-alerts",
            name=f"{self.config.project_name}-{self.config.environment}-health-alerts",
            display_name="Health Check Alerts",
            kms_master_key_id="alias/aws/sns",  # Use default AWS managed key
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create subscription (replace with actual email)
        aws.sns.TopicSubscription(
            f"{self.config.project_name}-{self.config.environment}-health-email-subscription",
            topic_arn=topic.arn,
            protocol="email",
            endpoint="alerts@example.com",  # Replace with actual email
            opts=pulumi.ResourceOptions(parent=self)
        )

        return topic


class GlobalTrafficManager(pulumi.ComponentResource):
    """
    Global traffic management with geolocation-based routing
    and performance-based load balancing between AWS and GCP.
    """

    def __init__(self, name: str, config: GlobalConfig, hosted_zone_id: pulumi.Output[str],
                 aws_alb_dns: pulumi.Output[str], aws_alb_zone_id: pulumi.Output[str],
                 gcp_lb_ip: pulumi.Output[str], opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:shared:GlobalTrafficManager", name, None, opts)

        self.config = config
        self.hosted_zone_id = hosted_zone_id
        self.aws_alb_dns = aws_alb_dns
        self.aws_alb_zone_id = aws_alb_zone_id
        self.gcp_lb_ip = gcp_lb_ip
        self.tags = get_tags(config, {"Component": "TrafficManager"})

        # Create latency-based routing records
        self.latency_records = self._create_latency_based_routing()

        # Create weighted routing for A/B testing
        self.weighted_records = self._create_weighted_routing()

        # Register outputs
        self.register_outputs({
            "latency_optimized_endpoint": f"latency.{self.config.project_name}-{self.config.environment}.com",
            "weighted_endpoint": f"weighted.{self.config.project_name}-{self.config.environment}.com"
        })

    def _create_latency_based_routing(self) -> Dict[str, aws.route53.Record]:
        """Create latency-based routing records for optimal performance."""
        latency_records = {}

        # AWS latency record
        latency_records["aws"] = aws.route53.Record(
            f"{self.config.project_name}-{self.config.environment}-aws-latency",
            zone_id=self.hosted_zone_id,
            name=f"latency.{self.config.project_name}-{self.config.environment}.com",
            type="A",
            set_identifier="aws-us-west-2",
            latency_routing_policies=[
                aws.route53.RecordLatencyRoutingPolicyArgs(
                    region=self.config.aws.region
                )
            ],
            aliases=[
                aws.route53.RecordAliasArgs(
                    name=self.aws_alb_dns,
                    zone_id=self.aws_alb_zone_id,
                    evaluate_target_health=True
                )
            ],
            opts=pulumi.ResourceOptions(parent=self)
        )

        # GCP latency record
        latency_records["gcp"] = aws.route53.Record(
            f"{self.config.project_name}-{self.config.environment}-gcp-latency",
            zone_id=self.hosted_zone_id,
            name=f"latency.{self.config.project_name}-{self.config.environment}.com",
            type="A",
            ttl=60,
            records=[self.gcp_lb_ip],
            set_identifier="gcp-us-central1",
            latency_routing_policies=[
                aws.route53.RecordLatencyRoutingPolicyArgs(
                    region="us-central1"  # Approximate GCP region for latency routing
                )
            ],
            opts=pulumi.ResourceOptions(parent=self)
        )

        return latency_records

    def _create_weighted_routing(self) -> Dict[str, aws.route53.Record]:
        """Create weighted routing for A/B testing and gradual migration."""
        weighted_records = {}

        # AWS weighted record (70% traffic)
        weighted_records["aws"] = aws.route53.Record(
            f"{self.config.project_name}-{self.config.environment}-aws-weighted",
            zone_id=self.hosted_zone_id,
            name=f"weighted.{self.config.project_name}-{self.config.environment}.com",
            type="A",
            set_identifier="aws-70percent",
            weighted_routing_policies=[
                aws.route53.RecordWeightedRoutingPolicyArgs(
                    weight=70
                )
            ],
            aliases=[
                aws.route53.RecordAliasArgs(
                    name=self.aws_alb_dns,
                    zone_id=self.aws_alb_zone_id,
                    evaluate_target_health=True
                )
            ],
            opts=pulumi.ResourceOptions(parent=self)
        )

        # GCP weighted record (30% traffic)
        weighted_records["gcp"] = aws.route53.Record(
            f"{self.config.project_name}-{self.config.environment}-gcp-weighted",
            zone_id=self.hosted_zone_id,
            name=f"weighted.{self.config.project_name}-{self.config.environment}.com",
            type="A",
            ttl=60,
            records=[self.gcp_lb_ip],
            set_identifier="gcp-30percent",
            weighted_routing_policies=[
                aws.route53.RecordWeightedRoutingPolicyArgs(
                    weight=30
                )
            ],
            opts=pulumi.ResourceOptions(parent=self)
        )

        return weighted_records