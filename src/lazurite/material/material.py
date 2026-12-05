import pyjson5
import json
import os
from Crypto.Cipher import AES
from io import BytesIO

from lazurite.decompiler.macro_decompiler import InputVariant, restore_code
from lazurite.decompiler.varying_decompiler import (
    restore_varying,
    generate_varying_line,
)
from lazurite import util

from .uniform import Uniform
from .buffer import Buffer
from .shader_pass import Pass
from .platform import ShaderPlatform
from .stage import ShaderStage
from .shader_pass.shader_input import ShaderInput
from .encryption import EncryptionType
from .format_version import FormatVersion

MaterialVersion = int
LatestIteration = int


class Material:
    MAGIC = 168942106
    COMPILED_MATERIAL_DEFINITION = "RenderDragon.CompiledMaterialDefinition"
    INITIAL_VERSION = 22
    LATEST_VERSION = 28
    JSON_FORMAT_VERSION = 4
    EXTENSION = ".material.bin"
    JSON_EXTENSION = ".material.json"

    FORMAT_VERSIONS: dict[MaterialVersion, LatestIteration] = {
        22: 3,
        23: 0,
        25: 1,
        26: 2,
        28: 0,
    }

    version: int
    format_version_iteration: int
    name: str
    encryption: EncryptionType
    parent: str
    buffers: list[Buffer]
    uniforms: list[Uniform]
    uniform_overrides: dict[str, str]
    passes: list[Pass]

    _encryption_key: bytes
    _encryption_nonce: bytes

    def __init__(self):
        self.version = self.LATEST_VERSION
        self.format_version_iteration = -1
        self.name = ""
        self.encryption = EncryptionType.NONE
        self.parent = ""
        self.buffers = []
        self.uniforms = []
        self.uniform_overrides = {}
        self.passes = []

        self._encryption_key = b""
        self._encryption_nonce = b""

    def get_format_iteration_normalized(self):
        iteration = self.format_version_iteration

        if iteration < 0:
            iteration = max(0, iteration + self.FORMAT_VERSIONS[self.version] + 1)

        return iteration

    def _get_format_version(self):
        return FormatVersion(self.version, self.get_format_iteration_normalized())

    def read(self, file: BytesIO, format_iteration: int | None = None):
        """
        Loads material definition from a binary file-like object.

        `format_iteration` - which format sub-version to use.
        `None` (default) means auto-detect, by trying every version starting from latest until one of them works.
        Negative numbers count from the end of the versions, so `-1` means latest iteration.
        """

        self._validate_magic(file)
        self._validate_definition(file)
        self.version = util.read_ulonglong(file)
        self._validate_version()

        max_iteration = self.FORMAT_VERSIONS[self.version]
        if format_iteration is None:
            iterations_to_check = list(range(max_iteration, -1, -1))
        else:
            iteration = format_iteration
            if format_iteration < 0:
                iteration += max_iteration + 1
            iteration = max(0, min(max_iteration, iteration))
            iterations_to_check = [iteration]

        offset = file.tell()
        first_exception = None

        for iteration in iterations_to_check:
            self.format_version_iteration = iteration
            try:
                self._decrypt_and_read(file)
            except Exception as err:
                if first_exception is None:
                    first_exception = err
                file.seek(offset)
            else:
                return

        raise first_exception

    def _validate_magic(self, file: BytesIO):
        if self.MAGIC != util.read_ulonglong(file):
            raise Exception("Failed to match file magic")

    def _validate_definition(self, file: BytesIO):
        if util.read_string(file) != self.COMPILED_MATERIAL_DEFINITION:
            raise Exception("Failed to recognize file as material")

    def _validate_version(self):
        if not (self.INITIAL_VERSION <= self.version <= self.LATEST_VERSION):
            raise Exception(
                f"Unsupported material version: {self.version}, only versions between {self.INITIAL_VERSION} and {self.LATEST_VERSION} are supported"
            )

    def _decrypt_and_read(self, file: BytesIO):
        self.encryption = EncryptionType.read(file)

        if self.encryption == EncryptionType.SIMPLE_PASSPHRASE:
            self._encryption_key = util.read_array(file)
            self._encryption_nonce = util.read_array(file)

            cipher = AES.new(
                self._encryption_key,
                AES.MODE_GCM,
                self._get_truncated_nonce(),
            )
            file = BytesIO(cipher.decrypt(util.read_array(file)))

        elif self.encryption == EncryptionType.KEY_PAIR:
            raise Exception("Huh, how did we even get here?")

        self._read_remaining(file)

    def _read_remaining(self, file: BytesIO):
        format = self._get_format_version()

        self.name = util.read_string(file)
        self._read_parent(file)
        self._read_items(file, Buffer, self.buffers, util.read_ubyte, format)
        self._read_items(file, Uniform, self.uniforms, util.read_ushort, format)
        self.uniform_overrides.clear()
        if format.greater_or_equal(22, 3):
            self._read_uniform_overrides(file)
        self._read_items(file, Pass, self.passes, util.read_ushort, format)

        if format.greater_or_equal(28):
            self._read_and_resolve_bgfx_shaders(file)

        self._validate_magic(file)

    def _read_parent(self, file: BytesIO):
        self.parent = util.read_string(file) if util.read_bool(file) else ""

    def _read_items(
        self, file: BytesIO, item_type, item_list, read_count, format: FormatVersion
    ):
        count = read_count(file)
        item_list[:] = [item_type().read(file, format) for _ in range(count)]

    def _read_uniform_overrides(self, file: BytesIO):
        for _ in range(util.read_ushort(file)):
            uniform_name = util.read_string(file)
            override_id = util.read_string(file)

            self.uniform_overrides[uniform_name] = override_id

    def _read_and_resolve_bgfx_shaders(self, file: BytesIO):
        bgfx_shaders = [util.read_array(file) for _ in range(util.read_ulong(file))]

        for shader_pass in self.passes:
            for variant in shader_pass.variants:
                for shader in variant.shaders:
                    shader_bytes = BytesIO(bgfx_shaders[shader._bgfx_shader_index])
                    shader.bgfx_shader.read(shader_bytes, shader.platform, shader.stage)

    def write(self, file: BytesIO):
        """
        Writes material definition into a binary file-like object.
        """
        util.write_ulonglong(file, self.MAGIC)
        util.write_string(file, self.COMPILED_MATERIAL_DEFINITION)
        util.write_ulonglong(file, self.version)

        self.encryption.write(file)
        if self.encryption == EncryptionType.SIMPLE_PASSPHRASE:
            util.write_array(file, self._encryption_key)
            util.write_array(file, self._encryption_nonce)

            data = BytesIO()
            self._write_remaining(data)
            data.seek(0)
            data = data.read()
            cipher = AES.new(
                self._encryption_key,
                AES.MODE_GCM,
                self._get_truncated_nonce(),
            )
            util.write_array(file, cipher.encrypt(data))

        elif self.encryption == EncryptionType.KEY_PAIR:
            raise Exception("Huh, how did we even get here?")

        else:
            self._write_remaining(file)

    def _write_remaining(self, file: BytesIO):
        format = self._get_format_version()

        util.write_string(file, self.name)

        util.write_bool(file, bool(self.parent))
        if self.parent:
            util.write_string(file, self.parent)

        self._write_items(file, self.buffers, util.write_ubyte, format)
        self._write_items(file, self.uniforms, util.write_ushort, format)

        if format.greater_or_equal(22, 3):
            self._write_uniform_overrides(file)

        if format.greater_or_equal(28):
            bgfx_shaders = self._deduplicate_bgfx_shaders()

        self._write_items(file, self.passes, util.write_ushort, format)

        if format.greater_or_equal(28):
            util.write_ulong(file, len(bgfx_shaders))
            for shader in bgfx_shaders:
                util.write_array(file, shader)

        util.write_ulonglong(file, self.MAGIC)

    def _write_items(
        self, file: BytesIO, item_list: list, write_count, format: FormatVersion
    ):
        write_count(file, len(item_list))
        for item in item_list:
            item.write(file, format)

    def _write_uniform_overrides(self, file: BytesIO):
        util.write_ushort(file, len(self.uniform_overrides))
        for uniform_name, override_id in self.uniform_overrides.items():
            util.write_string(file, uniform_name)
            util.write_string(file, override_id)

    def _deduplicate_bgfx_shaders(self):
        bgfx_shaders: list[bytes] = []

        for shader_pass in self.passes:
            for variant in shader_pass.variants:
                for shader in variant.shaders:
                    shader_bytes = BytesIO()
                    shader.bgfx_shader.write(
                        shader_bytes, shader.platform, shader.stage
                    )
                    shader_bytes.seek(0)
                    shader_bytes = shader_bytes.read()

                    try:
                        index = bgfx_shaders.index(shader_bytes)
                    except ValueError:
                        index = len(bgfx_shaders)
                        bgfx_shaders.append(shader_bytes)

                    shader._bgfx_shader_index = index

        return bgfx_shaders

    def _get_truncated_nonce(self):
        return self._encryption_nonce[:12]

    def serialize_properties(self):
        """
        Returns a dictionary with encoded material properties.
        """
        return {
            "version": self.version,
            "format_version_iteration": self.get_format_iteration_normalized(),
            "name": self.name,
            "parent": self.parent,
            "buffers": [buffer.name for buffer in self.buffers],
            "uniforms": [uniform.name for uniform in self.uniforms],
            "uniform_overrides": self.uniform_overrides,
            "passes": [render_pass.name for render_pass in self.passes],
        }

    def store(self, name: str, path: str = ".", skip_shaders=False):
        """
        Stores material as a file structure.
        """
        material_dir = os.path.join(path, name)
        os.makedirs(material_dir)
        format = self._get_format_version()

        self._store_json(material_dir)
        self._store_items(material_dir, "buffers", self.buffers, format)
        self._store_items(material_dir, "uniforms", self.uniforms, format)
        self._store_items(material_dir, "passes", self.passes, format, skip_shaders)

    def _store_json(self, material_dir):
        json_path = os.path.join(material_dir, "material.json")
        with open(json_path, "w") as f:
            json.dump(self.serialize_properties(), f, indent=4)

    def _store_items(
        self,
        material_dir: str,
        subfolder: str,
        item_list: list,
        format: FormatVersion,
        skip_shaders=False,
    ):
        if item_list:
            subfolder_dir = os.path.join(material_dir, subfolder)
            os.mkdir(subfolder_dir)

            args = [True] if skip_shaders else []
            for item in item_list:
                item.store(format, subfolder_dir, *args)

    def serialize_minimal(self):
        """
        Returns a single minimal json dictionary with only material properties necessary for merge source.
        """
        flag_defs = self.get_flag_definitions()
        flag_defs = {x: list(y) for x, y in flag_defs.items()}
        for values in flag_defs.values():
            values.sort()

        input_defs: list[ShaderInput] = []
        for shader_pass in self.passes:
            for variant in shader_pass.variants:
                for shader in variant.shaders:
                    for shader_input in shader.inputs:
                        if shader_input not in input_defs:
                            input_defs.append(shader_input)

        input_defs.sort(
            key=lambda x: f"{x.name}_{x.semantic.index}_{x.semantic.sub_index}"
        )

        format = self._get_format_version()

        json = [
            self.JSON_FORMAT_VERSION,
            self.version,
            self.get_format_iteration_normalized(),
            self.name,
            self.parent,
            flag_defs,
            [i.serialize_minimal() for i in input_defs],
            [buffer.serialize_minimal() for buffer in self.buffers],
            [uniform.serialize_minimal() for uniform in self.uniforms],
            self.uniform_overrides,
            [
                render_pass.serialize_minimal(flag_defs, input_defs, format)
                for render_pass in self.passes
            ],
        ]
        return json

    def load_minimal(self, obj: list):
        """
        Loads minimal json.
        """
        format_version = obj[0]
        if format_version != self.JSON_FORMAT_VERSION:
            raise Exception(
                "Unsupported material.json format version: {format_version}! Re-generate material.json files using current Lazurite version"
            )
        self.version = obj[1]
        self.format_version_iteration = obj[2]
        self.name = obj[3]
        self.parent = obj[4]
        flag_defs = obj[5]
        input_defs = [ShaderInput().load_minimal(i) for i in obj[6]]

        format = self._get_format_version()

        self.buffers = [Buffer().load_minimal(i) for i in obj[7]]
        self.uniforms = [Uniform().load_minimal(i) for i in obj[8]]
        self.uniform_overrides = obj[9]
        self.passes = [
            Pass().load_minimal(i, flag_defs, input_defs, format) for i in obj[10]
        ]

    def store_minimal(self, name: str, path: str = "."):
        """
        Stores a single minimal json dictionary with only material properties necessary for merge source.
        """
        json_path = os.path.join(path, name + Material.JSON_EXTENSION)
        with open(json_path, "w") as f:
            json.dump(
                self.serialize_minimal(),
                f,
                separators=(",", ":"),
            )

    @classmethod
    def load_minimal_json(cls, path: str):
        """
        Creates a material definition from minimal json file at specified path.
        """
        if os.path.isfile(path):
            material = cls()
            with open(path) as f:
                material.load_minimal(pyjson5.load(f))
            return material
        else:
            raise Exception(
                f'Failed to load material json at "{path}", it\'s not a file'
            )

    @classmethod
    def load_bin_file(cls, path: str, format_iteration: int | None = None):
        """
        Creates a material definition from binary file at specified path.

        `format_iteration` - which format sub-version to use.
        `None` (default) means auto-detect, by trying every version starting from latest until one of them works.
        Negative numbers count from the end of the versions, so `-1` means latest iteration.
        """
        if os.path.isfile(path):
            material = cls()
            with open(path, "rb") as f:
                material.read(f, format_iteration)
            return material
        else:
            raise Exception(f'Failed to load material at "{path}", it\'s not a file')

    def load_unpacked_material(self, material_path: str):
        """
        Loads unpacked material by merging it with existing material.
        """
        material_json = {}
        material_json_path = os.path.join(material_path, "material.json")
        if os.path.isfile(material_json_path):
            with open(material_json_path) as f:
                material_json: dict = pyjson5.load(f)
        self.version = material_json.get("version", self.version)
        self._validate_version()

        self.format_version_iteration = material_json.get(
            "format_version_iteration", self.format_version_iteration
        )
        self.name = material_json.get("name", self.name)
        self.parent = material_json.get("parent", self.parent)

        self._load_folder(material_json, material_path, "buffers", self.buffers, Buffer)
        self._load_folder(
            material_json, material_path, "uniforms", self.uniforms, Uniform
        )
        self.uniform_overrides = material_json.get(
            "uniform_overrides", self.uniform_overrides
        )
        self._load_folder(material_json, material_path, "passes", self.passes, Pass)

    def _load_folder(
        self,
        material_json: dict,
        material_dir: str,
        item_name: str,
        items_list: list,
        constructor,
    ):
        item_names = (
            material_json[item_name]
            if item_name in material_json
            else [item.name for item in items_list]
        )
        folder_path = os.path.join(material_dir, item_name)

        # Read all json files in the folder.
        item_definitions = self._read_item_definitions(folder_path)

        new_items = []
        for name in item_names:
            # Find existing item in the list by name, otherwise create new one.
            item_object = next(
                (item for item in items_list if item.name == name), constructor()
            )
            item_object.name = name
            if name in item_definitions:
                item_object.load(item_definitions[name], folder_path)
            new_items.append(item_object)

        if item_name not in material_json:
            for name, value in item_definitions.items():
                if name in item_names:
                    continue

                new_items.append(constructor().load(value, folder_path))

        items_list[:] = new_items

    def _read_item_definitions(self, folder_path: str):
        item_definitions = {}
        if not os.path.isdir(folder_path):
            return item_definitions
        for file_name in os.listdir(folder_path):
            file_path = os.path.join(folder_path, file_name)
            if not os.path.isfile(file_path) or not file_name.endswith(".json"):
                continue

            with open(file_path) as f:
                definition: dict = pyjson5.load(f)

            if "name" in definition:
                item_definitions[definition["name"]] = definition
            else:
                item_definitions[file_name.removesuffix(".json")] = definition

        return item_definitions

    def label(self):
        """
        Adds comments with information about material into shader code.
        Only for plain text shaders like ESSL, GLSL or Metal.
        """
        for shader_pass in self.passes:
            shader_pass.label(self.name)

    def restore_varying_def(self, search_timeout: float = 10):
        """
        Attempts to restore varying.def.sc file. Works for any platforms.
        """
        permutations: list[InputVariant] = []
        for p in self.passes:
            per_pass_inputs: dict[
                ShaderPlatform, dict[ShaderStage, list[ShaderInput]]
            ] = {}
            for v in p.variants:
                for s in v.shaders:
                    if s.platform not in per_pass_inputs:
                        per_pass_inputs[s.platform] = {}
                    if s.stage not in per_pass_inputs[s.platform]:
                        per_pass_inputs[s.platform][s.stage] = []
                    input_list = per_pass_inputs[s.platform][s.stage]
                    for i in s.inputs:
                        if i not in input_list:
                            input_list.append(i)

            for platform, stage_dict in per_pass_inputs.items():
                vertex_attributes = []
                fragment_varyings = []
                instance_data = []
                for stage, inputs in stage_dict.items():
                    inputs.sort(key=lambda x: x.name)
                    for i in inputs:
                        is_instance_data, line = generate_varying_line(i, stage)

                        # This shouldn't ever happen.
                        if len([0 for x in inputs if x.name == i.name]) != 1:
                            line += " // ?"

                        if is_instance_data:
                            instance_data.append(line)
                        elif stage == ShaderStage.Vertex:
                            vertex_attributes.append(line)
                        else:
                            fragment_varyings.append(line)
                blocks = []
                if vertex_attributes:
                    blocks.append("\n".join(vertex_attributes))
                if instance_data:
                    blocks.append("\n".join(instance_data))
                if fragment_varyings:
                    blocks.append("\n".join(fragment_varyings))
                if not blocks:
                    continue
                text = "\n\n".join(blocks)
                flags = {"pass": p.name, f"f_platform": platform.name}
                permutations.append(InputVariant(flags, text))
        if not permutations:
            return ""

        return restore_varying(permutations, search_timeout)

    def restore_shaders(
        self,
        platforms: set[ShaderPlatform],
        stages: set[ShaderStage],
        split_passes=False,
        merge_stages=False,
        process_shaders=False,
        search_timeout: float = 10,
    ) -> list[tuple[ShaderPlatform, ShaderStage, str, str]]:
        """
        Attempts to combine shader permutations into one shader (essl, glsl or metal only only).
        """

        if not self.passes:
            return []

        flag_definition: dict[str, set[str] | list[str]] = {}
        passes: list[str] = []

        restored_shaders: list[tuple[ShaderPlatform, ShaderStage, str, str]] = []

        for p in self.passes:
            passes.append(p.name)
            for key, values in p.flag_domain.items():
                value = values[0]  # TODO: Refactor this
                if key in flag_definition:
                    flag_definition[key].add(value)
                else:
                    flag_definition[key] = {value}
            for v in p.variants:
                for key, value in v.flags.items():
                    if key in flag_definition:
                        flag_definition[key].add(value)
                    else:
                        flag_definition[key] = {value}
        passes.sort()
        key_list = list(flag_definition.keys())
        key_list.sort()
        flag_definition = {name: flag_definition[name] for name in key_list}
        for name, values in flag_definition.items():
            values = list(values)
            values.sort()
            flag_definition[name] = values

        for platform in platforms:
            shader_definitions: dict[str, dict[ShaderStage, list[InputVariant]]] = {}
            for shader_pass in self.passes:
                for variant in shader_pass.variants:
                    for shader in variant.shaders:
                        if shader.platform != platform or shader.stage not in stages:
                            continue

                        if shader_pass.name not in shader_definitions:
                            shader_definitions[shader_pass.name] = {}
                        if shader.stage not in shader_definitions[shader_pass.name]:
                            shader_definitions[shader_pass.name][shader.stage] = []
                        code_list = shader_definitions[shader_pass.name][shader.stage]

                        flags = {}
                        if not split_passes:
                            flags["pass"] = shader_pass.name
                        if merge_stages:
                            stage = shader.stage
                            if stage == ShaderStage.Unknown:
                                stage = ShaderStage.Fragment
                            flags["BGFX_SHADER_TYPE_"] = stage.name.upper()
                        for key, value in variant.flags.items():
                            flags["f_" + key] = value

                        code = shader.bgfx_shader.shader_bytes.decode()
                        code_list.append(InputVariant(flags, code))
            if not shader_definitions:
                continue

            if merge_stages:
                for _, stage_dict in shader_definitions.items():
                    merged_list = []
                    for _, code_list in stage_dict.items():
                        merged_list.extend(code_list)
                    stage_dict.clear()
                    stage_dict[ShaderStage.Fragment] = merged_list
            if not split_passes:
                merged_dict: dict[ShaderStage, list[InputVariant]] = {}
                for _, stage_dict in shader_definitions.items():
                    for stage, code_list in stage_dict.items():
                        if stage not in merged_dict:
                            merged_dict[stage] = []
                        merged_dict[stage].extend(code_list)
                shader_definitions.clear()
                shader_definitions[self.passes[0].name] = merged_dict

            for shader_pass, stage_dict in shader_definitions.items():
                for stage, code_list in stage_dict.items():
                    macros, code = restore_code(
                        code_list,
                        process_shaders=process_shaders,
                        search_timeout=search_timeout,
                    )
                    # BGFX macros are always defined as either 0 or 1.
                    for stage_name in {"FRAGMENT", "VERTEX", "COMPUTE"}:
                        stage_name = f"BGFX_SHADER_TYPE_{stage_name}"
                        code = (
                            code.replace(f"#ifdef {stage_name}", f"#if {stage_name}")
                            .replace(f"#ifndef {stage_name}", f"#if !{stage_name}")
                            .replace(f"defined({stage_name})", f"{stage_name}")
                        )

                    comment_data = {"Available Macros": []}
                    if passes:
                        comment_data["Passes"] = []
                        for pass_name in passes:
                            pass_name = util.generate_pass_name_macro(pass_name)
                            if pass_name not in macros:
                                pass_name += " (not used)"

                            comment_data["Passes"].append(pass_name)

                    if flag_definition:
                        for flag_name, values in flag_definition.items():
                            comment_data[flag_name] = []
                            for flag_value in values:
                                flag = util.generate_flag_name_macro(
                                    flag_name, flag_value, False
                                )
                                if flag not in macros:
                                    flag += " (not used)"
                                comment_data[flag_name].append(flag)

                    comment_data["Available Resources"] = []
                    if self.buffers:
                        buffers = self.buffers.copy()
                        buffers.sort(key=lambda b: b.name)
                        comment_data["Buffers"] = [b.format_to_glsl() for b in buffers]

                    if self.uniforms:
                        uniforms = self.uniforms.copy()
                        uniforms.sort(key=lambda u: u.name)
                        comment_data["Uniforms"] = [
                            u.format_to_glsl() for u in uniforms
                        ]

                    comment = util.generate_shader_header_comment(comment_data)

                    code = util.insert_header_comment(code, comment)

                    restored_shaders.append((platform, stage, shader_pass, code))

        return restored_shaders

    def sort_variants(self):
        """
        Sorts variants and flags within each variant, useful for diffing.
        """
        for shader_pass in self.passes:
            shader_pass.sort_variants()

    def get_platforms(self):
        """
        Returns available platforms within the material.
        """
        platforms: set[ShaderPlatform] = set()
        for shader_pass in self.passes:
            platforms.update(shader_pass.get_platforms())

        return platforms

    def get_stages(self):
        """
        Returns available stages within the material.
        """
        stages: set[ShaderStage] = set()
        for shader_pass in self.passes:
            stages.update(shader_pass.get_stages())

        return stages

    def merge_variants(self, other: "Material"):
        """
        Merges variants and passes of different materials.
        Useful when creating a single material for multiple platforms.
        """
        for other_pass in other.passes:
            this_pass = next(
                (p for p in self.passes if p.name == other_pass.name), None
            )
            if this_pass is None:
                self.passes.append(other_pass)
            else:
                this_pass.merge_variants(other_pass)

    def get_flag_definitions(self):
        """
        Returns a dict of all possible flag keys and their values.
        """
        definitions: dict[str, set[str]] = {}
        for shader_pass in self.passes:
            pass_defs = shader_pass.get_flag_definitions()
            for key, value in pass_defs.items():
                if key not in definitions:
                    definitions[key] = set()
                definitions[key].update(value)
        return definitions

    def add_platforms(self, platforms: set[ShaderPlatform]):
        for shader_pass in self.passes:
            shader_pass.add_platforms(platforms)

    def remove_platforms(self, platforms: set[ShaderPlatform]):
        for shader_pass in self.passes:
            shader_pass.remove_platforms(platforms)
