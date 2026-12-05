from io import BytesIO

from lazurite import util
from ..platform import ShaderPlatform
from ..stage import ShaderStage
from .bgfx_shader import BgfxShader
from .shader_input import ShaderInput
from ..format_version import FormatVersion
import copy


class ShaderDefinition:
    stage: ShaderStage
    platform: ShaderPlatform
    inputs: list[ShaderInput]
    hash: int
    bgfx_shader: BgfxShader

    _bgfx_shader_index: int

    def __init__(self) -> None:
        self.stage = ShaderStage.Unknown
        self.platform = ShaderPlatform.Unknown
        self.inputs = []
        self.hash = 0
        self.bgfx_shader = BgfxShader()

        self._bgfx_shader_index = None

    def read(self, file: BytesIO, format: FormatVersion):
        if format.greater_or_equal(28):
            self.stage = ShaderStage(util.read_ubyte(file))
            self.platform = ShaderPlatform.from_value(util.read_ubyte(file), format)
        else:
            self.stage = ShaderStage[util.read_string(file)]
            self.platform = ShaderPlatform[util.read_string(file)]

            stage_index = util.read_ubyte(file)
            if self.stage.value != stage_index:
                raise Exception(
                    f'Stage name "{self.stage.name}" and index "{stage_index}" do not match! Index "{self.stage.value}" was expected.'
                )

            platform_index = util.read_ubyte(file)
            if self.platform.get_value(format) != platform_index:
                raise Exception(
                    f'Platform name "{self.platform.name}" and index "{platform_index}" do not match! Index "{self.platform.get_value(format)}" was expected.'
                )

        self.inputs = [ShaderInput().read(file) for _ in range(util.read_ushort(file))]
        self.hash = util.read_ulonglong(file)

        if format.greater_or_equal(28):
            self._bgfx_shader_index = util.read_ulong(file)
        else:
            bgfx_shader_bytes = BytesIO(util.read_array(file))
            self.bgfx_shader.read(bgfx_shader_bytes, self.platform, self.stage)

        return self

    def write(self, file: BytesIO, format: FormatVersion):
        if not format.greater_or_equal(28):
            util.write_string(file, self.stage.name)
            util.write_string(file, self.platform.get_name(format))

        util.write_ubyte(file, self.stage.value)
        util.write_ubyte(file, self.platform.get_value(format))

        util.write_ushort(file, len(self.inputs))
        for inp in self.inputs:
            inp.write(file)

        util.write_ulonglong(file, self.hash)

        if format.greater_or_equal(28):
            util.write_ulong(file, self._bgfx_shader_index)
        else:
            bgfx_shader = BytesIO()
            self.bgfx_shader.write(bgfx_shader, self.platform, self.stage)
            bgfx_shader.seek(0)
            util.write_array(file, bgfx_shader.read())

        return self

    def get_shader_file_name(self, index: int):
        return f"{index}.{self.platform.name}.{self.stage.name}.{self.platform.file_extension()}"

    def serialize_properties(self, index: int):
        obj = {}
        if index != None:
            obj["file_name"] = self.get_shader_file_name(index)
        obj["stage"] = self.stage.name
        obj["platform"] = self.platform.name
        obj["inputs"] = [
            shaderInput.serialize_properties() for shaderInput in self.inputs
        ]
        obj["hash"] = self.hash
        obj["bgfx_shader"] = self.bgfx_shader.serialize_properties()
        return obj

    def serialize_minimal(self, input_definitions: list[ShaderInput]):
        return [
            self.stage.value,
            self.platform.value,
            [input_definitions.index(i) for i in self.inputs],
        ]

    def load_minimal(
        self,
        object: list,
        input_definitions: list[ShaderInput],
    ):
        self.stage = ShaderStage(object[0])
        self.platform = ShaderPlatform(object[1])
        self.inputs = [copy.deepcopy(input_definitions[i]) for i in object[2]]
        return self

    def load(self, object: dict, path: str):
        self.stage = ShaderStage[object["stage"]]
        self.platform = ShaderPlatform[object["platform"]]
        self.inputs = [ShaderInput().load(inp) for inp in object["inputs"]]
        self.hash = object["hash"]
        self.bgfx_shader = BgfxShader().load(object, path)
        return self

    def label(
        self,
        material_name: str,
        pass_name: str,
        variant_index: int,
        is_supported: bool,
        flags: dict,
    ):
        if not any(
            self.platform.name.startswith(platform_prefix)
            for platform_prefix in ["ESSL", "GLSL", "Metal"]
        ):
            return self

        comment = (
            "// Shader Information:\n"
            f"// - Name: {material_name}\n"
            f"// - Pass: {pass_name}\n"
            f"// - Platform: {self.platform.name}\n"
            f"// - Stage: {self.stage.name}\n"
            f"// - Variant: {variant_index}\n"
            f"// - Variant Supported: {is_supported}\n"
        )

        if flags:
            comment += "// - Variant Flags: \n"
            comment += "\n".join(
                [f"//    - {flag}: {value}" for flag, value in flags.items()]
            )

        code = self.bgfx_shader.shader_bytes.decode()
        code = util.insert_header_comment(code, comment)
        self.bgfx_shader.shader_bytes = code.encode()

        return self
