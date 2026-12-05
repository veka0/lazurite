from ..platform import ShaderPlatform
from ..format_version import FormatVersion


class SupportedPlatforms:
    platforms: dict[ShaderPlatform, bool]

    def __init__(self) -> None:
        self.platforms = {platform: True for platform in ShaderPlatform}

    def _validate_bit_string(self, platforms_bit_string: str, length: int) -> str:
        if any(c not in "01" for c in platforms_bit_string):
            raise Exception(
                f'Error: Invalid characters in the supported platforms bit field "{platforms_bit_string}"'
            )
        if len(platforms_bit_string) != length:
            # The game does technically allow for platform bit string to have arbitrary size
            # and it simply trims the excess or extends it with 0s to the right size, however
            # for the purposes of identifying format version iterations we are treating length mismatch
            # as an error. If this ever becomes problematic, a different approach can be utilized in the future.
            raise Exception(
                f"Error: Platform bit string of unexpected size {len(platforms_bit_string)} (expected {length})"
            )
        return platforms_bit_string

    def _format_bit_string(self, platforms_bit_string: str, length: int):
        # Truncate at the end if platform string is too long.
        platforms_bit_string = platforms_bit_string[:length]

        # In case the length is less than required, add leading zeros.
        platforms_bit_string = platforms_bit_string.zfill(length)

        return platforms_bit_string

    def parse_bit_string(self, platforms_bit_string: str, format: FormatVersion):
        platform_list = ShaderPlatform.get_list(format)
        length = len(platform_list)

        platforms_bit_string = self._validate_bit_string(platforms_bit_string, length)
        platforms_bit_string = self._format_bit_string(platforms_bit_string, length)

        for platform, bit in zip(platform_list, platforms_bit_string):
            self.platforms[platform] = bit == "1"

        return self

    def get_bit_string(self, format: FormatVersion) -> str:
        return "".join(
            "1" if self.platforms[p] else "0" for p in ShaderPlatform.get_list(format)
        )

    def load(self, json_data: dict[str, bool]):
        for key, value in json_data.items():
            self.platforms[ShaderPlatform[key]] = value

    def serialize(self, format: FormatVersion):
        return {p.name: self.platforms[p] for p in ShaderPlatform.get_list(format)}
