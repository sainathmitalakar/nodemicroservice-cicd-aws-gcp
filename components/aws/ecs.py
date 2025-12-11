"""
AWS ECS components for container orchestration.
Creates ECS cluster, services, and task definitions for microservices.
"""

from typing import Dict, Any, Optional, List
import pulumi
import pulumi_aws as aws
from config.settings import GlobalConfig, get_tags, MicroserviceConfig
from .network import VPCNetwork
from .iam import IAMRoles


class ECSCluster(pulumi.ComponentResource):
    """
    Production-ready ECS cluster with Fargate capacity providers,
    container insights, and proper logging configuration.
    """

    def __init__(self, name: str, config: GlobalConfig, vpc_network: VPCNetwork,
                 iam_roles: IAMRoles, kms_key_arn: pulumi.Output[str],
                 opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:aws:ECSCluster", name, None, opts)

        self.config = config
        self.vpc_network = vpc_network
        self.iam_roles = iam_roles
        self.kms_key_arn = kms_key_arn
        self.tags = get_tags(config, {"Component": "ECS", "Cloud": "AWS"})

        # Create ECS cluster
        self.cluster = self._create_ecs_cluster()

        # Create Application Load Balancer
        self.alb = self._create_application_load_balancer()

        # Create CloudWatch log groups
        self.log_groups = self._create_log_groups()

        # Create ECS services
        self.services = self._create_ecs_services()

        # Register outputs
        self.register_outputs({
            "cluster_arn": self.cluster.arn,
            "cluster_name": self.cluster.name,
            "alb_dns_name": self.alb.dns_name,
            "alb_zone_id": self.alb.zone_id,
            "service_arns": {name: service.arn for name, service in self.services.items()},
            "log_group_names": {name: lg.name for name, lg in self.log_groups.items()}
        })

    def _create_ecs_cluster(self) -> aws.ecs.Cluster:
        """Create ECS cluster with container insights."""
        return aws.ecs.Cluster(
            f"{self.config.project_name}-{self.config.environment}-cluster",
            settings=[
                aws.ecs.ClusterSettingArgs(
                    name="containerInsights",
                    value="enabled"
                )
            ],
            capacity_providers=["FARGATE", "FARGATE_SPOT"],
            default_capacity_provider_strategies=[
                aws.ecs.ClusterDefaultCapacityProviderStrategyArgs(
                    capacity_provider="FARGATE",
                    weight=1,
                    base=1
                ),
                aws.ecs.ClusterDefaultCapacityProviderStrategyArgs(
                    capacity_provider="FARGATE_SPOT",
                    weight=4
                )
            ],
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-cluster"},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_application_load_balancer(self) -> aws.lb.LoadBalancer:
        """Create Application Load Balancer for microservices."""
        alb = aws.lb.LoadBalancer(
            f"{self.config.project_name}-{self.config.environment}-alb",
            load_balancer_type="application",
            scheme="internet-facing",
            subnets=[subnet.id for subnet in self.vpc_network.public_subnets],
            security_groups=[self.vpc_network.security_groups["alb"].id],
            enable_deletion_protection=self.config.environment == "prod",
            access_logs=aws.lb.LoadBalancerAccessLogsArgs(
                enabled=True,
                bucket=self._create_alb_logs_bucket().bucket
            ),
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-alb"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create default target group
        default_target_group = aws.lb.TargetGroup(
            f"{self.config.project_name}-{self.config.environment}-default-tg",
            port=80,
            protocol="HTTP",
            vpc_id=self.vpc_network.vpc.id,
            target_type="ip",
            health_check=aws.lb.TargetGroupHealthCheckArgs(
                enabled=True,
                healthy_threshold=2,
                unhealthy_threshold=2,
                timeout=5,
                interval=30,
                path="/health",
                matcher="200"
            ),
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-default-tg"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create default listener
        aws.lb.Listener(
            f"{self.config.project_name}-{self.config.environment}-alb-listener",
            load_balancer_arn=alb.arn,
            port=80,
            protocol="HTTP",
            default_actions=[
                aws.lb.ListenerDefaultActionArgs(
                    type="fixed-response",
                    fixed_response=aws.lb.ListenerDefaultActionFixedResponseArgs(
                        content_type="text/plain",
                        message_body="Service not found",
                        status_code="404"
                    )
                )
            ],
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return alb

    def _create_alb_logs_bucket(self) -> aws.s3.Bucket:
        """Create S3 bucket for ALB access logs."""
        bucket = aws.s3.Bucket(
            f"{self.config.project_name}-{self.config.environment}-alb-logs",
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Configure bucket for ALB logs
        aws.s3.BucketPolicy(
            f"{self.config.project_name}-{self.config.environment}-alb-logs-policy",
            bucket=bucket.id,
            policy=bucket.id.apply(lambda bucket_id: f"""{{
                "Version": "2012-10-17",
                "Statement": [
                    {{
                        "Effect": "Allow",
                        "Principal": {{
                            "AWS": "arn:aws:iam::797873946194:root"
                        }},
                        "Action": "s3:PutObject",
                        "Resource": "arn:aws:s3:::{bucket_id}/*"
                    }}
                ]
            }}"""),
            opts=pulumi.ResourceOptions(parent=self)
        )

        aws.s3.BucketServerSideEncryptionConfiguration(
            f"{self.config.project_name}-{self.config.environment}-alb-logs-encryption",
            bucket=bucket.id,
            rules=[
                aws.s3.BucketServerSideEncryptionConfigurationRuleArgs(
                    apply_server_side_encryption_by_default=aws.s3.BucketServerSideEncryptionConfigurationRuleApplyServerSideEncryptionByDefaultArgs(
                        kms_master_key_id=self.kms_key_arn,
                        sse_algorithm="aws:kms"
                    )
                )
            ],
            opts=pulumi.ResourceOptions(parent=self)
        )

        return bucket

    def _create_log_groups(self) -> Dict[str, aws.cloudwatch.LogGroup]:
        """Create CloudWatch log groups for each microservice."""
        log_groups = {}
        for service_name in self.config.microservices.keys():
            log_groups[service_name] = aws.cloudwatch.LogGroup(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-logs",
                name=f"/ecs/{self.config.project_name}-{self.config.environment}-{service_name}",
                retention_in_days=30 if self.config.environment != "prod" else 90,
                kms_key_id=self.kms_key_arn,
                tags={**self.tags, "Service": service_name},
                opts=pulumi.ResourceOptions(parent=self)
            )
        return log_groups

    def _create_ecs_services(self) -> Dict[str, aws.ecs.Service]:
        """Create ECS services for each microservice."""
        services = {}

        for service_name, service_config in self.config.microservices.items():
            # Create task definition
            task_definition = self._create_task_definition(service_name, service_config)

            # Create target group for this service
            target_group = aws.lb.TargetGroup(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-tg",
                port=service_config.port,
                protocol="HTTP",
                vpc_id=self.vpc_network.vpc.id,
                target_type="ip",
                health_check=aws.lb.TargetGroupHealthCheckArgs(
                    enabled=True,
                    healthy_threshold=2,
                    unhealthy_threshold=3,
                    timeout=5,
                    interval=30,
                    path=service_config.health_check_path,
                    matcher="200"
                ),
                tags={**self.tags, "Service": service_name},
                opts=pulumi.ResourceOptions(parent=self)
            )

            # Create listener rule for this service
            aws.lb.ListenerRule(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-listener-rule",
                listener_arn=self.alb.arn.apply(lambda arn: f"{arn}:443"),  # Assuming HTTPS listener
                priority=100 + list(self.config.microservices.keys()).index(service_name),
                actions=[
                    aws.lb.ListenerRuleActionArgs(
                        type="forward",
                        target_group_arn=target_group.arn
                    )
                ],
                conditions=[
                    aws.lb.ListenerRuleConditionArgs(
                        path_pattern=aws.lb.ListenerRuleConditionPathPatternArgs(
                            values=[f"/{service_name}/*"]
                        )
                    )
                ],
                tags={**self.tags, "Service": service_name},
                opts=pulumi.ResourceOptions(parent=self)
            )

            # Create ECS service
            service = aws.ecs.Service(
                f"{self.config.project_name}-{self.config.environment}-{service_name}",
                cluster=self.cluster.id,
                task_definition=task_definition.arn,
                desired_count=service_config.replicas,
                launch_type="FARGATE",
                platform_version="LATEST",
                network_configuration=aws.ecs.ServiceNetworkConfigurationArgs(
                    subnets=[subnet.id for subnet in self.vpc_network.private_subnets],
                    security_groups=[self.vpc_network.security_groups["ecs"].id],
                    assign_public_ip=False
                ),
                load_balancers=[
                    aws.ecs.ServiceLoadBalancerArgs(
                        target_group_arn=target_group.arn,
                        container_name=service_name,
                        container_port=service_config.port
                    )
                ],
                service_registries=[
                    aws.ecs.ServiceServiceRegistriesArgs(
                        registry_arn=self._create_service_discovery(service_name).arn,
                        container_name=service_name
                    )
                ],
                deployment_configuration=aws.ecs.ServiceDeploymentConfigurationArgs(
                    maximum_percent=200,
                    minimum_healthy_percent=50,
                    deployment_circuit_breaker=aws.ecs.ServiceDeploymentConfigurationDeploymentCircuitBreakerArgs(
                        enable=True,
                        rollback=True
                    )
                ),
                enable_execute_command=True,
                tags={**self.tags, "Service": service_name},
                opts=pulumi.ResourceOptions(parent=self, depends_on=[target_group])
            )

            services[service_name] = service

        return services

    def _create_task_definition(self, service_name: str, service_config: MicroserviceConfig) -> aws.ecs.TaskDefinition:
        """Create ECS task definition for a microservice."""
        container_definitions = [
            {
                "name": service_name,
                "image": service_config.image,
                "cpu": int(service_config.cpu * 1024),
                "memory": int(service_config.memory.replace("Mi", "").replace("Gi", "000")),
                "essential": True,
                "portMappings": [
                    {
                        "containerPort": service_config.port,
                        "protocol": "tcp"
                    }
                ],
                "environment": [
                    {"name": key, "value": value}
                    for key, value in service_config.environment_vars.items()
                ],
                "logConfiguration": {
                    "logDriver": "awslogs",
                    "options": {
                        "awslogs-group": f"/ecs/{self.config.project_name}-{self.config.environment}-{service_name}",
                        "awslogs-region": self.config.aws.region,
                        "awslogs-stream-prefix": "ecs"
                    }
                },
                "healthCheck": {
                    "command": [
                        "CMD-SHELL",
                        f"curl -f http://localhost:{service_config.port}{service_config.health_check_path} || exit 1"
                    ],
                    "interval": 30,
                    "timeout": 5,
                    "retries": 3,
                    "startPeriod": 60
                }
            }
        ]

        return aws.ecs.TaskDefinition(
            f"{self.config.project_name}-{self.config.environment}-{service_name}-task",
            family=f"{self.config.project_name}-{self.config.environment}-{service_name}",
            network_mode="awsvpc",
            requires_compatibilities=["FARGATE"],
            cpu=str(int(service_config.cpu * 1024)),
            memory=str(int(service_config.memory.replace("Mi", "").replace("Gi", "000"))),
            execution_role_arn=self.iam_roles.ecs_execution_role.arn,
            task_role_arn=self.iam_roles.ecs_task_roles[service_name].arn,
            container_definitions=pulumi.Output.from_input(container_definitions).apply(
                lambda cd: str(cd).replace("'", '"')
            ),
            tags={**self.tags, "Service": service_name},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_service_discovery(self, service_name: str) -> aws.servicediscovery.Service:
        """Create service discovery for microservice communication."""
        namespace = aws.servicediscovery.PrivateDnsNamespace(
            f"{self.config.project_name}-{self.config.environment}-namespace",
            name=f"{self.config.project_name}-{self.config.environment}.local",
            description=f"Private DNS namespace for {self.config.project_name}",
            vpc=self.vpc_network.vpc.id,
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return aws.servicediscovery.Service(
            f"{self.config.project_name}-{self.config.environment}-{service_name}-discovery",
            name=service_name,
            dns_config=aws.servicediscovery.ServiceDnsConfigArgs(
                namespace_id=namespace.id,
                dns_records=[
                    aws.servicediscovery.ServiceDnsConfigDnsRecordArgs(
                        ttl=10,
                        type="A"
                    )
                ],
                routing_policy="MULTIVALUE"
            ),
            health_check_grace_period_seconds=30,
            tags={**self.tags, "Service": service_name},
            opts=pulumi.ResourceOptions(parent=self)
        )