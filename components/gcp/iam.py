"""
GCP IAM components with least-privilege security model.
Creates service accounts and IAM policies for Cloud Run and other GCP services.
"""

from typing import Dict, Any, Optional, List
import pulumi
import pulumi_gcp as gcp
import json
from config.settings import GlobalConfig, get_labels


class ServiceAccounts(pulumi.ComponentResource):
    """
    Creates least-privilege service accounts and IAM bindings for microservices.
    Implements secure-by-default patterns with minimal required permissions.
    """

    def __init__(self, name: str, config: GlobalConfig, opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:gcp:ServiceAccounts", name, None, opts)

        self.config = config
        self.labels = get_labels(config, {"component": "iam", "cloud": "gcp"})

        # Create service accounts for each microservice
        self.service_accounts = self._create_service_accounts()

        # Create custom roles
        self.custom_roles = self._create_custom_roles()

        # Bind roles to service accounts
        self._bind_roles()

        # Register outputs
        self.register_outputs({
            "service_account_emails": {name: sa.email for name, sa in self.service_accounts.items()},
            "custom_role_ids": {name: role.role_id for name, role in self.custom_roles.items()}
        })

    def _create_service_accounts(self) -> Dict[str, gcp.serviceaccount.Account]:
        """Create service accounts for each microservice."""
        service_accounts = {}

        for service_name in self.config.microservices.keys():
            service_accounts[service_name] = gcp.serviceaccount.Account(
                f"{self.config.project_name}-{self.config.environment}-{service_name}-sa",
                account_id=f"{self.config.project_name[:20]}-{self.config.environment}-{service_name}",
                display_name=f"Service Account for {service_name}",
                description=f"Service account for {service_name} microservice",
                project=self.config.gcp.project_id,
                opts=pulumi.ResourceOptions(parent=self)
            )

        # Create shared service account for monitoring
        service_accounts["monitoring"] = gcp.serviceaccount.Account(
            f"{self.config.project_name}-{self.config.environment}-monitoring-sa",
            account_id=f"{self.config.project_name[:20]}-{self.config.environment}-monitoring",
            display_name="Monitoring Service Account",
            description="Service account for monitoring and logging",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return service_accounts

    def _create_custom_roles(self) -> Dict[str, gcp.projects.IAMCustomRole]:
        """Create custom IAM roles with least-privilege permissions."""
        custom_roles = {}

        # Custom role for API Gateway
        api_gateway_permissions = [
            "run.services.invoke",
            "cloudtrace.traces.patch",
            "cloudprofiler.profiles.create",
            "logging.logEntries.create"
        ]

        custom_roles["api-gateway"] = gcp.projects.IAMCustomRole(
            f"{self.config.project_name}_{self.config.environment}_api_gateway_role",
            role_id=f"{self.config.project_name}_{self.config.environment}_api_gateway_role",
            title=f"API Gateway Role - {self.config.environment}",
            description="Custom role for API Gateway service",
            permissions=api_gateway_permissions,
            stage="GA",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Custom role for User Service
        user_service_permissions = [
            "cloudsql.instances.connect",
            "secretmanager.versions.access",
            "cloudtrace.traces.patch",
            "logging.logEntries.create"
        ]

        custom_roles["user-service"] = gcp.projects.IAMCustomRole(
            f"{self.config.project_name}_{self.config.environment}_user_service_role",
            role_id=f"{self.config.project_name}_{self.config.environment}_user_service_role",
            title=f"User Service Role - {self.config.environment}",
            description="Custom role for User service",
            permissions=user_service_permissions,
            stage="GA",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Custom role for Order Service
        order_service_permissions = [
            "cloudsql.instances.connect",
            "pubsub.topics.publish",
            "pubsub.subscriptions.consume",
            "secretmanager.versions.access",
            "cloudtrace.traces.patch",
            "logging.logEntries.create"
        ]

        custom_roles["order-service"] = gcp.projects.IAMCustomRole(
            f"{self.config.project_name}_{self.config.environment}_order_service_role",
            role_id=f"{self.config.project_name}_{self.config.environment}_order_service_role",
            title=f"Order Service Role - {self.config.environment}",
            description="Custom role for Order service",
            permissions=order_service_permissions,
            stage="GA",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Custom role for Notification Service
        notification_service_permissions = [
            "pubsub.subscriptions.consume",
            "pubsub.messages.ack",
            "cloudtrace.traces.patch",
            "logging.logEntries.create"
        ]

        custom_roles["notification-service"] = gcp.projects.IAMCustomRole(
            f"{self.config.project_name}_{self.config.environment}_notification_service_role",
            role_id=f"{self.config.project_name}_{self.config.environment}_notification_service_role",
            title=f"Notification Service Role - {self.config.environment}",
            description="Custom role for Notification service",
            permissions=notification_service_permissions,
            stage="GA",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Custom role for monitoring
        monitoring_permissions = [
            "monitoring.metricDescriptors.create",
            "monitoring.metricDescriptors.get",
            "monitoring.metricDescriptors.list",
            "monitoring.timeSeries.create",
            "logging.logEntries.create",
            "logging.logEntries.list",
            "cloudtrace.traces.patch",
            "cloudprofiler.profiles.create"
        ]

        custom_roles["monitoring"] = gcp.projects.IAMCustomRole(
            f"{self.config.project_name}_{self.config.environment}_monitoring_role",
            role_id=f"{self.config.project_name}_{self.config.environment}_monitoring_role",
            title=f"Monitoring Role - {self.config.environment}",
            description="Custom role for monitoring and observability",
            permissions=monitoring_permissions,
            stage="GA",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return custom_roles

    def _bind_roles(self):
        """Bind custom roles and predefined roles to service accounts."""

        # Bind custom roles to service accounts
        for service_name, service_account in self.service_accounts.items():
            if service_name in self.custom_roles:
                gcp.projects.IAMBinding(
                    f"{self.config.project_name}-{self.config.environment}-{service_name}-custom-role-binding",
                    project=self.config.gcp.project_id,
                    role=self.custom_roles[service_name].id,
                    members=[pulumi.Output.concat("serviceAccount:", service_account.email)],
                    opts=pulumi.ResourceOptions(parent=self)
                )

        # Bind Cloud Run Invoker role to API Gateway (so it can call other services)
        gcp.projects.IAMBinding(
            f"{self.config.project_name}-{self.config.environment}-api-gateway-invoker-binding",
            project=self.config.gcp.project_id,
            role="roles/run.invoker",
            members=[pulumi.Output.concat("serviceAccount:", self.service_accounts["api-gateway"].email)],
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Bind Cloud SQL Client role to services that need database access
        for service_name in ["user-service", "order-service"]:
            if service_name in self.service_accounts:
                gcp.projects.IAMBinding(
                    f"{self.config.project_name}-{self.config.environment}-{service_name}-cloudsql-binding",
                    project=self.config.gcp.project_id,
                    role="roles/cloudsql.client",
                    members=[pulumi.Output.concat("serviceAccount:", self.service_accounts[service_name].email)],
                    opts=pulumi.ResourceOptions(parent=self)
                )

        # Bind Secret Manager Secret Accessor role to services that need secrets
        for service_name in ["user-service", "order-service"]:
            if service_name in self.service_accounts:
                gcp.projects.IAMBinding(
                    f"{self.config.project_name}-{self.config.environment}-{service_name}-secrets-binding",
                    project=self.config.gcp.project_id,
                    role="roles/secretmanager.secretAccessor",
                    members=[pulumi.Output.concat("serviceAccount:", self.service_accounts[service_name].email)],
                    opts=pulumi.ResourceOptions(parent=self)
                )

        # Bind monitoring roles
        monitoring_roles = [
            "roles/monitoring.metricWriter",
            "roles/cloudtrace.agent",
            "roles/cloudprofiler.agent",
            "roles/logging.logWriter"
        ]

        for role in monitoring_roles:
            gcp.projects.IAMBinding(
                f"{self.config.project_name}-{self.config.environment}-monitoring-{role.split('/')[-1]}-binding",
                project=self.config.gcp.project_id,
                role=role,
                members=[pulumi.Output.concat("serviceAccount:", self.service_accounts["monitoring"].email)],
                opts=pulumi.ResourceOptions(parent=self)
            )

    def get_service_account_email(self, service_name: str) -> pulumi.Output[str]:
        """Get service account email for a specific service."""
        if service_name in self.service_accounts:
            return self.service_accounts[service_name].email
        else:
            raise ValueError(f"Service account for {service_name} not found")


class IAMPolicies(pulumi.ComponentResource):
    """
    Additional IAM policies for cross-service communication and security.
    """

    def __init__(self, name: str, config: GlobalConfig, service_accounts: ServiceAccounts,
                 opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:gcp:IAMPolicies", name, None, opts)

        self.config = config
        self.service_accounts = service_accounts
        self.labels = get_labels(config, {"component": "iam-policies", "cloud": "gcp"})

        # Create organization policies for security
        self._create_organization_policies()

        # Create Workload Identity bindings (if using GKE)
        # self._create_workload_identity_bindings()

    def _create_organization_policies(self):
        """Create organization policies for enhanced security."""

        # Disable service account key creation
        gcp.orgpolicy.Policy(
            f"{self.config.project_name}-{self.config.environment}-disable-sa-key-creation",
            name=f"projects/{self.config.gcp.project_id}/policies/iam.disableServiceAccountKeyCreation",
            spec=gcp.orgpolicy.PolicySpecArgs(
                rules=[
                    gcp.orgpolicy.PolicySpecRuleArgs(
                        enforce="TRUE"
                    )
                ]
            ),
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Restrict VM external IP access
        gcp.orgpolicy.Policy(
            f"{self.config.project_name}-{self.config.environment}-restrict-vm-external-ip",
            name=f"projects/{self.config.gcp.project_id}/policies/compute.vmExternalIpAccess",
            spec=gcp.orgpolicy.PolicySpecArgs(
                rules=[
                    gcp.orgpolicy.PolicySpecRuleArgs(
                        deny_all="TRUE"
                    )
                ]
            ),
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Require OS Login
        gcp.orgpolicy.Policy(
            f"{self.config.project_name}-{self.config.environment}-require-os-login",
            name=f"projects/{self.config.gcp.project_id}/policies/compute.requireOsLogin",
            spec=gcp.orgpolicy.PolicySpecArgs(
                rules=[
                    gcp.orgpolicy.PolicySpecRuleArgs(
                        enforce="TRUE"
                    )
                ]
            ),
            opts=pulumi.ResourceOptions(parent=self)
        )