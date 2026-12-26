from . import curseforge, modrinth

_PROVIDERS = {
    "modrinth": modrinth,
    "curseforge": curseforge,
}


def get_provider(source: str):
    # Preserve the API's Modrinth fallback for unrecognized sources.
    return _PROVIDERS.get(source.lower(), modrinth)
