"""
To fetch javascript files for local development
"""

import hashlib
import re
from pathlib import Path

import requests

# SHA-256 of the bytes as downloaded, so a compromised CDN cannot inject code.
files = {
    "htmx-preload.js": (
        "https://unpkg.com/htmx-ext-preload@2.1.0/preload.js",
        "cd1ecfeb82b19bce8ac54a445158fdb5565770d8567cbeb60952011181c9d3ad",
    ),
    "htmx.js": (
        "https://unpkg.com/htmx.org@2.0.4/dist/htmx.min.js",
        "e209dda5c8235479f3166defc7750e1dbcd5a5c1808b7792fc2e6733768fb447",
    ),
    "alpine.js": (
        "https://cdn.jsdelivr.net/npm/alpinejs@3.17.6/dist/cdn.min.js",
        "ec12bbfe1107631b4947819a300ba3a10d648ce440902b66e791f97c044c23fe",
    ),
    # Unminified package files: jsDelivr's on-the-fly minified output can change.
    "toastify.js": (
        "https://cdn.jsdelivr.net/npm/toastify-js@1.12.0/src/toastify.js",
        "42dd6d2bfdd7153d1a702b2b45e468b7c85eec7426bb1e72938397d9a5db396e",
    ),
    "toastify.css": (
        "https://cdn.jsdelivr.net/npm/toastify-js@1.12.0/src/toastify.css",
        "dd168487b6e8ca4141ec79f407deace9c18ee7dcbd50a06f968fb009e3c89fec",
    ),
}

# jsDelivr rewrites sourceMappingURL to /sm/<hash>.map, which only exists on
# their CDN. Served locally that URL 404s, so drop the reference.
source_map_reference = re.compile(r"\n?//# sourceMappingURL=\S*\s*$")


def fetch_scripts(debug: bool) -> None:
    root = Path("static")

    if debug:
        if all((root / file_name).exists() for file_name in files):
            return

        contents: dict[str, str] = {}
        for file_name, (url, sha256) in files.items():
            response = requests.get(url, timeout=30)
            if not response.ok:
                raise RuntimeError(
                    f"Failed to fetch {file_name} from {url}. Status code: {response.status_code}"
                )
            if hashlib.sha256(response.content).hexdigest() != sha256:
                raise RuntimeError(f"SHA-256 mismatch for {file_name} from {url}")
            contents[file_name] = source_map_reference.sub(
                "", response.content.decode()
            )

        for file_name, content in contents.items():
            with open(root / file_name, "w") as f:
                f.write(content)

    else:
        for file_name in files:
            if not (root / file_name).exists():
                raise FileNotFoundError(
                    f"{file_name} must be present in static directory for production. This is most likely an error with the docker image."
                )


if __name__ == "__main__":
    fetch_scripts(True)
