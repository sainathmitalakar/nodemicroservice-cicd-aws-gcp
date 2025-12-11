"""
GCP Cloud Run components for serverless container deployment.
Creates Cloud Run services with security, autoscaling, and monitoring.
"""

from typing import Dict, Any, Optional, List
import pulumi
import pulumi_gcp as gcp
from config.settings import GlobalConfig, get_labels, MicroserviceConfig
from .network import VPCNetwork
from .iam import ServiceAccounts


class CloudRunServices(pulumi.ComponentResource):
    """
    Production-ready Cloud Run services with VPC connectivity,
    service mesh integration, and comprehensive monitoring.
    """

    def __init__(self, name: str, config: GlobalConfig, vpc_network: VPCNetwork,
                 service_accounts: ServiceAccounts, crypto_key_id: pulumi.Output[str],
                 opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:gcp:CloudRunServices", name, None, opts)

        self.config = config
        self.vpc_network = vpc_network
        self.service_accounts = service_accounts
        self.crypto_key_id = crypto_key_id
        self.labels = get_labels(config, {"component": "cloudrun", "cloud": "gcp"})

        # Create VPC connector for Cloud Run
        self.vpc_connector = self._create_vpc_connector()

        # Create Cloud Run services
        self.services = self._create_cloud_run_services()

        # Create load balancer and backend services
        self.load_balancer = self._create_load_balancer()

        # Create Cloud Scheduler jobs for health checks
        self.health_check_jobs = self._create_health_check_jobs()

        # Register outputs
        self.register_outputs({
            "service_urls": {name: service.statuses[0].url for name, service in self.services.items()},
            "load_balancer_ip": self.load_balancer.ip_address,
            "vpc_connector_name": self.vpc_connector.name
        })

    def _create_vpc_connector(self) -> gcp.vpcaccess.Connector:
        """Create VPC connector for Cloud Run to access private resources."""
        return gcp.vpcaccess.Connector(
            f"{self.config.project_name}-{self.config.environment}-vpc-connector",
            name=f"{self.config.project_name}-{self.config.environment}-connector",
            ip_cidr_range="10.8.0.0/28",
            network=self.vpc_network.vpc.name,
            region=self.config.gcp.region,
            min_instances=2,
            max_instances=3,
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_cloud_run_services(self) -> Dict[str, gcp.cloudrun.Service]:
        """Create Cloud Run services for each microservice."""
        services = {}

        for service_name, service_config in self.config.microservices.items():
            # Create the service
            service = gcp.cloudrun.Service(
                f"{self.config.project_name}-{self.config.environment}-{service_name}",
                location=self.config.gcp.region,
                metadata=gcp.cloudrun.ServiceMetadataArgs(
                    annotations={
                        "run.googleapis.com/ingress": "internal-and-cloud-load-balancing",
                        "run.googleapis.com/vpc-access-connector": self.vpc_connector.name,
                        "run.googleapis.com/vpc-access-egress": "private-ranges-only"
                    },
                    labels=self.labels
                ),
                template=gcp.cloudrun.ServiceTemplateArgs(
                    metadata=gcp.cloudrun.ServiceTemplateMetadataArgs(
                        annotations={
                            "autoscaling.knative.dev/maxScale": str(service_config.replicas * 2),
                            "autoscaling.knative.dev/minScale": "1",
                            "run.googleapis.com/vpc-access-connector": self.vpc_connector.name,
                            "run.googleapis.com/vpc-access-egress": "private-ranges-only",
                            "run.googleapis.com/execution-environment": "gen2"
                        }
                    ),
                    spec=gcp.cloudrun.ServiceTemplateSpecArgs(
                        service_account_name=self.service_accounts.get_service_account_email(service_name),
                        containers=[
                            gcp.cloudrun.ServiceTemplateSpecContainerArgs(
                                image=service_config.image,
                                ports=[
                                    gcp.cloudrun.ServiceTemplateSpecContainerPortArgs(
                                        container_port=service_config.port
                                    )
                                ],
                                resources=gcp.cloudrun.ServiceTemplateSpecContainerResourcesArgs(
                                    limits={
                                        "cpu": str(service_config.cpu),
                                        "memory": service_config.memory
                                    },
                                    requests={
                                        "cpu": str(service_config.cpu * 0.5),
                                        "memory": service_config.memory
                                    }
                                ),
                                envs=[
                                    gcp.cloudrun.ServiceTemplateSpecContainerEnvArgs(
                                        name=key,
                                        value=value
                                    ) for key, value in service_config.environment_vars.items()
                                ] + [
                                    # Add GCP-specific environment variables
                                    gcp.cloudrun.ServiceTemplateSpecContainerEnvArgs(
                                        name="GOOGLE_CLOUD_PROJECT",
                                        value=self.config.gcp.project_id
                                    ),
                                    gcp.cloudrun.ServiceTemplateSpecContainerEnvArgs(
                                        name="GOOGLE_CLOUD_REGION",
                                        value=self.config.gcp.region
                                    )
                                ],
                                startup_probe=gcp.cloudrun.ServiceTemplateSpecContainerStartupProbeArgs(
                                    http_get=gcp.cloudrun.ServiceTemplateSpecContainerStartupProbeHttpGetArgs(
                                        path=service_config.health_check_path,
                                        port=service_config.port
                                    ),
                                    initial_delay_seconds=10,
                                    timeout_seconds=5,
                                    period_seconds=10,
                                    failure_threshold=3
                                ),
                                liveness_probe=gcp.cloudrun.ServiceTemplateSpecContainerLivenessProbeArgs(
                                    http_get=gcp.cloudrun.ServiceTemplateSpecContainerLivenessProbeHttpGetArgs(
                                        path=service_config.health_check_path,
                                        port=service_config.port
                                    ),
                                    initial_delay_seconds=30,
                                    timeout_seconds=5,
                                    period_seconds=30,
                                    failure_threshold=3
                                )
                            )
                        ]
                    )
                ),
                traffics=[
                    gcp.cloudrun.ServiceTrafficArgs(
                        percent=100,
                        latest_revision=True
                    )
                ],
                project=self.config.gcp.project_id,
                opts=pulumi.ResourceOptions(parent=self)
            )

            # Allow public access (for load balancer)
            gcp.cloudrun.IamPolicy(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-iam",
                location=service.location,
                service=service.name,
                policy_data=pulumi.Output.from_input({
                    "bindings": [
                        {
                            "role": "roles/run.invoker",
                            "members": ["allUsers"]
                        }
                    ]
                }).apply(lambda p: str(p).replace("'", '"')),
                project=self.config.gcp.project_id,
                opts=pulumi.ResourceOptions(parent=self)
            )

            services[service_name] = service

        return services

    def _create_load_balancer(self) -> gcp.compute.GlobalAddress:
        """Create global load balancer for Cloud Run services."""

        # Reserve global IP address
        global_ip = gcp.compute.GlobalAddress(
            f"{self.config.project_name}-{self.config.environment}-lb-ip",
            name=f"{self.config.project_name}-{self.config.environment}-lb-ip",
            description="Global IP for Cloud Run load balancer",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create backend services for each Cloud Run service
        backend_services = {}
        for service_name, cloud_run_service in self.services.items():
            backend_services[service_name] = gcp.compute.BackendService(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-backend",
                backend_type="SERVERLESS",
                backends=[
                    gcp.compute.BackendServiceBackendArgs(
                        group=cloud_run_service.statuses[0].url.apply(
                            lambda url: f"https://www.googleapis.com/compute/v1/projects/{self.config.gcp.project_id}/global/networkEndpointGroups/{service_name}-neg"
                        )
                    )
                ],
                protocol="HTTP",
                port_name="http",
                timeout_sec=30,
                enable_cdn=True,
                project=self.config.gcp.project_id,
                opts=pulumi.ResourceOptions(parent=self)
            )

        # Create URL map for routing
        url_map = gcp.compute.URLMap(
            f"{self.config.project_name}-{self.config.environment}-url-map",
            default_service=backend_services["api-gateway"].id,
            host_rules=[
                gcp.compute.URLMapHostRuleArgs(
                    hosts=["*"],
                    path_matcher="main"
                )
            ],
            path_matchers=[
                gcp.compute.URLMapPathMatcherArgs(
                    name="main",
                    default_service=backend_services["api-gateway"].id,
                    path_rules=[
                        gcp.compute.URLMapPathMatcherPathRuleArgs(
                            paths=[f"/{service_name}/*"],
                            service=backend_service.id
                        ) for service_name, backend_service in backend_services.items()
                        if service_name != "api-gateway"
                    ]
                )
            ],
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create HTTP(S) proxy
        https_proxy = gcp.compute.TargetHttpsProxy(
            f"{self.config.project_name}-{self.config.environment}-https-proxy",
            url_map=url_map.id,
            ssl_certificates=[self._create_ssl_certificate().id],
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create forwarding rule
        gcp.compute.GlobalForwardingRule(
            f"{self.config.project_name}-{self.config.environment}-forwarding-rule",
            target=https_proxy.id,
            port_range="443",
            ip_address=global_ip.id,
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return global_ip

    def _create_ssl_certificate(self) -> gcp.compute.ManagedSslCertificate:
        """Create managed SSL certificate for HTTPS."""
        return gcp.compute.ManagedSslCertificate(
            f"{self.config.project_name}-{self.config.environment}-ssl-cert",
            managed=gcp.compute.ManagedSslCertificateManagedArgs(
                domains=[f"{self.config.project_name}-{self.config.environment}.example.com"]  # Replace with actual domain
            ),
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_health_check_jobs(self) -> Dict[str, gcp.cloudscheduler.Job]:
        """Create Cloud Scheduler jobs for health monitoring."""
        jobs = {}

        for service_name, service in self.services.items():
            service_config = self.config.microservices[service_name]

            jobs[service_name] = gcp.cloudscheduler.Job(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-health-check",
                name=f"{self.config.project_name}-{self.config.environment}-{service_name}-health",
                description=f"Health check for {service_name}",
                schedule="*/5 * * * *",  # Every 5 minutes
                time_zone="UTC",
                http_target=gcp.cloudscheduler.JobHttpTargetArgs(
                    uri=service.statuses[0].url.apply(lambda url: f"{url}{service_config.health_check_path}"),
                    http_method="GET",
                    oidc_token=gcp.cloudscheduler.JobHttpTargetOidcTokenArgs(
                        service_account_email=self.service_accounts.get_service_account_email("monitoring"),
                        audience=service.statuses[0].url
                    )
                ),
                retry_config=gcp.cloudscheduler.JobRetryConfigArgs(
                    retry_count=3,
                    max_retry_duration="600s",
                    min_backoff_duration="5s",
                    max_backoff_duration="3600s",
                    max_doublings=3
                ),
                project=self.config.gcp.project_id,
                region=self.config.gcp.region,
                opts=pulumi.ResourceOptions(parent=self)
            )

        return jobs