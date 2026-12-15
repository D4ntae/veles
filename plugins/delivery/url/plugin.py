import struct

from buildtools.plugins import ConfigField, ConfigSchema, FieldUI, Plugin, PluginPlan


def instance_values(config) -> dict[str, bytes]:
    url = config.require("instance.url", str)
    return {"delivery.url": struct.pack("256s", url.encode("utf-8")[:255] + b"\x00")}


class UrlDeliveryPlugin(Plugin):
    def schema(self) -> ConfigSchema:
        return ConfigSchema(
            (
                ConfigField(
                    key="instance.url",
                    value_type=str,
                    description="Remote payload URL",
                    ui=FieldUI(
                        label="Payload URL",
                        format="url",
                        placeholder="https://host/payload.bin",
                    ),
                ),
            )
        )

    def configure(self, ctx) -> PluginPlan:
        return PluginPlan(instance_values=instance_values, libraries=("wininet.lib",))


PLUGIN = UrlDeliveryPlugin()
