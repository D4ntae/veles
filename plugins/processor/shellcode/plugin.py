from buildtools.plugins import ProcessorPlugin


class ShellcodeProcessorPlugin(ProcessorPlugin):
    supported_payload_types = ("shellcode",)


PLUGIN = ShellcodeProcessorPlugin()
