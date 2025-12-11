"""
GCP networking components with secure-by-default configuration.
Includes VPC, subnets, firewalls, and Cloud VPN for cross-cloud connectivity.
"""

from typing import Dict, Any, Optional, List
import pulumi
import pulumi_gcp as gcp
from config.settings import GlobalConfig, get_labels


class VPCNetwork(pulumi.ComponentResource):
    """
    Production-ready GCP VPC with private/public subnets, Cloud NAT,
    and firewall rules following GCP best practices.
    """

    def __init__(self, name: str, config: GlobalConfig, opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:gcp:VPCNetwork", name, None, opts)

        self.config = config
        self.labels = get_labels(config, {"component": "network", "cloud": "gcp"})

        # Create VPC
        self.vpc = self._create_vpc()

        # Create subnets
        self.private_subnet = self._create_private_subnet()
        self.public_subnet = self._create_public_subnet()

        # Create Cloud Router and NAT
        self.router = self._create_cloud_router()
        self.nat = self._create_cloud_nat()

        # Create firewall rules
        self.firewall_rules = self._create_firewall_rules()

        # Register outputs
        self.register_outputs({
            "vpc_id": self.vpc.id,
            "vpc_name": self.vpc.name,
            "private_subnet_id": self.private_subnet.id,
            "public_subnet_id": self.public_subnet.id,
            "firewall_rule_ids": [rule.id for rule in self.firewall_rules.values()]
        })

    def _create_vpc(self) -> gcp.compute.Network:
        """Create VPC with custom subnets."""
        return gcp.compute.Network(
            f"{self.config.project_name}-{self.config.environment}-vpc",
            auto_create_subnetworks=False,
            routing_mode="GLOBAL",
            description=f"VPC for {self.config.project_name} {self.config.environment}",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_private_subnet(self) -> gcp.compute.Subnetwork:
        """Create private subnet with private Google access."""
        return gcp.compute.Subnetwork(
            f"{self.config.project_name}-{self.config.environment}-private-subnet",
            ip_cidr_range=self.config.gcp.private_subnet_cidr,
            network=self.vpc.id,
            region=self.config.gcp.region,
            description="Private subnet for microservices",
            private_ip_google_access=True,
            secondary_ip_ranges=[
                gcp.compute.SubnetworkSecondaryIpRangeArgs(
                    range_name="pods",
                    ip_cidr_range="10.1.0.0/16"
                ),
                gcp.compute.SubnetworkSecondaryIpRangeArgs(
                    range_name="services",
                    ip_cidr_range="10.2.0.0/16"
                )
            ],
            log_config=gcp.compute.SubnetworkLogConfigArgs(
                aggregation_interval="INTERVAL_10_MIN",
                flow_sampling=0.5,
                metadata="INCLUDE_ALL_METADATA"
            ),
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_public_subnet(self) -> gcp.compute.Subnetwork:
        """Create public subnet for load balancers."""
        return gcp.compute.Subnetwork(
            f"{self.config.project_name}-{self.config.environment}-public-subnet",
            ip_cidr_range=self.config.gcp.public_subnet_cidr,
            network=self.vpc.id,
            region=self.config.gcp.region,
            description="Public subnet for load balancers",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_cloud_router(self) -> gcp.compute.Router:
        """Create Cloud Router for NAT gateway."""
        return gcp.compute.Router(
            f"{self.config.project_name}-{self.config.environment}-router",
            network=self.vpc.id,
            region=self.config.gcp.region,
            description="Cloud Router for NAT gateway",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_cloud_nat(self) -> gcp.compute.RouterNat:
        """Create Cloud NAT for private subnet internet access."""
        return gcp.compute.RouterNat(
            f"{self.config.project_name}-{self.config.environment}-nat",
            router=self.router.name,
            region=self.config.gcp.region,
            nat_ip_allocate_option="AUTO_ONLY",
            source_subnetwork_ip_ranges_to_nat="LIST_OF_SUBNETWORKS",
            subnetworks=[
                gcp.compute.RouterNatSubnetworkArgs(
                    name=self.private_subnet.id,
                    source_ip_ranges_to_nats=["ALL_IP_RANGES"]
                )
            ],
            min_ports_per_vm=64,
            log_config=gcp.compute.RouterNatLogConfigArgs(
                enable=True,
                filter="ERRORS_ONLY"
            ),
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_firewall_rules(self) -> Dict[str, gcp.compute.Firewall]:
        """Create firewall rules for secure network access."""
        firewall_rules = {}

        # Allow health checks from Google Cloud Load Balancer
        firewall_rules["allow-health-checks"] = gcp.compute.Firewall(
            f"{self.config.project_name}-{self.config.environment}-allow-health-checks",
            network=self.vpc.id,
            direction="INGRESS",
            priority=1000,
            source_ranges=["130.211.0.0/22", "35.191.0.0/16"],
            allows=[
                gcp.compute.FirewallAllowArgs(
                    protocol="tcp",
                    ports=["8080", "3000-3003"]
                )
            ],
            target_tags=["allow-health-check"],
            description="Allow health checks from Google Cloud Load Balancer",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Allow load balancer traffic
        firewall_rules["allow-lb-traffic"] = gcp.compute.Firewall(
            f"{self.config.project_name}-{self.config.environment}-allow-lb-traffic",
            network=self.vpc.id,
            direction="INGRESS",
            priority=1000,
            source_ranges=["0.0.0.0/0"],
            allows=[
                gcp.compute.FirewallAllowArgs(
                    protocol="tcp",
                    ports=["80", "443"]
                )
            ],
            target_tags=["load-balancer"],
            description="Allow HTTP/HTTPS traffic to load balancer",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Allow internal communication
        firewall_rules["allow-internal"] = gcp.compute.Firewall(
            f"{self.config.project_name}-{self.config.environment}-allow-internal",
            network=self.vpc.id,
            direction="INGRESS",
            priority=65534,
            source_ranges=[self.config.gcp.vpc_cidr],
            allows=[
                gcp.compute.FirewallAllowArgs(
                    protocol="tcp",
                    ports=["0-65535"]
                ),
                gcp.compute.FirewallAllowArgs(
                    protocol="udp",
                    ports=["0-65535"]
                ),
                gcp.compute.FirewallAllowArgs(
                    protocol="icmp"
                )
            ],
            description="Allow all internal traffic within VPC",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Allow SSH (if needed for debugging)
        firewall_rules["allow-ssh"] = gcp.compute.Firewall(
            f"{self.config.project_name}-{self.config.environment}-allow-ssh",
            network=self.vpc.id,
            direction="INGRESS",
            priority=1000,
            source_ranges=["35.235.240.0/20"],  # Google Cloud IAP range
            allows=[
                gcp.compute.FirewallAllowArgs(
                    protocol="tcp",
                    ports=["22"]
                )
            ],
            target_tags=["allow-ssh"],
            description="Allow SSH via Google Cloud IAP",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Deny all other traffic (default deny)
        firewall_rules["deny-all"] = gcp.compute.Firewall(
            f"{self.config.project_name}-{self.config.environment}-deny-all",
            network=self.vpc.id,
            direction="INGRESS",
            priority=65534,
            source_ranges=["0.0.0.0/0"],
            denies=[
                gcp.compute.FirewallDenyArgs(
                    protocol="all"
                )
            ],
            description="Default deny rule for all other traffic",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        # Allow egress to AWS VPC for cross-cloud connectivity
        firewall_rules["allow-aws-egress"] = gcp.compute.Firewall(
            f"{self.config.project_name}-{self.config.environment}-allow-aws-egress",
            network=self.vpc.id,
            direction="EGRESS",
            priority=1000,
            destination_ranges=[self.config.aws.vpc_cidr],
            allows=[
                gcp.compute.FirewallAllowArgs(
                    protocol="tcp",
                    ports=["80", "443", "3000-8080"]
                )
            ],
            description="Allow egress traffic to AWS VPC",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

        return firewall_rules


class CloudVPN(pulumi.ComponentResource):
    """
    GCP Cloud VPN for secure cross-cloud connectivity to AWS.
    Creates VPN gateway, tunnels, and routing for AWS connectivity.
    """

    def __init__(self, name: str, config: GlobalConfig, vpc_network: VPCNetwork,
                 aws_vpn_gateway_ip: pulumi.Output[str], opts: Optional[pulumi.ResourceOptions] = None):
        super().__init__("custom:gcp:CloudVPN", name, None, opts)

        self.config = config
        self.vpc_network = vpc_network
        self.aws_vpn_gateway_ip = aws_vpn_gateway_ip
        self.labels = get_labels(config, {"component": "vpn", "cloud": "gcp"})

        # Create VPN gateway
        self.vpn_gateway = self._create_vpn_gateway()

        # Reserve static IP for VPN
        self.vpn_ip = self._create_vpn_static_ip()

        # Create VPN tunnel
        self.vpn_tunnel = self._create_vpn_tunnel()

        # Create routes
        self.routes = self._create_routes()

        # Register outputs
        self.register_outputs({
            "vpn_gateway_id": self.vpn_gateway.id,
            "vpn_ip": self.vpn_ip.address,
            "vpn_tunnel_id": self.vpn_tunnel.id
        })

    def _create_vpn_gateway(self) -> gcp.compute.VpnGateway:
        """Create VPN gateway."""
        return gcp.compute.VpnGateway(
            f"{self.config.project_name}-{self.config.environment}-vpn-gateway",
            network=self.vpc_network.vpc.id,
            region=self.config.gcp.region,
            description="VPN gateway for AWS connectivity",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_vpn_static_ip(self) -> gcp.compute.Address:
        """Reserve static IP for VPN gateway."""
        return gcp.compute.Address(
            f"{self.config.project_name}-{self.config.environment}-vpn-ip",
            region=self.config.gcp.region,
            description="Static IP for VPN gateway",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_vpn_tunnel(self) -> gcp.compute.VpnTunnel:
        """Create VPN tunnel to AWS."""
        return gcp.compute.VpnTunnel(
            f"{self.config.project_name}-{self.config.environment}-vpn-tunnel",
            peer_ip=self.aws_vpn_gateway_ip,
            shared_secret="your-shared-secret-here",  # Should be from secrets manager
            target_vpn_gateway=self.vpn_gateway.id,
            local_traffic_selectors=["0.0.0.0/0"],
            remote_traffic_selectors=["0.0.0.0/0"],
            ike_version=2,
            description="VPN tunnel to AWS",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )

    def _create_routes(self) -> List[gcp.compute.Route]:
        """Create routes for AWS traffic through VPN."""
        routes = []

        # Route to AWS VPC
        route_aws = gcp.compute.Route(
            f"{self.config.project_name}-{self.config.environment}-route-aws",
            network=self.vpc_network.vpc.id,
            dest_range=self.config.aws.vpc_cidr,
            priority=1000,
            next_hop_vpn_tunnel=self.vpn_tunnel.id,
            description="Route to AWS VPC through VPN",
            project=self.config.gcp.project_id,
            opts=pulumi.ResourceOptions(parent=self)
        )
        routes.append(route_aws)

        return routes