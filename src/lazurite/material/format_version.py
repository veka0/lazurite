from dataclasses import dataclass


@dataclass
class FormatVersion:
    version: int  # Major version, stored in the material
    iteration: int  # Minor version, not stored in the material

    def greater_or_equal(self, version: int, iteration: int = 0):
        return self.version > version or (
            self.version == version and self.iteration >= iteration
        )
