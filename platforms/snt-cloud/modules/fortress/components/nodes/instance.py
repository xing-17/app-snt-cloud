import json

import pulumi
from pulumi_aws import ec2, iam, ssm

from engine.stack import (
    StackComponent,
    StackFramework,
    StackUpstream,
)

from ..setting.model import InstanceSetting


class NodeInstance(StackComponent):
    def __init__(
        self,
        stack: StackFramework,
        key: str,
        setting: InstanceSetting,
    ) -> None:
        super().__init__(stack, f"node/{key}")
        self.node_key: str = key
        self.setting: InstanceSetting = setting

        # Construct the node name and instance type
        _pname: str = self.context.platform.name
        _acode: str = self.context.account.code
        _mcode: str = self.context.module.code
        self.node_name: str = f"{_pname}-{_acode}-{_mcode}-{self.node_key}"
        self.instance_type: str = setting.instance_type

        # Fetch VPC and subnet IDs from upstream
        _upstream_vpc: StackUpstream = stack.upstream("vpc")
        _vpc_key = setting.vpc_key
        _subnet_key = setting.subnet_key
        _vpc_id = _upstream_vpc.require(f"vpc/{_vpc_key}/id")
        _subnet_id = _upstream_vpc.require(f"vpc/{_vpc_key}/subnet/{_subnet_key}/id")

        # Pulumi resource name and output prefix are same: node/<key>[/<kind>]
        _node: str = f"node/{self.node_key}"
        _role: str = f"{_node}/role"
        self.node_role_name: str = f"{self.node_name}-role"
        self.node_role = iam.Role(
            _role,
            name=self.node_role_name,
            assume_role_policy=json.dumps(
                {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {
                                "Service": "ec2.amazonaws.com",
                            },
                            "Action": "sts:AssumeRole",
                        }
                    ],
                }
            ),
            tags={
                "resource_name": self.node_role_name,
                "resource_key": self.node_key,
            },
            opts=self.opts(),
        )

        # Attach the AmazonSSMManagedInstanceCore policy to the node role
        self.node_role_ssm = iam.RolePolicyAttachment(
            f"{_role}/ssm",
            role=self.node_role.name,
            policy_arn="arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore",
            opts=self.opts(),
        )
        self.outputs[f"{_role}/arn"] = self.node_role.arn
        pulumi.log.info(f"Fortress Node role '{self.node_role_name}' OK")

        # Whatever is under the data prefix is the node's to read, write and delete
        self.data_policy: iam.RolePolicy | None = None
        if setting.data is not None:
            _prefix: str = setting.data.prefix
            _storage: StackUpstream = stack.upstream("storage")
            _bucket_arn = _storage.require(f"bucket/{setting.data.bucket_key}/arn")
            self.data_policy = iam.RolePolicy(
                f"{_role}/data",
                name=f"{self.node_name}-data",
                role=self.node_role.name,
                policy=_bucket_arn.apply(
                    lambda _arn: json.dumps(
                        {
                            "Version": "2012-10-17",
                            "Statement": [
                                {
                                    "Effect": "Allow",
                                    "Action": "s3:*",
                                    "Resource": f"{_arn}/{_prefix}/*",
                                },
                                {
                                    "Effect": "Allow",
                                    "Action": [
                                        "s3:ListBucket",
                                        "s3:ListBucketMultipartUploads",
                                    ],
                                    "Resource": _arn,
                                    "Condition": {
                                        "StringLike": {"s3:prefix": [_prefix, f"{_prefix}/*"]}
                                    },
                                },
                                {
                                    "Effect": "Allow",
                                    "Action": "s3:GetBucketLocation",
                                    "Resource": _arn,
                                },
                            ],
                        }
                    )
                ),
                opts=self.opts(),
            )

        # Create instance profile for the node
        _profile: str = f"{_node}/profile"
        self.node_profile_name: str = f"{self.node_name}-profile"
        self.node_profile = iam.InstanceProfile(
            _profile,
            name=self.node_profile_name,
            role=self.node_role.name,
            tags={
                "resource_name": self.node_profile_name,
                "resource_key": self.node_key,
            },
            opts=self.opts(),
        )
        self.outputs[f"{_profile}/arn"] = self.node_profile.arn
        pulumi.log.info(f"Fortress Node instance profile '{self.node_profile_name}' OK")

        # Create security group for the node
        # Allow all outbound traffic, no inbound traffic
        _sg: str = f"{_node}/sg"
        self.node_sg_name: str = f"{self.node_name}-sg"
        self.node_sg = ec2.SecurityGroup(
            _sg,
            name=self.node_sg_name,
            description=f"{self.node_name}: no inbound, all outbound",
            vpc_id=_vpc_id,
            ingress=[],
            egress=[
                ec2.SecurityGroupEgressArgs(
                    protocol="-1",
                    from_port=0,
                    to_port=0,
                    cidr_blocks=["0.0.0.0/0"],
                    ipv6_cidr_blocks=["::/0"],
                )
            ],
            tags={
                "Name": self.node_sg_name,
                "resource_name": self.node_sg_name,
                "resource_key": self.node_key,
            },
            opts=self.opts(),
        )
        self.outputs[f"{_sg}/id"] = self.node_sg.id
        self.outputs[f"{_sg}/arn"] = self.node_sg.arn
        pulumi.log.info(f"Fortress Node security group '{self.node_sg_name}' OK")

        # The key is read at first boot only
        # so it is ignored on later runs (below)
        # user should run the following command to generate the SSH key if it doesn't exist
        # ssh-keygen -t ed25519 -C "snt-prod-fortress-node-snt" -f ~/.ssh/snt-prod-fortress-node-snt
        self.key_pair: ec2.KeyPair | None = None
        if setting.ssh_public_key is not None:
            _key_name: str = f"{self.node_name}-key"
            self.key_pair = ec2.KeyPair(
                f"{_node}/key",
                key_name=_key_name,
                public_key=setting.ssh_public_key,
                tags={
                    "resource_name": _key_name,
                    "resource_key": self.node_key,
                },
                opts=self.opts(),
            )
            self.outputs[f"{_node}/key_name"] = self.key_pair.key_name

        # Fetch AMI ID from SSM parameter
        _ami = ssm.get_parameter_output(
            name=setting.ami_parameter,
            opts=pulumi.InvokeOutputOptions(
                provider=self.stack.provider,
            ),
        )
        # Create the EC2 instance using the fetched AMI ID
        self.instance = ec2.Instance(
            _node,
            ami=_ami.value,
            instance_type=self.instance_type,
            subnet_id=_subnet_id,
            vpc_security_group_ids=[self.node_sg.id],
            iam_instance_profile=self.node_profile.name,
            key_name=self.key_pair.key_name if self.key_pair else None,
            disable_api_termination=True,
            # IMDSv2 only;
            # hop limit 2 lets containers on the node reach it
            metadata_options=ec2.InstanceMetadataOptionsArgs(
                http_endpoint="enabled",
                http_tokens="required",
                http_put_response_hop_limit=2,
            ),
            root_block_device=ec2.InstanceRootBlockDeviceArgs(
                volume_type="gp3",
                volume_size=setting.volume_size,
                encrypted=True,
                delete_on_termination=True,
            ),
            tags={
                "Name": self.node_name,
                "resource_name": self.node_name,
                "resource_key": self.node_key,
            },
            opts=self.opts(
                # # Disabled for testings
                # protect=True,
                ignore_changes=["ami", "key_name"],
                depends_on=[self.node_role_ssm],
            ),
        )
        self.outputs[f"{_node}/id"] = self.instance.id
        self.outputs[f"{_node}/arn"] = self.instance.arn
        self.outputs[f"{_node}/name"] = self.node_name
        self.outputs[f"{_node}/instance_type"] = self.instance_type
        self.outputs[f"{_node}/private_ip"] = self.instance.private_ip
        pulumi.log.info(f"Fortress Node instance '{self.node_name}' OK [{self.instance_type}]")

        # Elastic IP for the node
        _eip: str = f"{_node}/eip"
        self.eip_name: str = f"{self.node_name}-ip"
        self.eip = ec2.Eip(
            _eip,
            domain="vpc",
            instance=self.instance.id,
            tags={
                "Name": self.eip_name,
                "resource_name": self.eip_name,
                "resource_key": self.node_key,
            },
            opts=self.opts(protect=True),
        )
        self.outputs[f"{_node}/public_ip"] = self.eip.public_ip
        self.outputs[f"{_eip}/id"] = self.eip.id
        pulumi.log.info(f"Fortress Node EIP '{self.eip_name}' OK")

        self.done()
