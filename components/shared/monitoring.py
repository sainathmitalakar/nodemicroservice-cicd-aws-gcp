"""
Cross-cloud monitoring and observability components.
Implements comprehensive monitoring, logging, and alerting across AWS and GCP.
"""

from typing import Dict, Any, Optional, List
import pulumi
import pulumi_aws as aws
import pulumi_gcp as gcp
import json
from config.settings import GlobalConfig, get_tags, get_labels


class MonitoringStack(pulumi.ComponentResource):
    """
    Comprehensive monitoring stack with metrics, logs, and alerts
    across AWS CloudWatch and GCP Cloud Operations.
    """

    def __init__(self, name: str, config: GlobalConfig, kms_key_arn: pulumi.Output[str],
                 crypto_key_id: pulumi.Output[str], opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:shared:MonitoringStack", name, None, opts)

        self.config = config
        self.kms_key_arn = kms_key_arn
        self.crypto_key_id = crypto_key_id
        self.tags = get_tags(config, {"Component": "Monitoring"})
        self.labels = get_labels(config, {"component": "monitoring"})

        # AWS Monitoring
        self.aws_dashboards = self._create_aws_dashboards()
        self.aws_log_groups = self._create_aws_log_groups()
        self.aws_metric_filters = self._create_aws_metric_filters()
        self.aws_alarms = self._create_aws_alarms()

        # GCP Monitoring
        self.gcp_dashboards = self._create_gcp_dashboards()
        self.gcp_log_sinks = self._create_gcp_log_sinks()
        self.gcp_alert_policies = self._create_gcp_alert_policies()

        # Cross-cloud monitoring
        self.cross_cloud_metrics = self._create_cross_cloud_metrics()

        # Register outputs
        self.register_outputs({
            "aws_dashboard_urls": {name: dash.dashboard_arn for name, dash in self.aws_dashboards.items()},
            "gcp_dashboard_names": {name: dash.name for name, dash in self.gcp_dashboards.items()},
            "aws_log_group_names": [lg.name for lg in self.aws_log_groups.values()],
            "gcp_log_sink_names": [sink.name for sink in self.gcp_log_sinks.values()]
        })

    def _create_aws_dashboards(self) -> Dict[str, aws.cloudwatch.Dashboard]:
        """Create CloudWatch dashboards for AWS infrastructure monitoring."""
        dashboards = {}

        # Main infrastructure dashboard
        main_dashboard_body = {
            "widgets": [
                {
                    "type": "metric",
                    "properties": {
                        "metrics": [
                            ["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", f"{self.config.project_name}-{self.config.environment}-alb"],
                            [".", "RequestCount", ".", "."],
                            [".", "HTTPCode_Target_2XX_Count", ".", "."],
                            [".", "HTTPCode_Target_4XX_Count", ".", "."],
                            [".", "HTTPCode_Target_5XX_Count", ".", "."]
                        ],
                        "period": 300,
                        "stat": "Average",
                        "region": self.config.aws.region,
                        "title": "Load Balancer Metrics"
                    }
                },
                {
                    "type": "metric",
                    "properties": {
                        "metrics": [
                            ["AWS/ECS", "CPUUtilization", "ServiceName", f"{self.config.project_name}-{self.config.environment}-api-gateway", "ClusterName", f"{self.config.project_name}-{self.config.environment}-cluster"],
                            [".", "MemoryUtilization", ".", ".", ".", "."]
                        ],
                        "period": 300,
                        "stat": "Average",
                        "region": self.config.aws.region,
                        "title": "ECS Service Metrics"
                    }
                },
                {
                    "type": "log",
                    "properties": {
                        "query": f"SOURCE '/ecs/{self.config.project_name}-{self.config.environment}-api-gateway' | fields @timestamp, @message\n| filter @message like /ERROR/\n| sort @timestamp desc\n| limit 20",
                        "region": self.config.aws.region,
                        "title": "Recent Errors"
                    }
                }
            ]
        }

        dashboards["main"] = aws.cloudwatch.Dashboard(
            f"{self.config.project_name}-{self.config.environment}-main-dashboard",
            dashboard_name=f"{self.config.project_name}-{self.config.environment}-main",
            dashboard_body=pulumi.Output.from_input(main_dashboard_body).apply(
                lambda db: json.dumps(db)
            ),
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Service-specific dashboards
        for service_name in self.config.microservices.keys():
            service_dashboard_body = {
                "widgets": [
                    {
                        "type": "metric",
                        "properties": {
                            "metrics": [
                                ["AWS/ECS", "CPUUtilization", "ServiceName", f"{self.config.project_name}-{self.config.environment}-{service_name}", "ClusterName", f"{self.config.project_name}-{self.config.environment}-cluster"],
                                [".", "MemoryUtilization", ".", ".", ".", "."],
                                [".", "TaskCount", ".", ".", ".", "."]
                            ],
                            "period": 300,
                            "stat": "Average",
                            "region": self.config.aws.region,
                            "title": f"{service_name} Resource Utilization"
                        }
                    },
                    {
                        "type": "log",
                        "properties": {
                            "query": f"SOURCE '/ecs/{self.config.project_name}-{self.config.environment}-{service_name}' | fields @timestamp, @message\n| sort @timestamp desc\n| limit 50",
                            "region": self.config.aws.region,
                            "title": f"{service_name} Logs"
                        }
                    }
                ]
            }

            dashboards[service_name] = aws.cloudwatch.Dashboard(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-dashboard",
                dashboard_name=f"{self.config.project_name}-{self.config.environment}-{service_name}",
                dashboard_body=pulumi.Output.from_input(service_dashboard_body).apply(
                    lambda db: json.dumps(db)
                ),
                opts=pulumi.ResourceOptions(parent=self)
            )

        return dashboards

    def _create_aws_log_groups(self) -> Dict[str, aws.cloudwatch.LogGroup]:
        """Create centralized log groups for AWS monitoring."""
        log_groups = {}

        # Application logs
        log_groups["application"] = aws.cloudwatch.LogGroup(
            f"{self.config.project_name}-{self.config.environment}-application-logs",
            name=f"/aws/application/{self.config.project_name}-{self.config.environment}",
            retention_in_days=30,
            kms_key_id=self.kms_key_arn,
            tags={**self.tags, "LogType": "Application"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Infrastructure logs
        log_groups["infrastructure"] = aws.cloudwatch.LogGroup(
            f"{self.config.project_name}-{self.config.environment}-infrastructure-logs",
            name=f"/aws/infrastructure/{self.config.project_name}-{self.config.environment}",
            retention_in_days=30,
            kms_key_id=self.kms_key_arn,
            tags={**self.tags, "LogType": "Infrastructure"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Security logs
        log_groups["security"] = aws.cloudwatch.LogGroup(
            f"{self.config.project_name}-{self.config.environment}-security-logs",
            name=f"/aws/security/{self.config.project_name}-{self.config.environment}",
            retention_in_days=90,  # Longer retention for security logs
            kms_key_id=self.kms_key_arn,
            tags={**self.tags, "LogType": "Security"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        return log_groups

    def _create_aws_metric_filters(self) -> Dict[str, aws.cloudwatch.LogMetricFilter]:
        """Create metric filters to extract metrics from logs."""
        metric_filters = {}

        # Error rate metric filter
        for service_name in self.config.microservices.keys():
            metric_filters[f"{service_name}-errors"] = aws.cloudwatch.LogMetricFilter(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-error-filter",
                log_group_name=f"/ecs/{self.config.project_name}-{self.config.environment}-{service_name}",
                filter_pattern="[timestamp, request_id, level=\"ERROR\", ...]",
                metric_transformations=[
                    aws.cloudwatch.LogMetricFilterMetricTransformationArgs(
                        name=f"{self.config.project_name}-{self.config.environment}-{service_name}-errors",
                        namespace="Custom/Application",
                        value="1",
                        default_value="0"
                    )
                ],
                opts=pulumi.ResourceOptions(parent=self)
            )

        # Response time metric filter
        metric_filters["response-time"] = aws.cloudwatch.LogMetricFilter(
            f"{self.config.project_name}-{self.config.environment}-response-time-filter",
            log_group_name=f"/ecs/{self.config.project_name}-{self.config.environment}-api-gateway",
            filter_pattern="[timestamp, request_id, level, method, path, status_code, response_time]",
            metric_transformations=[
                aws.cloudwatch.LogMetricFilterMetricTransformationArgs(
                    name=f"{self.config.project_name}-{self.config.environment}-response-time",
                    namespace="Custom/Application",
                    value="$response_time",
                    default_value="0"
                )
            ],
            opts=pulumi.ResourceOptions(parent=self)
        )

        return metric_filters

    def _create_aws_alarms(self) -> Dict[str, aws.cloudwatch.MetricAlarm]:
        """Create CloudWatch alarms for critical metrics."""
        alarms = {}

        # Create SNS topic for alarms
        alarm_topic = aws.sns.Topic(
            f"{self.config.project_name}-{self.config.environment}-alarms",
            name=f"{self.config.project_name}-{self.config.environment}-alarms",
            kms_master_key_id=self.kms_key_arn,
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # High error rate alarm
        alarms["high-error-rate"] = aws.cloudwatch.MetricAlarm(
            f"{self.config.project_name}-{self.config.environment}-high-error-rate",
            alarm_name=f"{self.config.project_name}-{self.config.environment}-high-error-rate",
            comparison_operator="GreaterThanThreshold",
            evaluation_periods=2,
            metric_name="HTTPCode_Target_5XX_Count",
            namespace="AWS/ApplicationELB",
            period=300,
            statistic="Sum",
            threshold=10,
            alarm_description="High 5XX error rate detected",
            alarm_actions=[alarm_topic.arn],
            ok_actions=[alarm_topic.arn],
            dimensions={
                "LoadBalancer": f"app/{self.config.project_name}-{self.config.environment}-alb"
            },
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # High CPU utilization alarm
        for service_name in self.config.microservices.keys():
            alarms[f"{service_name}-high-cpu"] = aws.cloudwatch.MetricAlarm(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-high-cpu",
                alarm_name=f"{self.config.project_name}-{self.config.environment}-{service_name}-high-cpu",
                comparison_operator="GreaterThanThreshold",
                evaluation_periods=3,
                metric_name="CPUUtilization",
                namespace="AWS/ECS",
                period=300,
                statistic="Average",
                threshold=80,
                alarm_description=f"High CPU utilization for {service_name}",
                alarm_actions=[alarm_topic.arn],
                ok_actions=[alarm_topic.arn],
                dimensions={
                    "ServiceName": f"{self.config.project_name}-{self.config.environment}-{service_name}",
                    "ClusterName": f"{self.config.project_name}-{self.config.environment}-cluster"
                },
                tags={**self.tags, "Service": service_name},
                opts=pulumi.ResourceOptions(parent=self)
            )

        return alarms

    def _create_gcp_dashboards(self) -> Dict[str, gcp.monitoring.Dashboard]:
        """Create Cloud Monitoring dashboards for GCP infrastructure."""
        dashboards = {}

        # Main infrastructure dashboard
        main_dashboard_config = {
            "displayName": f"{self.config.project_name}-{self.config.environment}-main",
            "mosaicLayout": {
                "tiles": [
                    {
                        "width": 6,
                        "height": 4,
                        "widget": {
                            "title": "Cloud Run Request Count",
                            "xyChart": {
                                "dataSets": [
                                    {
                                        "timeSeriesQuery": {
                                            "timeSeriesFilter": {
                                                "filter": f'resource.type="cloud_run_revision" resource.label.service_name=~"{self.config.project_name}-{self.config.environment}-.*"',
                                                "aggregation": {
                                                    "alignmentPeriod": "300s",
                                                    "perSeriesAligner": "ALIGN_RATE"
                                                }
                                            }
                                        },
                                        "plotType": "LINE"
                                    }
                                ]
                            }
                        }
                    },
                    {
                        "width": 6,
                        "height": 4,
                        "yPos": 4,
                        "widget": {
                            "title": "Cloud Run Memory Utilization",
                            "xyChart": {
                                "dataSets": [
                                    {
                                        "timeSeriesQuery": {
                                            "timeSeriesFilter": {
                                                "filter": f'resource.type="cloud_run_revision" resource.label.service_name=~"{self.config.project_name}-{self.config.environment}-.*" metric.type="run.googleapis.com/container/memory/utilizations"',
                                                "aggregation": {
                                                    "alignmentPeriod": "300s",
                                                    "perSeriesAligner": "ALIGN_MEAN"
                                                }
                                            }
                                        },
                                        "plotType": "LINE"
                                    }
                                ]
                            }
                        }
                    }
                ]
            }
        }

        dashboards["main"] = gcp.monitoring.Dashboard(
            f"{self.config.project_name}-{self.config.environment}-main-gcp-dashboard",
            dashboard_json=pulumi.Output.from_input(main_dashboard_config).apply(
                lambda config: json.dumps(config)
            ),
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return dashboards

    def _create_gcp_log_sinks(self) -> Dict[str, gcp.logging.ProjectSink]:
        """Create log sinks for centralized logging in GCP."""
        log_sinks = {}

        # Create BigQuery dataset for log storage
        dataset = gcp.bigquery.Dataset(
            f"{self.config.project_name}_{self.config.environment}_logs",
            dataset_id=f"{self.config.project_name}_{self.config.environment}_logs",
            description="Dataset for application logs",
            location="US",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Application logs sink
        log_sinks["application"] = gcp.logging.ProjectSink(
            f"{self.config.project_name}-{self.config.environment}-app-log-sink",
            name=f"{self.config.project_name}-{self.config.environment}-app-logs",
            destination=pulumi.Output.concat("bigquery.googleapis.com/projects/", self.config.gcp.project_id, "/datasets/", dataset.dataset_id),
            filter=f'resource.type="cloud_run_revision" resource.labels.service_name=~"{self.config.project_name}-{self.config.environment}-.*"',
            unique_writer_identity=True,
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Error logs sink
        log_sinks["errors"] = gcp.logging.ProjectSink(
            f"{self.config.project_name}-{self.config.environment}-error-log-sink",
            name=f"{self.config.project_name}-{self.config.environment}-error-logs",
            destination=pulumi.Output.concat("bigquery.googleapis.com/projects/", self.config.gcp.project_id, "/datasets/", dataset.dataset_id),
            filter=f'resource.type="cloud_run_revision" resource.labels.service_name=~"{self.config.project_name}-{self.config.environment}-.*" severity>=ERROR',
            unique_writer_identity=True,
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return log_sinks

    def _create_gcp_alert_policies(self) -> Dict[str, gcp.monitoring.AlertPolicy]:
        """Create alert policies for GCP monitoring."""
        alert_policies = {}

        # Create notification channel
        notification_channel = gcp.monitoring.NotificationChannel(
            f"{self.config.project_name}-{self.config.environment}-email-channel",
            display_name="Email Notifications",
            type="email",
            labels={
                "email_address": "alerts@example.com"  # Replace with actual email
            },
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # High error rate alert
        alert_policies["high-error-rate"] = gcp.monitoring.AlertPolicy(
            f"{self.config.project_name}-{self.config.environment}-gcp-high-error-rate",
            display_name="High Error Rate",
            documentation=gcp.monitoring.AlertPolicyDocumentationArgs(
                content="High error rate detected in Cloud Run services",
                mime_type="text/markdown"
            ),
            conditions=[
                gcp.monitoring.AlertPolicyConditionArgs(
                    display_name="High 4xx/5xx error rate",
                    condition_threshold=gcp.monitoring.AlertPolicyConditionConditionThresholdArgs(
                        filter=f'resource.type="cloud_run_revision" resource.label.service_name=~"{self.config.project_name}-{self.config.environment}-.*" metric.type="run.googleapis.com/request_count"',
                        comparison="COMPARISON_GREATER_THAN",
                        threshold_value=10,
                        duration="300s",
                        aggregations=[
                            gcp.monitoring.AlertPolicyConditionConditionThresholdAggregationArgs(
                                alignment_period="300s",
                                per_series_aligner="ALIGN_RATE",
                                cross_series_reducer="REDUCE_SUM"
                            )
                        ]
                    )
                )
            ],
            notification_channels=[notification_channel.id],
            alert_strategy=gcp.monitoring.AlertPolicyAlertStrategyArgs(
                auto_close="1800s"
            ),
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # High memory utilization alert
        alert_policies["high-memory"] = gcp.monitoring.AlertPolicy(
            f"{self.config.project_name}-{self.config.environment}-gcp-high-memory",
            display_name="High Memory Utilization",
            documentation=gcp.monitoring.AlertPolicyDocumentationArgs(
                content="High memory utilization detected in Cloud Run services",
                mime_type="text/markdown"
            ),
            conditions=[
                gcp.monitoring.AlertPolicyConditionArgs(
                    display_name="Memory utilization > 80%",
                    condition_threshold=gcp.monitoring.AlertPolicyConditionConditionThresholdArgs(
                        filter=f'resource.type="cloud_run_revision" resource.label.service_name=~"{self.config.project_name}-{self.config.environment}-.*" metric.type="run.googleapis.com/container/memory/utilizations"',
                        comparison="COMPARISON_GREATER_THAN",
                        threshold_value=0.8,
                        duration="300s",
                        aggregations=[
                            gcp.monitoring.AlertPolicyConditionConditionThresholdAggregationArgs(
                                alignment_period="300s",
                                per_series_aligner="ALIGN_MEAN",
                                cross_series_reducer="REDUCE_MEAN"
                            )
                        ]
                    )
                )
            ],
            notification_channels=[notification_channel.id],
            alert_strategy=gcp.monitoring.AlertPolicyAlertStrategyArgs(
                auto_close="1800s"
            ),
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return alert_policies

    def _create_cross_cloud_metrics(self) -> Dict[str, Any]:
        """Create custom metrics for cross-cloud monitoring."""
        cross_cloud_metrics = {}

        # Create CloudWatch custom metric for GCP service health
        # This would typically be populated by a Lambda function or external monitoring service
        cross_cloud_metrics["gcp_service_health"] = aws.cloudwatch.MetricAlarm(
            f"{self.config.project_name}-{self.config.environment}-gcp-service-health",
            alarm_name=f"{self.config.project_name}-{self.config.environment}-gcp-service-health",
            comparison_operator="LessThanThreshold",
            evaluation_periods=2,
            metric_name="ServiceHealth",
            namespace="Custom/CrossCloud",
            period=300,
            statistic="Average",
            threshold=1,
            alarm_description="GCP services are unhealthy",
            dimensions={
                "Cloud": "GCP",
                "Environment": self.config.environment
            },
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return cross_cloud_metrics