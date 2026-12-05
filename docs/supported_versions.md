# Supported Versions

This page documents `.material.bin` file format versions supported by Lazurite - material version number, version iteration and which Bedrock release and preview versions it applies to.

## How Material Versioning Works

`material.bin` files only store format version as a single integer, for example `22`, `23`, `25` or `26`.
However, Bedrock is not very consistent with when it increments version numbers - sometimes there are changes to the material format that don't have a dedicated format version.

To further distinguish between different formats with the same format version number, lazurite introduces another level to the material versioning - **format version iteration**.
You can think of format version number and format version iteration as MAJOR and MINOR version numbers, from [semantic versioning](https://semver.org/). Format iteration is not stored in the `material.bin`, instead
it is either automatically determined by lazurite or provided by the user with `--format-iteration` CLI argument or `format_version_iteration` [project config](project.md#projectjson) setting.

When format version iteration is not specified by the user, lazurite attempts to determine it automatically by trying to read the `material.bin` file with every iteration of the material's format version starting from latest,
until one of them doesn't produce an error. This system is not perfect and has its downsides - reading materials multiple times takes time, so older format iterations take longer to parse and
sometimes certain material files can be parsed with multiple format version iterations so automatic format iteration determination may not be fully accurate as in such cases it always assumes
the latest version iteration that parses without errors. In most cases when simply compiling shaders this is not an issue, however in some very specific and advanced use cases,
ambiguous format version iteration or longer parsing times may be an issue which is why there is always an option to specify format iteration of the input materials in the CLI or project config.

When specifying material format version iteration via CLI, project config or Python API, you may use negative numbers. Just like with array indexing in some programming languages, negative numbers allow you to select format
version iterations starting from the latest version, instead of the initial. For example, iteration of `-1` will select the latest available version iteration, while `-2` will select iteration just before the latest one.

## Format Versions

In the table below, **Format Version** column has the form `VERSION.ITERATION` where `VERSION` is material format version that is stored in the `material.bin` file and `ITERATION` is format version iteration that isn't stored in the material.

| Format Version | Initial Preview | Initial Release |
| -------------- | --------------- | --------------- |
| `22.0`         | ?               | ?               |
| `22.1`         | `1.21.20.22`    | `1.21.20.03`    |
| `22.2`         | `1.21.30.21`    | `1.21.30.03`    |
| `22.3`         | `1.21.110.20 `  | `1.21.111.1`    |
| `23.0`         | `1.26.0.23`     | `1.26.0.2`      |
| `25.0`         | `1.26.10.20`    | `1.26.10.4`     |
| `25.1`         | `1.26.40.30`    | `1.26.40.5 `    |
| `26.0`         | `1.26.50.25`    | `1.26.50.4`     |
| `26.1`         | `1.26.60.22`    | `N/A`           |
| `26.2`         | `1.26.60.28`    | `1.26.60.4`     |
| `28.0`         | `1.27.0.20`     | -               |

Support for even older format versions may be added in the future.
