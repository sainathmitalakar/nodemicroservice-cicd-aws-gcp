"""
Shared encryption utilities for multi-cloud deployment.
Provides consistent encryption key management across AWS and GCP.
"""

from typing import Dict, Any, Optional
import pulumi
import pulumi_aws as aws
import pulumi_gcp as gcp
from config.settings import GlobalConfig, get_tags, get_labels


class EncryptionKeys(pulumi.ComponentResource):
    """
    Component for managing encryption keys across AWS and GCP.
    Creates KMS keys with proper policies and rotation.
    """

    def __init__(self, name: str, config: GlobalConfig, opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:shared:EncryptionKeys", name, None, opts)

        self.config = config
        self.tags = get_tags(config, {"Component": "Encryption"})
        self.labels = get_labels(config, {"component": "encryption"})

        # Create AWS KMS key
        self.aws_kms_key = self._create_aws_kms_key()

        # Create GCP KMS resources
        self.gcp_keyring = self._create_gcp_keyring()
        self.gcp_crypto_key = self._create_gcp_crypto_key()

        # Register outputs
        self.register_outputs({
            "aws_kms_key_id": self.aws_kms_key.id,
            "aws_kms_key_arn": self.aws_kms_key.arn,
            "gcp_keyring_id": self.gcp_keyring.id,
            "gcp_crypto_key_id": self.gcp_crypto_key.id
        })

    def _create_aws_kms_key(self) -> aws.kms.Key:
        """Create AWS KMS key with proper policies."""
        key_policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Sid": "Enable IAM User Permissions",
                    "Effect": "Allow",
                    "Principal": {"AWS": f"arn:aws:iam::{aws.get_caller_identity().account_id}:root"},
                    "Action": "kms:*",
                    "Resource": "*"
                },
                {
                    "Sid": "Allow CloudWatch Logs",
                    "Effect": "Allow",
                    "Principal": {"Service": "logs.amazonaws.com"},
                    "Action": [
                        "kms:Encrypt",
                        "kms:Decrypt",
                        "kms:ReEncrypt*",
                        "kms:GenerateDataKey*",
                        "kms:DescribeKey"
                    ],
                    "Resource": "*"
                },
                {
                    "Sid": "Allow ECS and ECR",
                    "Effect": "Allow",
                    "Principal": {"Service": ["ecs-tasks.amazonaws.com", "ecr.amazonaws.com"]},
                    "Action": [
                        "kms:Decrypt",
                        "kms:DescribeKey"
                    ],
                    "Resource": "*"
                }
            ]
        }

        kms_key = aws.kms.Key(
            f"{self.config.project_name}-{self.config.environment}-kms-key",
            description=f"KMS key for {self.config.project_name} {self.config.environment} encryption",
            policy=pulumi.Output.from_input(key_policy).apply(lambda p: str(p).replace("'", '"')),
            enable_key_rotation=True,
            deletion_window_in_days=7,  # 7 days for non-prod, should be 30 for prod
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Create alias for easier reference
        aws.kms.Alias(
            f"{self.config.project_name}-{self.config.environment}-kms-alias",
            name=f"alias/{self.config.project_name}-{self.config.environment}",
            target_key_id=kms_key.key_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return kms_key

    def _create_gcp_keyring(self) -> gcp.kms.KeyRing:
        """Create GCP KMS keyring."""
        return gcp.kms.KeyRing(
            f"{self.config.project_name}-{self.config.environment}-keyring",
            location=self.config.gcp.region,
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_gcp_crypto_key(self) -> gcp.kms.CryptoKey:
        """Create GCP KMS crypto key."""
        return gcp.kms.CryptoKey(
            f"{self.config.project_name}-{self.config.environment}-crypto-key",
            key_ring=self.gcp_keyring.id,
            purpose="ENCRYPT_DECRYPT",
            version_template=gcp.kms.CryptoKeyVersionTemplateArgs(
                algorithm="GOOGLE_SYMMETRIC_ENCRYPTION",
                protection_level="SOFTWARE"
            ),
            rotation_period="2592000s",  # 30 days
            labels=self.labels,
            opts=pulumi.ResourceOptions(parent=self)
        )