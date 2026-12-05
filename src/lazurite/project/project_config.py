import os, pyjson5
from collections.abc import Callable
from typing import Any

from lazurite.material import Material
from lazurite.material.shader_pass.shader_definition import ShaderPlatform
from lazurite.compiler.macro_define import MacroDefine


class ProjectConfig:
    macros: list[MacroDefine]
    platforms: list[ShaderPlatform]
    merge_source: list[str]
    include_patterns: list[str]
    exclude_patterns: list[str]
    include_search_paths: list[str]
    format_version_iteration: int

    def __init__(self) -> None:
        self.macros = []
        self.platforms = []
        self.merge_source = []
        self.include_patterns = ["*"]
        self.exclude_patterns = [".*", "_*"]
        self.include_search_paths = []
        self.format_version_iteration = None

    def read_json_file(self, path: str, profiles: list[str]):
        if not os.path.isfile(path):
            return
        with open(path) as f:
            json_data = pyjson5.load(f)
        project_folder = os.path.split(path)[0]

        properties: list[tuple[str, Callable[[Any]], Callable[[Any]]]] = [
            (
                "macros",
                self._set_macros,
                self._update_macros,
            ),
            (
                "platforms",
                self._set_platforms,
                self._update_platforms,
            ),
            (
                "merge_source",
                self._set_merge_source,
                self._update_merge_source,
            ),
            (
                "include_patterns",
                self._set_include_patterns,
                self._update_include_patterns,
            ),
            (
                "exclude_patterns",
                self._set_exclude_patterns,
                self._update_exclude_patterns,
            ),
            (
                "include_search_paths",
                lambda p: self._set_include_search_paths(p, project_folder),
                lambda p: self._update_include_search_paths(p, project_folder),
            ),
            (
                "format_version_iteration",
                self._set_format_version_iteration,
                self._update_format_version_iteration,
            ),
        ]
        updated_properties = {name: False for name, _, _ in properties}

        if "profiles" in json_data:
            json_profiles = json_data["profiles"]
            for profile in profiles:
                if profile not in json_profiles:
                    print(f'Warning: profile "{profile}" was not found!')
                    continue
                profile: dict = json_profiles[profile]

                self.format_version_iteration = profile.get(
                    "format_version_iteration", self.format_version_iteration
                )

                for property_name, value_setter, value_updater in properties:
                    if property_name in profile:
                        if updated_properties[property_name]:
                            value_updater(profile[property_name])
                        else:
                            value_setter(profile[property_name])
                            updated_properties[property_name] = True

        if "base_profile" in json_data:
            base_profile = json_data["base_profile"]

            for property_name, value_setter, _ in properties:
                if (
                    property_name in base_profile
                    and not updated_properties[property_name]
                ):
                    value_setter(base_profile[property_name])

        new_merge_source = []
        for merge_path in self.merge_source:
            merge_path = os.path.normpath(os.path.join(project_folder, merge_path))
            if (
                os.path.isfile(merge_path)
                and merge_path not in new_merge_source
                and merge_path.endswith((Material.EXTENSION, Material.JSON_EXTENSION))
            ):
                new_merge_source.append(merge_path)
            elif os.path.isdir(merge_path):
                for mat_dir in os.scandir(merge_path):
                    if (
                        mat_dir.is_file()
                        and mat_dir.path not in new_merge_source
                        and mat_dir.path.endswith(
                            (Material.EXTENSION, Material.JSON_EXTENSION)
                        )
                    ):
                        new_merge_source.append(mat_dir.path)
            else:
                print(f'Warning: merge path "{merge_path}" was not found')
        self.merge_source = new_merge_source

    # Set and update methods for all properties
    def _set_macros(self, value):
        self.macros = [MacroDefine.from_string(x) for x in value]

    def _update_macros(self, value):
        values_to_add = [MacroDefine.from_string(x) for x in value]
        self.macros.extend((item for item in values_to_add if item not in self.macros))

    def _set_platforms(self, value):
        self.platforms = [ShaderPlatform[x] for x in value]

    def _update_platforms(self, value):
        values_to_add = [ShaderPlatform[x] for x in value]
        self.platforms.extend(
            (item for item in values_to_add if item not in self.platforms)
        )

    def _set_merge_source(self, value):
        self.merge_source = value

    def _update_merge_source(self, value):
        values_to_add = value
        self.merge_source.extend(
            (item for item in values_to_add if item not in self.merge_source)
        )

    def _set_include_patterns(self, value):
        self.include_patterns = value

    def _update_include_patterns(self, value):
        values_to_add = value
        self.include_patterns.extend(
            (item for item in values_to_add if item not in self.include_patterns)
        )

    def _set_exclude_patterns(self, value):
        self.exclude_patterns = value

    def _update_exclude_patterns(self, value):
        values_to_add = value
        self.exclude_patterns.extend(
            (item for item in values_to_add if item not in self.exclude_patterns)
        )

    def _set_include_search_paths(self, value, project_folder: str):
        self.include_search_paths = [
            os.path.normpath(os.path.join(project_folder, x)) for x in value
        ]

    def _update_include_search_paths(self, value, project_folder: str):
        values_to_add = [
            os.path.normpath(os.path.join(project_folder, x)) for x in value
        ]
        self.include_search_paths.extend(
            (item for item in values_to_add if item not in self.include_search_paths)
        )

    def _set_format_version_iteration(self, value):
        self.format_version_iteration = value

    def _update_format_version_iteration(self, value):
        self.format_version_iteration = value
