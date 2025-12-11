"""
Drift detection and compliance monitoring components.
Implements automated compliance checks and drift detection across AWS and GCP.
"""

from typing import Dict, Any, Optional, List
import pulumi
import pulumi_aws as aws
import pulumi_gcp as gcp
import json
from config.settings import GlobalConfig, get_tags, get_labels


class DriftDetection(pulumi.ComponentResource):
    """
    Automated drift detection using AWS Config and GCP Security Command Center.
    Monitors infrastructure changes and compliance violations.
    """

    def __init__(self, name: str, config: GlobalConfig, kms_key_arn: pulumi.Output[str],
                 opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:shared:DriftDetection", name, None, opts)

        self.config = config
        self.kms_key_arn = kms_key_arn
        self.tags = get_tags(config, {"Component": "DriftDetection"})

        # AWS Config for drift detection
        self.aws_config = self._create_aws_config()

        # GCP Security Command Center
        self.gcp_security = self._create_gcp_security_config()

        # Custom drift detection Lambda
        self.drift_detection_lambda = self._create_drift_detection_lambda()

        # Compliance monitoring
        self.compliance_monitors = self._create_compliance_monitors()

        # Register outputs
        self.register_outputs({
            "aws_config_recorder": self.aws_config["recorder"].name,
            "aws_config_bucket": self.aws_config["bucket"].bucket,
            "drift_detection_lambda_arn": self.drift_detection_lambda.arn
        })

    def _create_aws_config(self) -> Dict[str, Any]:
        """Create AWS Config for compliance and drift monitoring."""

        # Create S3 bucket for Config
        config_bucket = aws.s3.Bucket(
            f"{self.config.project_name}-{self.config.environment}-config-bucket",
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Configure bucket policy for AWS Config
        aws.s3.BucketPolicy(
            f"{self.config.project_name}-{self.config.environment}-config-bucket-policy",
            bucket=config_bucket.id,
            policy=config_bucket.id.apply(lambda bucket_id: json.dumps({
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Sid": "AWSConfigBucketPermissionsCheck",
                        "Effect": "Allow",
                        "Principal": {
                            "Service": "config.amazonaws.com"
                        },
                        "Action": "s3:GetBucketAcl",
                        "Resource": f"arn:aws:s3:::{bucket_id}"
                    },
                    {
                        "Sid": "AWSConfigBucketExistenceCheck",
                        "Effect": "Allow",
                        "Principal": {
                            "Service": "config.amazonaws.com"
                        },
                        "Action": "s3:ListBucket",
                        "Resource": f"arn:aws:s3:::{bucket_id}"
                    },
                    {
                        "Sid": "AWSConfigBucketDelivery",
                        "Effect": "Allow",
                        "Principal": {
                            "Service": "config.amazonaws.com"
                        },
                        "Action": "s3:PutObject",
                        "Resource": f"arn:aws:s3:::{bucket_id}/*",
                        "Condition": {
                            "StringEquals": {
                                "s3:x-amz-acl": "bucket-owner-full-control"
                            }
                        }
                    }
                ]
            })),
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create IAM role for AWS Config
        config_role = aws.iam.Role(
            f"{self.config.project_name}-{self.config.environment}-config-role",
            assume_role_policy=json.dumps({
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Action": "sts:AssumeRole",
                        "Principal": {
                            "Service": "config.amazonaws.com"
                        },
                        "Effect": "Allow"
                    }
                ]
            }),
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        aws.iam.RolePolicyAttachment(
            f"{self.config.project_name}-{self.config.environment}-config-role-policy",
            role=config_role.name,
            policy_arn="arn:aws:iam::aws:policy/service-role/ConfigRole",
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create delivery channel
        delivery_channel = aws.cfg.DeliveryChannel(
            f"{self.config.project_name}-{self.config.environment}-config-delivery-channel",
            s3_bucket_name=config_bucket.bucket,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create configuration recorder
        configuration_recorder = aws.cfg.ConfigurationRecorder(
            f"{self.config.project_name}-{self.config.environment}-config-recorder",
            role_arn=config_role.arn,
            recording_group=aws.cfg.ConfigurationRecorderRecordingGroupArgs(
                all_supported=True,
                include_global_resource_types=True
            ),
            opts=pulumi.ResourceOptions(parent=self, depends_on=[delivery_channel])
        )

        # Create Config rules
        config_rules = self._create_config_rules()

        return {
            "bucket": config_bucket,
            "role": config_role,
            "delivery_channel": delivery_channel,
            "recorder": configuration_recorder,
            "rules": config_rules
        }

    def _create_config_rules(self) -> List[aws.cfg.ConfigRule]:
        """Create AWS Config rules for compliance monitoring."""
        rules = []

        # Required tags rule
        rules.append(aws.cfg.ConfigRule(
            f"{self.config.project_name}-{self.config.environment}-required-tags",
            source=aws.cfg.ConfigRuleSourceArgs(
                owner="AWS",
                source_identifier="REQUIRED_TAGS"
            ),
            input_parameters=json.dumps({
                "tag1Key": "Environment",
                "tag2Key": "Project",
                "tag3Key": "ManagedBy"
            }),
            opts=pulumi.ResourceOptions(parent=self)
        ))

        # S3 bucket encryption rule
        rules.append(aws.cfg.ConfigRule(
            f"{self.config.project_name}-{self.config.environment}-s3-bucket-encryption",
            source=aws.cfg.ConfigRuleSourceArgs(
                owner="AWS",
                source_identifier="S3_BUCKET_SERVER_SIDE_ENCRYPTION_ENABLED"
            ),
            opts=pulumi.ResourceOptions(parent=self)
        ))

        # ECS task definition encryption rule
        rules.append(aws.cfg.ConfigRule(
            f"{self.config.project_name}-{self.config.environment}-ecs-encryption",
            source=aws.cfg.ConfigRuleSourceArgs(
                owner="AWS",
                source_identifier="ECS_TASK_DEFINITION_LOG_CONFIGURATION"
            ),
            opts=pulumi.ResourceOptions(parent=self)
        ))

        # VPC security group rules
        rules.append(aws.cfg.ConfigRule(
            f"{self.config.project_name}-{self.config.environment}-sg-ssh-restricted",
            source=aws.cfg.ConfigRuleSourceArgs(
                owner="AWS",
                source_identifier="INCOMING_SSH_DISABLED"
            ),
            opts=pulumi.ResourceOptions(parent=self)
        ))

        return rules

    def _create_gcp_security_config(self) -> Dict[str, Any]:
        """Create GCP Security Command Center configuration."""

        # Enable Security Command Center API (requires organization-level permissions)
        # This is typically done at the organization level

        # Create custom security findings
        security_config = {}

        # Create Cloud Asset Inventory export
        asset_feed = gcp.cloudasset.OrganizationFeed(
            f"{self.config.project_name}-{self.config.environment}-asset-feed",
            billing_project=self.config.gcp.project_id,
            org_id="your-org-id",  # Replace with actual org ID
            feed_id=f"{self.config.project_name}-{self.config.environment}-feed",
            asset_types=[
                "compute.googleapis.com/Instance",
                "storage.googleapis.com/Bucket",
                "container.googleapis.com/Cluster",
                "run.googleapis.com/Service"
            ],
            content_type="RESOURCE",
            feed_output_config=gcp.cloudasset.OrganizationFeedFeedOutputConfigArgs(
                pubsub_destination=gcp.cloudasset.OrganizationFeedFeedOutputConfigPubsubDestinationArgs(
                    topic=self._create_asset_monitoring_topic().id
                )
            ),
            opts=pulumi.ResourceOptions(parent=self)
        )

        security_config["asset_feed"] = asset_feed

        return security_config

    def _create_asset_monitoring_topic(self) -> gcp.pubsub.Topic:
        """Create Pub/Sub topic for asset monitoring."""
        return gcp.pubsub.Topic(
            f"{self.config.project_name}-{self.config.environment}-asset-monitoring",
            name=f"{self.config.project_name}-{self.config.environment}-asset-monitoring",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_drift_detection_lambda(self) -> aws.lambda_.Function:
        """Create Lambda function for custom drift detection."""

        # Create IAM role for Lambda
        lambda_role = aws.iam.Role(
            f"{self.config.project_name}-{self.config.environment}-drift-detection-role",
            assume_role_policy=json.dumps({
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Action": "sts:AssumeRole",
                        "Principal": {
                            "Service": "lambda.amazonaws.com"
                        },
                        "Effect": "Allow"
                    }
                ]
            }),
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Attach policies
        aws.iam.RolePolicyAttachment(
            f"{self.config.project_name}-{self.config.environment}-lambda-basic-execution",
            role=lambda_role.name,
            policy_arn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Custom policy for drift detection
        drift_policy = aws.iam.Policy(
            f"{self.config.project_name}-{self.config.environment}-drift-detection-policy",
            policy=json.dumps({
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": [
                            "config:GetComplianceDetailsByConfigRule",
                            "config:GetComplianceDetailsByResource",
                            "config:DescribeConfigRules",
                            "config:DescribeConfigurationRecorders",
                            "ecs:DescribeServices",
                            "ecs:DescribeClusters",
                            "ecs:DescribeTaskDefinition",
                            "ec2:DescribeInstances",
                            "ec2:DescribeVpcs",
                            "ec2:DescribeSubnets",
                            "ec2:DescribeSecurityGroups",
                            "sns:Publish",
                            "cloudwatch:PutMetricData"
                        ],
                        "Resource": "*"
                    }
                ]
            }),
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        aws.iam.RolePolicyAttachment(
            f"{self.config.project_name}-{self.config.environment}-drift-policy-attachment",
            role=lambda_role.name,
            policy_arn=drift_policy.arn,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create Lambda function
        lambda_code = """
import json
import boto3
import logging
from datetime import datetime

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    '''
    Drift detection Lambda function
    Compares current infrastructure state with expected configuration
    '''

    config_client = boto3.client('config')
    cloudwatch = boto3.client('cloudwatch')
    sns = boto3.client('sns')

    try:
        # Get compliance details
        compliance_response = config_client.get_compliance_details_by_resource(
            ResourceType='AWS::ECS::Service',
            ComplianceTypes=['COMPLIANT', 'NON_COMPLIANT']
        )

        non_compliant_resources = [
            resource for resource in compliance_response['EvaluationResults']
            if resource['ComplianceType'] == 'NON_COMPLIANT'
        ]

        # Put metric data
        cloudwatch.put_metric_data(
            Namespace='Custom/Compliance',
            MetricData=[
                {
                    'MetricName': 'NonCompliantResources',
                    'Value': len(non_compliant_resources),
                    'Unit': 'Count',
                    'Timestamp': datetime.utcnow(),
                    'Dimensions': [
                        {
                            'Name': 'Environment',
                            'Value': event.get('environment', 'unknown')
                        }
                    ]
                }
            ]
        )

        # Send alert if non-compliant resources found
        if non_compliant_resources:
            message = f"Drift detected: {len(non_compliant_resources)} non-compliant resources found"

            for resource in non_compliant_resources[:5]:  # Limit to first 5
                message += f"\\n- {resource['EvaluationResultIdentifier']['EvaluationResultQualifier']['ResourceId']}"

            sns.publish(
                TopicArn=event.get('sns_topic_arn'),
                Subject='Infrastructure Drift Detected',
                Message=message
            )

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': f'Drift detection complete. Found {len(non_compliant_resources)} non-compliant resources.',
                'non_compliant_count': len(non_compliant_resources)
            })
        }

    except Exception as e:
        logger.error(f"Error in drift detection: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }
"""

        # Create Lambda function
        lambda_function = aws.lambda_.Function(
            f"{self.config.project_name}-{self.config.environment}-drift-detection",
            code=aws.lambda_.FunctionCodeArgs(
                zip_file=lambda_code
            ),
            handler="index.lambda_handler",
            runtime="python3.9",
            role=lambda_role.arn,
            timeout=300,
            environment=aws.lambda_.FunctionEnvironmentArgs(
                variables={
                    "ENVIRONMENT": self.config.environment,
                    "PROJECT_NAME": self.config.project_name
                }
            ),
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create EventBridge rule to trigger Lambda
        aws.cloudwatch.EventRule(
            f"{self.config.project_name}-{self.config.environment}-drift-detection-schedule",
            description="Trigger drift detection Lambda",
            schedule_expression="rate(6 hours)",  # Run every 6 hours
            opts=pulumi.ResourceOptions(parent=self)
        )

        return lambda_function

    def _create_compliance_monitors(self) -> Dict[str, Any]:
        """Create compliance monitoring dashboards and alerts."""
        monitors = {}

        # Create compliance dashboard
        dashboard_body = {
            "widgets": [
                {
                    "type": "metric",
                    "properties": {
                        "metrics": [
                            ["Custom/Compliance", "NonCompliantResources", "Environment", self.config.environment]
                        ],
                        "period": 3600,
                        "stat": "Maximum",
                        "region": self.config.aws.region,
                        "title": "Non-Compliant Resources"
                    }
                },
                {
                    "type": "metric",
                    "properties": {
                        "metrics": [
                            ["AWS/Config", "ComplianceByConfigRule", "RuleName", f"{self.config.project_name}-{self.config.environment}-required-tags", "ComplianceType", "NON_COMPLIANT"]
                        ],
                        "period": 3600,
                        "stat": "Maximum",
                        "region": self.config.aws.region,
                        "title": "Tag Compliance"
                    }
                }
            ]
        }

        monitors["dashboard"] = aws.cloudwatch.Dashboard(
            f"{self.config.project_name}-{self.config.environment}-compliance-dashboard",
            dashboard_name=f"{self.config.project_name}-{self.config.environment}-compliance",
            dashboard_body=json.dumps(dashboard_body),
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create compliance alarm
        compliance_topic = aws.sns.Topic(
            f"{self.config.project_name}-{self.config.environment}-compliance-alerts",
            name=f"{self.config.project_name}-{self.config.environment}-compliance-alerts",
            kms_master_key_id=self.kms_key_arn,
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        monitors["alarm"] = aws.cloudwatch.MetricAlarm(
            f"{self.config.project_name}-{self.config.environment}-compliance-alarm",
            alarm_name=f"{self.config.project_name}-{self.config.environment}-compliance-violation",
            comparison_operator="GreaterThanThreshold",
            evaluation_periods=1,
            metric_name="NonCompliantResources",
            namespace="Custom/Compliance",
            period=3600,
            statistic="Maximum",
            threshold=0,
            alarm_description="Non-compliant resources detected",
            alarm_actions=[compliance_topic.arn],
            ok_actions=[compliance_topic.arn],
            dimensions={
                "Environment": self.config.environment
            },
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return monitors


class SecurityCompliance(pulumi.ComponentResource):
    """
    Security compliance monitoring and enforcement.
    Implements security best practices and compliance frameworks.
    """

    def __init__(self, name: str, config: GlobalConfig, opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:shared:SecurityCompliance", name, None, opts)

        self.config = config
        self.tags = get_tags(config, {"Component": "SecurityCompliance"})
        self.labels = get_labels(config, {"component": "security-compliance"})

        # AWS security compliance
        self.aws_security = self._create_aws_security_compliance()

        # GCP security compliance
        self.gcp_security = self._create_gcp_security_compliance()

        # Register outputs
        self.register_outputs({
            "aws_guardduty_detector_id": self.aws_security["guardduty"].id,
            "aws_security_hub_arn": self.aws_security["security_hub"].arn
        })

    def _create_aws_security_compliance(self) -> Dict[str, Any]:
        """Create AWS security compliance resources."""
        security_resources = {}

        # Enable GuardDuty
        security_resources["guardduty"] = aws.guardduty.Detector(
            f"{self.config.project_name}-{self.config.environment}-guardduty",
            enable=True,
            finding_publishing_frequency="FIFTEEN_MINUTES",
            datasources=aws.guardduty.DetectorDatasourcesArgs(
                s3_logs=aws.guardduty.DetectorDatasourcesS3LogsArgs(
                    enable=True
                ),
                kubernetes=aws.guardduty.DetectorDatasourcesKubernetesArgs(
                    audit_logs=aws.guardduty.DetectorDatasourcesKubernetesAuditLogsArgs(
                        enable=True
                    )
                ),
                malware_protection=aws.guardduty.DetectorDataSourcesMalwareProtectionArgs(
                    scan_ec2_instance_with_findings=aws.guardduty.DetectorDataSourcesMalwareProtectionScanEc2InstanceWithFindingsArgs(
                        ebs_volumes=True
                    )
                )
            ),
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Enable Security Hub
        security_resources["security_hub"] = aws.securityhub.Account(
            f"{self.config.project_name}-{self.config.environment}-security-hub",
            enable_default_standards=True,
            control_finding_generator="SECURITY_CONTROL",
            auto_enable_controls=True,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Enable CloudTrail
        security_resources["cloudtrail"] = self._create_cloudtrail()

        return security_resources

    def _create_cloudtrail(self) -> aws.cloudtrail.Trail:
        """Create CloudTrail for audit logging."""

        # Create S3 bucket for CloudTrail
        trail_bucket = aws.s3.Bucket(
            f"{self.config.project_name}-{self.config.environment}-cloudtrail-bucket",
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Configure bucket policy for CloudTrail
        aws.s3.BucketPolicy(
            f"{self.config.project_name}-{self.config.environment}-cloudtrail-bucket-policy",
            bucket=trail_bucket.id,
            policy=trail_bucket.id.apply(lambda bucket_id: json.dumps({
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Sid": "AWSCloudTrailAclCheck",
                        "Effect": "Allow",
                        "Principal": {
                            "Service": "cloudtrail.amazonaws.com"
                        },
                        "Action": "s3:GetBucketAcl",
                        "Resource": f"arn:aws:s3:::{bucket_id}"
                    },
                    {
                        "Sid": "AWSCloudTrailWrite",
                        "Effect": "Allow",
                        "Principal": {
                            "Service": "cloudtrail.amazonaws.com"
                        },
                        "Action": "s3:PutObject",
                        "Resource": f"arn:aws:s3:::{bucket_id}/*",
                        "Condition": {
                            "StringEquals": {
                                "s3:x-amz-acl": "bucket-owner-full-control"
                            }
                        }
                    }
                ]
            })),
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create CloudTrail
        return aws.cloudtrail.Trail(
            f"{self.config.project_name}-{self.config.environment}-cloudtrail",
            s3_bucket_name=trail_bucket.bucket,
            include_global_service_events=True,
            is_multi_region_trail=True,
            enable_logging=True,
            event_selectors=[
                aws.cloudtrail.TrailEventSelectorArgs(
                    read_write_type="All",
                    include_management_events=True,
                    data_resources=[
                        aws.cloudtrail.TrailEventSelectorDataResourceArgs(
                            type="AWS::S3::Object",
                            values=["arn:aws:s3:::*/*"]
                        )
                    ]
                )
            ],
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_gcp_security_compliance(self) -> Dict[str, Any]:
        """Create GCP security compliance resources."""
        security_resources = {}

        # Enable Security Command Center (requires organization-level setup)
        # This is typically done at the organization level

        # Create audit log sinks
        audit_sink = gcp.logging.ProjectSink(
            f"{self.config.project_name}-{self.config.environment}-audit-sink",
            name=f"{self.config.project_name}-{self.config.environment}-audit",
            destination=f"storage.googleapis.com/{self.config.project_name}-{self.config.environment}-audit-logs",
            filter='protoPayload.serviceName="cloudresourcemanager.googleapis.com" OR protoPayload.serviceName="iam.googleapis.com"',
            unique_writer_identity=True,
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        security_resources["audit_sink"] = audit_sink

        return security_resources