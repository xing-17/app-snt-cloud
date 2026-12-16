from engine.stack import StackComponent, StackFramework

from ..setting.model import FortressSetting
from .instance import NodeInstance


class NodesUnit(StackComponent):
    """The EC2 instance of every `host: ec2` node, in `instances` by node key."""

    def __init__(
        self,
        stack: StackFramework,
        setting: FortressSetting,
        name: str = "nodes",
    ) -> None:
        super().__init__(stack, name)

        self.setting: FortressSetting = setting

        # Keyed by node key;
        # `host: local` and `host: external` nodes have nothing to create
        self.instances: dict[str, NodeInstance] = {}
        for _node_key, _node_setting in setting.nodes.items():
            if _node_setting.instance is not None:
                self.instances[_node_key] = NodeInstance(
                    stack=stack,
                    key=_node_key,
                    setting=_node_setting.instance,
                )

        self.done()
