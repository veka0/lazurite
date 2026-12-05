import json, os
from io import BytesIO
from enum import Enum

from lazurite import util
from .precision import Precision
from .format_version import FormatVersion


class TextureFilter(Enum):
    Point = 0
    Bilinear = 1


class TextureWrap(Enum):
    Clamp = 0
    Repeat = 1


class SamplerState:
    filter: TextureFilter
    wrapping: TextureWrap

    def __init__(self, value=0) -> None:
        if not 0 <= value <= 3:
            raise Exception(
                f"Sampler state intrinsic value {value} is outside of accepted range!"
            )

        self.filter = TextureFilter(value & 1)
        self.wrapping = TextureWrap((value >> 1) & 1)

    def get_value(self):
        return self.filter.value | self.wrapping.value << 1


class BufferAccess(Enum):
    undefined = 0
    readonly = 1
    writeonly = 2
    readwrite = 3


class BufferType(Enum):
    texture2D = 0
    texture2DArray = 1
    external2D = 2  # ?
    texture3D = 3  # ?
    textureCube = 4
    textureCubeArray = 5
    structBuffer = 6
    rawBuffer = 7
    accelerationStructure = 8  # ?
    shadow2D = 9
    shadow2DArray = 10
    # unknown = 11  # ?

    # ? -> never observed in-game

    def to_glsl_syntax(self, format=""):
        g = format[0] if format in ("uint", "int") else ""

        return {
            BufferType.texture2D: f"{g}sampler2D",
            BufferType.texture2DArray: f"{g}sampler2DArray",
            BufferType.external2D: self.name,  # ?
            BufferType.texture3D: f"{g}sampler3D",
            BufferType.textureCube: f"{g}samplerCube",
            BufferType.textureCubeArray: f"{g}samplerCubeArray",
            BufferType.structBuffer: self.name,  # ?
            BufferType.rawBuffer: self.name,  # ?
            BufferType.accelerationStructure: "accelerationStructureEXT",
            BufferType.shadow2D: f"sampler2DShadow",
            BufferType.shadow2DArray: f"sampler2DArrayShadow",
        }[self]


class Buffer:
    class CustomTypeInfo:
        struct: str
        size: int

        def __init__(self, struct="", size=0):
            self.struct = struct
            self.size = size

    name: str
    register_slot: int
    access: BufferAccess
    precision: Precision
    unordered_access: bool
    type: BufferType
    texture_format: str
    slot_count: int
    binding_slot: int
    unknown: int
    sampler_state: SamplerState | None
    default_texture: str
    texture_path: str
    custom_type_info: CustomTypeInfo | None

    def __init__(self):
        self.name = ""
        self.register_slot = 0
        self.access = BufferAccess.readonly
        self.precision = Precision.lowp
        self.unordered_access = False
        self.type = BufferType.texture2D
        self.texture_format = ""
        self.slot_count = 1
        self.binding_slot = 0
        self.unknown = 0
        self.sampler_state = None
        self.default_texture = ""
        self.texture_path = ""
        self.custom_type_info = None

    def read(self, file: BytesIO, format: FormatVersion):
        self.name = util.read_string(file)
        self.register_slot = util.read_ushort(file)
        self.access = BufferAccess(util.read_ubyte(file))  # 1 2 3
        self.precision = Precision(util.read_ubyte(file))  # 0 2
        self.unordered_access = util.read_bool(file)
        self.type = BufferType(util.read_ubyte(file))  # 0 - 9
        # Values according to bgfx_compute.sh: (empty string) r32ui rg32ui rgba32ui r32f r16f rg16f rgba16f rgba8 rg8 r8 rgba32f float int uint
        self.texture_format = util.read_string(file)
        self.slot_count = util.read_ulong(file)
        self.binding_slot = util.read_ubyte(file)

        if format.greater_or_equal(26, 1):
            self.unknown = util.read_ulong(file)

        if format.greater_or_equal(22, 1) and util.read_bool(file):
            self.sampler_state = SamplerState(util.read_ubyte(file))

        if util.read_bool(file):
            self.default_texture = util.read_string(file)  # white
        else:
            self.default_texture = ""

        if util.read_bool(file):
            self.texture_path = util.read_string(file)

        if util.read_bool(file):  # CustomTypeInfo
            self.custom_type_info = self.CustomTypeInfo(
                util.read_string(file), util.read_ulong(file)
            )

        return self

    def write(self, file: BytesIO, format: FormatVersion):
        util.write_string(file, self.name)
        util.write_ushort(file, self.register_slot)
        util.write_ubyte(file, self.access.value)
        util.write_ubyte(file, self.precision.value)
        util.write_bool(file, self.unordered_access)
        util.write_ubyte(file, self.type.value)
        util.write_string(file, self.texture_format)
        util.write_ulong(file, self.slot_count)
        util.write_ubyte(file, self.binding_slot)

        if format.greater_or_equal(26, 1):
            util.write_ulong(file, self.unknown)

        if format.greater_or_equal(22, 1):
            util.write_bool(file, self.sampler_state is not None)
            if self.sampler_state is not None:
                util.write_ubyte(file, self.sampler_state.get_value())

        util.write_bool(file, self.default_texture != "")
        if self.default_texture != "":
            util.write_string(file, self.default_texture)

        util.write_bool(file, self.texture_path != "")
        if self.texture_path != "":
            util.write_string(file, self.texture_path)

        util.write_bool(file, self.custom_type_info is not None)
        if self.custom_type_info is not None:
            util.write_string(file, self.custom_type_info.struct)
            util.write_ulong(file, self.custom_type_info.size)

        return self

    def serialize_properties(self):
        obj = {
            "name": self.name,
            "register_slot": self.register_slot,
            "binding_slot": self.binding_slot,
            "type": self.type.name,
            "precision": self.precision.name,
            "access": self.access.name,
            "texture_format": self.texture_format,
            "default_texture": self.default_texture,
            "unordered_access": self.unordered_access,
            "slot_count": self.slot_count,
            "texture_path": self.texture_path,
            "unknown": self.unknown,
            "sampler_state": {},
            "custom_type_info": {},
        }
        if self.custom_type_info:
            obj["custom_type_info"]["struct"] = self.custom_type_info.struct
            obj["custom_type_info"]["size"] = self.custom_type_info.size

        if self.sampler_state:
            obj["sampler_state"]["filter"] = self.sampler_state.filter.name
            obj["sampler_state"]["wrapping"] = self.sampler_state.wrapping.name

        return obj

    def store(self, format: FormatVersion, path: str = "."):
        with open(os.path.join(path, f"{self.name}.json"), "w") as f:
            json.dump(self.serialize_properties(), f, indent=4)

        return self

    def serialize_minimal(self):
        obj = [
            self.name,
            self.register_slot,
            self.binding_slot,
            self.type.value,
            self.precision.value,
            self.access.value,
            self.texture_format,
            self.default_texture,
            int(self.unordered_access),
            self.slot_count,
            self.texture_path,
            self.unknown,
            self.sampler_state.get_value() if self.sampler_state else -1,
        ]
        if self.custom_type_info != None:
            obj.append(self.custom_type_info.struct)
            obj.append(self.custom_type_info.size)

        return obj

    def load_minimal(self, object: list):
        self.name = object[0]
        self.register_slot = object[1]
        self.binding_slot = object[2]
        self.type = BufferType(object[3])
        self.precision = Precision(object[4])
        self.access = BufferAccess(object[5])
        self.texture_format = object[6]
        self.default_texture = object[7]
        self.unordered_access = bool(object[8])
        self.slot_count = object[9]
        self.texture_path = object[10]
        self.unknown = object[11]
        self.sampler_state = SamplerState(object[12]) if object[12] != -1 else None

        if len(object) > 13:
            self.custom_type_info = Buffer.CustomTypeInfo(object[13], object[14])
        return self

    def load(self, object: dict, path: str):
        self.name = object.get("name", self.name)
        self.register_slot = object.get("register_slot", self.register_slot)
        self.access = BufferAccess[object.get("access", self.access.name)]
        self.precision = Precision[object.get("precision", self.precision.name)]
        self.unordered_access = object.get("unordered_access", self.unordered_access)
        self.type = BufferType[object.get("type", self.type.name)]
        self.texture_format = object.get("texture_format", self.texture_format)
        self.slot_count = object.get("slot_count", self.slot_count)
        self.texture_path = object.get("texture_path", self.texture_path)
        self.binding_slot = object.get("binding_slot", self.binding_slot)
        self.unknown = object.get("unknown", self.unknown)
        self.default_texture = object.get("default_texture", self.default_texture)

        if "custom_type_info" in object:
            obj = object["custom_type_info"]
            if len(obj) > 0:
                if not self.custom_type_info:
                    self.custom_type_info = self.CustomTypeInfo()

                self.custom_type_info.struct = obj.get(
                    "struct", self.custom_type_info.struct
                )
                self.custom_type_info.size = obj.get("size", self.custom_type_info.size)
            else:
                self.custom_type_info = None

        if "sampler_state" in object:
            obj = object["sampler_state"]
            if len(obj) > 0:
                if not self.sampler_state:
                    self.sampler_state = SamplerState()

                self.sampler_state.filter = TextureFilter[
                    obj.get("filter", self.sampler_state.filter.name)
                ]
                self.sampler_state.wrapping = TextureWrap[
                    obj.get("wrapping", self.sampler_state.wrapping.name)
                ]
            else:
                self.sampler_state = None

        return self

    def format_to_glsl(self):
        if self.type in (BufferType.structBuffer, BufferType.rawBuffer):
            if (
                self.access in (BufferAccess.readonly, BufferAccess.writeonly)
                and self.type is BufferType.rawBuffer
            ):
                return f"layout(binding = {self.register_slot}, std430) {self.access.name} buffer s_{self.name}Buffer {{ {self.custom_type_info.struct} s_{self.name}[]; }};"
            else:
                return f"layout(binding = {self.register_slot}, std430) buffer s_{self.name}Buffer {{ {self.custom_type_info.struct} s_{self.name}[]; }};"

        return f"uniform {self.precision.name} {self.type.to_glsl_syntax(self.texture_format)} s_{self.name};"
