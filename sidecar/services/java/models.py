from dataclasses import dataclass
from typing import TypedDict

SUPPORTED_JAVA_MAJORS = (8, 17, 21, 25)


class JavaInfo(TypedDict):
    path: str
    version_string: str
    major: int
    arch: str


class JavaInstall(JavaInfo):
    source: str


@dataclass(frozen=True)
class DownloadSource:
    label: str
    url: str
    size: int = 0
    sha256: str = ''
