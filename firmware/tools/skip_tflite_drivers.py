# The TensorFlowLite_ESP32 library ships display/bus drivers (bus/, screen/) that use the legacy
# driver/i2s.h, which is not in Arduino-ESP32 3.x. This firmware does not use them, so skip them in the build.
Import("env")


def skip_unused(node):
    path = node.get_path().replace("\\", "/")
    if "/TensorFlowLite_ESP32/" in path and ("/bus/" in path or "/screen/" in path):
        return None
    return node


env.AddBuildMiddleware(skip_unused)
