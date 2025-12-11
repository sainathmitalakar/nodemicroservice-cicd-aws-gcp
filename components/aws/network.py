"""
AWS networking components with secure-by-default configuration.
Includes VPC, subnets, NAT gateways, and Transit Gateway for cross-cloud connectivity.
"""

from typing import Dict, Any, Optional, List
import pulumi
import pulumi_aws as aws
from config.settings import GlobalConfig, get_tags


class VPCNetwork(pulumi.ComponentResource):
    """
    Production-ready AWS VPC with private/public subnets, NAT gateways,
    and security groups following AWS best practices.
    """

    def __init__(self, name: str, config: GlobalConfig, opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:aws:VPCNetwork", name, None, opts)

        self.config = config
        self.tags = get_tags(config, {"Component": "Network", "Cloud": "AWS"})

        # Create VPC
        self.vpc = self._create_vpc()

        # Create Internet Gateway
        self.igw = self._create_internet_gateway()

        # Create subnets
        self.public_subnets = self._create_public_subnets()
        self.private_subnets = self._create_private_subnets()

        # Create NAT Gateways
        self.nat_gateways = self._create_nat_gateways()

        # Create route tables
        self.public_route_table = self._create_public_route_table()
        self.private_route_tables = self._create_private_route_tables()

        # Create security groups
        self.security_groups = self._create_security_groups()

        # Create VPC endpoints for security
        self.vpc_endpoints = self._create_vpc_endpoints()

        # Register outputs
        self.register_outputs({
            "vpc_id": self.vpc.id,
            "vpc_cidr": self.vpc.cidr_block,
            "public_subnet_ids": [subnet.id for subnet in self.public_subnets],
            "private_subnet_ids": [subnet.id for subnet in self.private_subnets],
            "security_group_ids": {name: sg.id for name, sg in self.security_groups.items()},
            "nat_gateway_ids": [nat.id for nat in self.nat_gateways]
        })

    def _create_vpc(self) -> aws.ec2.Vpc:
        """Create VPC with DNS support and flow logs."""
        vpc = aws.ec2.Vpc(
            f"{self.config.project_name}-{self.config.environment}-vpc",
            cidr_block=self.config.aws.vpc_cidr,
            enable_dns_hostnames=True,
            enable_dns_support=True,
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-vpc"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Enable VPC Flow Logs to CloudWatch
        flow_logs_role = aws.iam.Role(
            f"{self.config.project_name}-{self.config.environment}-flow-logs-role",
            assume_role_policy="""{
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Action": "sts:AssumeRole",
                        "Principal": {
                            "Service": "vpc-flow-logs.amazonaws.com"
                        },
                        "Effect": "Allow"
                    }
                ]
            }""",
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        aws.iam.RolePolicyAttachment(
            f"{self.config.project_name}-{self.config.environment}-flow-logs-policy",
            role=flow_logs_role.name,
            policy_arn="arn:aws:iam::aws:policy/service-role/VPCFlowLogsDeliveryRolePolicy",
            opts=pulumi.ResourceOptions(parent=self)
        )

        log_group = aws.cloudwatch.LogGroup(
            f"{self.config.project_name}-{self.config.environment}-vpc-flow-logs",
            retention_in_days=30,
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        aws.ec2.FlowLog(
            f"{self.config.project_name}-{self.config.environment}-vpc-flow-log",
            iam_role_arn=flow_logs_role.arn,
            log_destination=log_group.arn,
            traffic_type="ALL",
            vpc_id=vpc.id,
            tags=self.tags,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return vpc

    def _create_internet_gateway(self) -> aws.ec2.InternetGateway:
        """Create and attach Internet Gateway."""
        igw = aws.ec2.InternetGateway(
            f"{self.config.project_name}-{self.config.environment}-igw",
            vpc_id=self.vpc.id,
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-igw"},
            opts=pulumi.ResourceOptions(parent=self)
        )
        return igw

    def _create_public_subnets(self) -> List[aws.ec2.Subnet]:
        """Create public subnets across multiple AZs."""
        public_subnets = []
        for i, (cidr, az) in enumerate(zip(self.config.aws.public_subnet_cidrs, self.config.aws.availability_zones)):
            subnet = aws.ec2.Subnet(
                f"{self.config.project_name}-{self.config.environment}-public-subnet-{i+1}",
                vpc_id=self.vpc.id,
                cidr_block=cidr,
                availability_zone=az,
                map_public_ip_on_launch=True,
                tags={**self.tags,
                      "Name": f"{self.config.project_name}-{self.config.environment}-public-subnet-{i+1}",
                      "Type": "Public"},
                opts=pulumi.ResourceOptions(parent=self)
            )
            public_subnets.append(subnet)
        return public_subnets

    def _create_private_subnets(self) -> List[aws.ec2.Subnet]:
        """Create private subnets across multiple AZs."""
        private_subnets = []
        for i, (cidr, az) in enumerate(zip(self.config.aws.private_subnet_cidrs, self.config.aws.availability_zones)):
            subnet = aws.ec2.Subnet(
                f"{self.config.project_name}-{self.config.environment}-private-subnet-{i+1}",
                vpc_id=self.vpc.id,
                cidr_block=cidr,
                availability_zone=az,
                map_public_ip_on_launch=False,
                tags={**self.tags,
                      "Name": f"{self.config.project_name}-{self.config.environment}-private-subnet-{i+1}",
                      "Type": "Private"},
                opts=pulumi.ResourceOptions(parent=self)
            )
            private_subnets.append(subnet)
        return private_subnets

    def _create_nat_gateways(self) -> List[aws.ec2.NatGateway]:
        """Create NAT gateways in each public subnet for HA."""
        nat_gateways = []
        for i, public_subnet in enumerate(self.public_subnets):
            # Allocate Elastic IP for NAT Gateway
            eip = aws.ec2.Eip(
                f"{self.config.project_name}-{self.config.environment}-nat-eip-{i+1}",
                domain="vpc",
                tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-nat-eip-{i+1}"},
                opts=pulumi.ResourceOptions(parent=self)
            )

            # Create NAT Gateway
            nat = aws.ec2.NatGateway(
                f"{self.config.project_name}-{self.config.environment}-nat-{i+1}",
                allocation_id=eip.id,
                subnet_id=public_subnet.id,
                tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-nat-{i+1}"},
                opts=pulumi.ResourceOptions(parent=self, depends_on=[self.igw])
            )
            nat_gateways.append(nat)
        return nat_gateways

    def _create_public_route_table(self) -> aws.ec2.RouteTable:
        """Create route table for public subnets."""
        route_table = aws.ec2.RouteTable(
            f"{self.config.project_name}-{self.config.environment}-public-rt",
            vpc_id=self.vpc.id,
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-public-rt"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Add route to Internet Gateway
        aws.ec2.Route(
            f"{self.config.project_name}-{self.config.environment}-public-route",
            route_table_id=route_table.id,
            destination_cidr_block="0.0.0.0/0",
            gateway_id=self.igw.id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Associate with public subnets
        for i, subnet in enumerate(self.public_subnets):
            aws.ec2.RouteTableAssociation(
                f"{self.config.project_name}-{self.config.environment}-public-rt-assoc-{i+1}",
                subnet_id=subnet.id,
                route_table_id=route_table.id,
                opts=pulumi.ResourceOptions(parent=self)
            )

        return route_table

    def _create_private_route_tables(self) -> List[aws.ec2.RouteTable]:
        """Create route tables for private subnets with NAT gateway routes."""
        private_route_tables = []
        for i, (private_subnet, nat_gateway) in enumerate(zip(self.private_subnets, self.nat_gateways)):
            route_table = aws.ec2.RouteTable(
                f"{self.config.project_name}-{self.config.environment}-private-rt-{i+1}",
                vpc_id=self.vpc.id,
                tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-private-rt-{i+1}"},
                opts=pulumi.ResourceOptions(parent=self)
            )

            # Add route to NAT Gateway
            aws.ec2.Route(
                f"{self.config.project_name}-{self.config.environment}-private-route-{i+1}",
                route_table_id=route_table.id,
                destination_cidr_block="0.0.0.0/0",
                nat_gateway_id=nat_gateway.id,
                opts=pulumi.ResourceOptions(parent=self)
            )

            # Associate with private subnet
            aws.ec2.RouteTableAssociation(
                f"{self.config.project_name}-{self.config.environment}-private-rt-assoc-{i+1}",
                subnet_id=private_subnet.id,
                route_table_id=route_table.id,
                opts=pulumi.ResourceOptions(parent=self)
            )

            private_route_tables.append(route_table)
        return private_route_tables

    def _create_security_groups(self) -> Dict[str, aws.ec2.SecurityGroup]:
        """Create security groups for different components."""
        security_groups = {}

        # ALB Security Group
        security_groups["alb"] = aws.ec2.SecurityGroup(
            f"{self.config.project_name}-{self.config.environment}-alb-sg",
            description="Security group for Application Load Balancer",
            vpc_id=self.vpc.id,
            ingress=[
                aws.ec2.SecurityGroupIngressArgs(
                    description="HTTP",
                    from_port=80,
                    to_port=80,
                    protocol="tcp",
                    cidr_blocks=["0.0.0.0/0"]
                ),
                aws.ec2.SecurityGroupIngressArgs(
                    description="HTTPS",
                    from_port=443,
                    to_port=443,
                    protocol="tcp",
                    cidr_blocks=["0.0.0.0/0"]
                )
            ],
            egress=[
                aws.ec2.SecurityGroupEgressArgs(
                    from_port=0,
                    to_port=0,
                    protocol="-1",
                    cidr_blocks=["0.0.0.0/0"]
                )
            ],
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-alb-sg"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # ECS Security Group
        security_groups["ecs"] = aws.ec2.SecurityGroup(
            f"{self.config.project_name}-{self.config.environment}-ecs-sg",
            description="Security group for ECS tasks",
            vpc_id=self.vpc.id,
            ingress=[
                aws.ec2.SecurityGroupIngressArgs(
                    description="Application traffic from ALB",
                    from_port=3000,
                    to_port=8080,
                    protocol="tcp",
                    security_groups=[security_groups["alb"].id]
                )
            ],
            egress=[
                aws.ec2.SecurityGroupEgressArgs(
                    from_port=0,
                    to_port=0,
                    protocol="-1",
                    cidr_blocks=["0.0.0.0/0"]
                )
            ],
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-ecs-sg"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Database Security Group
        security_groups["database"] = aws.ec2.SecurityGroup(
            f"{self.config.project_name}-{self.config.environment}-db-sg",
            description="Security group for databases",
            vpc_id=self.vpc.id,
            ingress=[
                aws.ec2.SecurityGroupIngressArgs(
                    description="PostgreSQL from ECS",
                    from_port=5432,
                    to_port=5432,
                    protocol="tcp",
                    security_groups=[security_groups["ecs"].id]
                )
            ],
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-db-sg"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        return security_groups

    def _create_vpc_endpoints(self) -> Dict[str, aws.ec2.VpcEndpoint]:
        """Create VPC endpoints for secure AWS service access."""
        endpoints = {}

        # S3 VPC Endpoint
        endpoints["s3"] = aws.ec2.VpcEndpoint(
            f"{self.config.project_name}-{self.config.environment}-s3-endpoint",
            vpc_id=self.vpc.id,
            service_name=f"com.amazonaws.{self.config.aws.region}.s3",
            route_table_ids=[rt.id for rt in self.private_route_tables],
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-s3-endpoint"},
            opts=pulumi.ResourceOptions(parent=self)
        )

        # ECR VPC Endpoints
        for service in ["ecr.dkr", "ecr.api"]:
            endpoints[service] = aws.ec2.VpcEndpoint(
                f"{self.config.project_name}-{self.config.environment}-{service.replace('.', '-')}-endpoint",
                vpc_id=self.vpc.id,
                service_name=f"com.amazonaws.{self.config.aws.region}.{service}",
                vpc_endpoint_type="Interface",
                subnet_ids=[subnet.id for subnet in self.private_subnets],
                security_group_ids=[self.security_groups["ecs"].id],
                tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-{service.replace('.', '-')}-endpoint"},
                opts=pulumi.ResourceOptions(parent=self)
            )

        return endpoints


class TransitGateway(pulumi.ComponentResource):
    """
    AWS Transit Gateway for cross-cloud connectivity and routing.
    Enables connection to GCP via VPN or dedicated interconnect.
    """

    def __init__(self, name: str, config: GlobalConfig, vpc_network: VPCNetwork,
                 opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:aws:TransitGateway", name, None, opts)

        self.config = config
        self.vpc_network = vpc_network
        self.tags = get_tags(config, {"Component": "TransitGateway", "Cloud": "AWS"})

        # Create Transit Gateway
        self.tgw = self._create_transit_gateway()

        # Attach VPC to Transit Gateway
        self.vpc_attachment = self._create_vpc_attachment()

        # Create Customer Gateway for GCP connection
        self.customer_gateway = self._create_customer_gateway()

        # Create VPN Connection
        self.vpn_connection = self._create_vpn_connection()

        # Update route tables
        self._update_route_tables()

        # Register outputs
        self.register_outputs({
            "transit_gateway_id": self.tgw.id,
            "vpc_attachment_id": self.vpc_attachment.id,
            "vpn_connection_id": self.vpn_connection.id,
            "customer_gateway_id": self.customer_gateway.id
        })

    def _create_transit_gateway(self) -> aws.ec2transitgateway.TransitGateway:
        """Create Transit Gateway with proper configuration."""
        return aws.ec2transitgateway.TransitGateway(
            f"{self.config.project_name}-{self.config.environment}-tgw",
            description=f"Transit Gateway for {self.config.project_name} multi-cloud connectivity",
            default_route_table_association="enable",
            default_route_table_propagation="enable",
            dns_support="enable",
            vpn_ecmp_support="enable",
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-tgw"},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_vpc_attachment(self) -> aws.ec2transitgateway.VpcAttachment:
        """Attach VPC to Transit Gateway."""
        return aws.ec2transitgateway.VpcAttachment(
            f"{self.config.project_name}-{self.config.environment}-tgw-vpc-attach",
            transit_gateway_id=self.tgw.id,
            vpc_id=self.vpc_network.vpc.id,
            subnet_ids=[subnet.id for subnet in self.vpc_network.private_subnets],
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-tgw-vpc-attach"},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_customer_gateway(self) -> aws.ec2.CustomerGateway:
        """Create Customer Gateway for GCP VPN connection."""
        # Note: In production, this should be the actual GCP VPN gateway IP
        # For now, using a placeholder IP
        return aws.ec2.CustomerGateway(
            f"{self.config.project_name}-{self.config.environment}-cgw",
            bgp_asn=65000,
            ip_address="203.0.113.12",  # Placeholder IP - replace with actual GCP VPN gateway
            type="ipsec.1",
            device_name="gcp-vpn-gateway",
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-cgw"},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_vpn_connection(self) -> aws.ec2.VpnConnection:
        """Create VPN connection to GCP."""
        return aws.ec2.VpnConnection(
            f"{self.config.project_name}-{self.config.environment}-vpn",
            type="ipsec.1",
            transit_gateway_id=self.tgw.id,
            customer_gateway_id=self.customer_gateway.id,
            static_routes_only=False,  # Use BGP for dynamic routing
            tags={**self.tags, "Name": f"{self.config.project_name}-{self.config.environment}-vpn"},
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _update_route_tables(self):
        """Update VPC route tables to include Transit Gateway routes."""
        # Add routes to GCP CIDR through Transit Gateway
        for i, rt in enumerate(self.vpc_network.private_route_tables):
            aws.ec2.Route(
                f"{self.config.project_name}-{self.config.environment}-tgw-route-{i+1}",
                route_table_id=rt.id,
                destination_cidr_block=self.config.gcp.vpc_cidr,
                transit_gateway_id=self.tgw.id,
                opts=pulumi.ResourceOptions(parent=self, depends_on=[self.vpc_attachment])
            )