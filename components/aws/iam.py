"""
AWS IAM components with least-privilege security model.
Creates roles, policies, and service accounts for ECS and other AWS services.
"""

from typing import Dict, Any, Optional
import pulumi
import pulumi_aws as aws
import json
from config.settings import GlobalConfig, get_tags


class IAMRoles(pulumi.ComponentResource):
    """
    Creates least-privilege IAM roles and policies for microservices.
    Implements secure-by-default patterns with minimal required permissions.
    """

    def __init__(self, name: str, config: GlobalConfig, kms_key_arn: pulumi.Output[str],
                 opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:aws:IAMRoles", name, None, opts)

        self.config = config
        self.kms_key_arn = kms_key_arn
        self.tags = get_tags(config, {"Component": "IAM", "Cloud": "AWS"})

        # Create ECS execution role
        self.ecs_execution_role = self._create_ecs_execution_role()

        # Create ECS task roles for each microservice
        self.ecs_task_roles = self._create_ecs_task_roles()

        # Create CloudWatch logs policy
        self.cloudwatch_logs_policy = self._create_cloudwatch_logs_policy()

        # Create service-specific policies
        self.service_policies = self._create_service_policies()

        # Register outputs
        self.register_outputs({
            "ecs_execution_role_arn": self.ecs_execution_role.arn,
            "ecs_task_role_arns": {name: role.arn for name, role in self.ecs_task_roles.items()},
            "cloudwatch_logs_policy_arn": self.cloudwatch_logs_policy.arn
        })

    def _create_ecs_execution_role(self) -> aws.iam.Role:
        """Create ECS execution role with minimal permissions."""
        assume_role_policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Action": "sts:AssumeRole",
                    "Effect": "Allow",
                    "Principal": {
                        "Service": "ecs-tasks.amazonaws.com"
                    }
                }
            ]
        }

        execution_role = aws.iam.Role(
            f"{self.config.project_name}-{self.config.environment}-ecs-execution-role",
            assume_role_policy=json.dumps(assume_role_policy),
            description="ECS execution role for container startup",
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create custom execution policy with KMS permissions
        execution_policy = aws.iam.Policy(
            f"{self.config.project_name}-{self.config.environment}-ecs-execution-policy",
            description="ECS execution policy with ECR and CloudWatch permissions",
            policy=self.kms_key_arn.apply(lambda arn: json.dumps({
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": [
                            "ecr:GetAuthorizationToken",
                            "ecr:BatchCheckLayerAvailability",
                            "ecr:GetDownloadUrlForLayer",
                            "ecr:BatchGetImage"
                        ],
                        "Resource": "*"
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "logs:CreateLogStream",
                            "logs:CreateLogGroup",
                            "logs:PutLogEvents"
                        ],
                        "Resource": f"arn:aws:logs:{self.config.aws.region}:*:log-group:/ecs/*"
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "kms:Decrypt",
                            "kms:DescribeKey"
                        ],
                        "Resource": arn
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "secretsmanager:GetSecretValue"
                        ],
                        "Resource": f"arn:aws:secretsmanager:{self.config.aws.region}:*:secret:{self.config.project_name}-{self.config.environment}/*"
                    }
                ]
            })),
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        aws.iam.RolePolicyAttachment(
            f"{self.config.project_name}-{self.config.environment}-ecs-execution-policy-attachment",
            role=execution_role.name,
            policy_arn=execution_policy.arn,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return execution_role

    def _create_ecs_task_roles(self) -> Dict[str, aws.iam.Role]:
        """Create task-specific IAM roles for each microservice."""
        task_roles = {}

        for service_name, service_config in self.config.microservices.items():
            assume_role_policy = {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Action": "sts:AssumeRole",
                        "Effect": "Allow",
                        "Principal": {
                            "Service": "ecs-tasks.amazonaws.com"
                        }
                    }
                ]
            }

            task_role = aws.iam.Role(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-task-role",
                assume_role_policy=json.dumps(assume_role_policy),
                description=f"ECS task role for {service_name} service",
                tags={**self.tags, "Service": service_name},
                opts=pulumi.ResourceOptions(parent=self)
            )

            # Attach CloudWatch logs policy
            aws.iam.RolePolicyAttachment(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-logs-policy-attachment",
                role=task_role.name,
                policy_arn=self.cloudwatch_logs_policy.arn,
                opts=pulumi.ResourceOptions(parent=self)
            )

            task_roles[service_name] = task_role

        return task_roles

    def _create_cloudwatch_logs_policy(self) -> aws.iam.Policy:
        """Create CloudWatch logs policy for ECS tasks."""
        policy_document = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "logs:CreateLogGroup",
                        "logs:CreateLogStream",
                        "logs:PutLogEvents",
                        "logs:DescribeLogGroups",
                        "logs:DescribeLogStreams"
                    ],
                    "Resource": f"arn:aws:logs:{self.config.aws.region}:*:log-group:/ecs/{self.config.project_name}-{self.config.environment}/*"
                }
            ]
        }

        return aws.iam.Policy(
            f"{self.config.project_name}-{self.config.environment}-cloudwatch-logs-policy",
            description="CloudWatch logs policy for ECS tasks",
            policy=json.dumps(policy_document),
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_service_policies(self) -> Dict[str, aws.iam.Policy]:
        """Create service-specific policies based on requirements."""
        service_policies = {}

        # API Gateway service policy - needs to call other services
        api_gateway_policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "ecs:DescribeServices",
                        "ecs:DescribeTasks",
                        "ecs:ListTasks"
                    ],
                    "Resource": "*",
                    "Condition": {
                        "StringEquals": {
                            "ecs:cluster": f"arn:aws:ecs:{self.config.aws.region}:*:cluster/{self.config.project_name}-{self.config.environment}"
                        }
                    }
                }
            ]
        }

        service_policies["api-gateway"] = aws.iam.Policy(
            f"{self.config.project_name}-{self.config.environment}-api-gateway-policy",
            description="API Gateway service policy",
            policy=json.dumps(api_gateway_policy),
            tags={**self.tags, "Service": "api-gateway"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # User service policy - needs database access
        user_service_policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "rds:DescribeDBInstances",
                        "rds:DescribeDBClusters"
                    ],
                    "Resource": f"arn:aws:rds:{self.config.aws.region}:*:db:{self.config.project_name}-{self.config.environment}-user-db"
                },
                {
                    "Effect": "Allow",
                    "Action": [
                        "secretsmanager:GetSecretValue"
                    ],
                    "Resource": f"arn:aws:secretsmanager:{self.config.aws.region}:*:secret:{self.config.project_name}-{self.config.environment}/user-service/*"
                }
            ]
        }

        service_policies["user-service"] = aws.iam.Policy(
            f"{self.config.project_name}-{self.config.environment}-user-service-policy",
            description="User service policy",
            policy=json.dumps(user_service_policy),
            tags={**self.tags, "Service": "user-service"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Order service policy - needs database and SQS access
        order_service_policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "rds:DescribeDBInstances",
                        "rds:DescribeDBClusters"
                    ],
                    "Resource": f"arn:aws:rds:{self.config.aws.region}:*:db:{self.config.project_name}-{self.config.environment}-order-db"
                },
                {
                    "Effect": "Allow",
                    "Action": [
                        "sqs:SendMessage",
                        "sqs:ReceiveMessage",
                        "sqs:DeleteMessage",
                        "sqs:GetQueueAttributes"
                    ],
                    "Resource": f"arn:aws:sqs:{self.config.aws.region}:*:{self.config.project_name}-{self.config.environment}-*"
                },
                {
                    "Effect": "Allow",
                    "Action": [
                        "secretsmanager:GetSecretValue"
                    ],
                    "Resource": f"arn:aws:secretsmanager:{self.config.aws.region}:*:secret:{self.config.project_name}-{self.config.environment}/order-service/*"
                }
            ]
        }

        service_policies["order-service"] = aws.iam.Policy(
            f"{self.config.project_name}-{self.config.environment}-order-service-policy",
            description="Order service policy",
            policy=json.dumps(order_service_policy),
            tags={**self.tags, "Service": "order-service"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Notification service policy - needs SQS and SNS access
        notification_service_policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": [
                        "sqs:ReceiveMessage",
                        "sqs:DeleteMessage",
                        "sqs:GetQueueAttributes"
                    ],
                    "Resource": f"arn:aws:sqs:{self.config.aws.region}:*:{self.config.project_name}-{self.config.environment}-notifications"
                },
                {
                    "Effect": "Allow",
                    "Action": [
                        "sns:Publish"
                    ],
                    "Resource": f"arn:aws:sns:{self.config.aws.region}:*:{self.config.project_name}-{self.config.environment}-*"
                }
            ]
        }

        service_policies["notification-service"] = aws.iam.Policy(
            f"{self.config.project_name}-{self.config.environment}-notification-service-policy",
            description="Notification service policy",
            policy=json.dumps(notification_service_policy),
            tags={**self.tags, "Service": "notification-service"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Attach policies to corresponding task roles
        for service_name, policy in service_policies.items():
            if service_name in self.ecs_task_roles:
                aws.iam.RolePolicyAttachment(
                    f"{self.config.project_name}-{self.config.environment}-{service_name}-service-policy-attachment",
                    role=self.ecs_task_roles[service_name].name,
                    policy_arn=policy.arn,
                    opts=pulumi.ResourceOptions(parent=self)
                )

        return service_policies