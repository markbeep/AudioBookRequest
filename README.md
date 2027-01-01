![GitHub Release](https://img.shields.io/github/v/release/markbeep/AudioBookRequest?style=for-the-badge)
![Python Version](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fmarkbeep%2FAudioBookRequest%2Fmain%2Fpyproject.toml&style=for-the-badge&logo=python)
[![Discord](https://img.shields.io/discord/1350874252282171522?style=for-the-badge&logo=discord&link=https%3A%2F%2Fdiscord.gg%2FSsFRXWMg7s)](https://discord.gg/SsFRXWMg7s)

![Header](/media/AudioBookRequestIcon.png)

Your tool for handling audiobook requests on a Plex/Audiobookshelf/Jellyfin instance.

If you've heard of Overseer, Ombi, or Jellyseer; this is in the similar vein, <ins>but for audiobooks</ins>.

![Search Page](/media/search_page.png)

## Table of Contents

- [Motivation](#motivation)
  - [Features](#features)
  - [Out of Scope Features](#out-of-scope-features)
- [Getting Started](#getting-started)
  - [Quick Start](#quick-start)
  - [Basic Usage](#basic-usage)
    - [Auto download](#auto-download)
    - [Audiobookshelf Integration](#audiobookshelf-integration)
    - [OpenID Connect](#openid-connect)
      - [Getting locked out](#getting-locked-out)
    - [Environment Variables](#environment-variables)
- [Contributing](#contributing)
  - [Conventional Commits](#conventional-commits)
  - [Local Development](#local-development)
- [Tools](#tools)

# Motivation

AudioBookRequest aims to be a simple and lightweight tool for managing audiobook requests for your media server. It should be easy to set up and use, while integrating nicely with other common tools in the \*arr stack. AudioBookRequest serves as as the frontend for you and your friends to easily make audiobook wishlists or create requests in an organized fashion.

It is not intended as a full replacement for Readarr/Chaptarr, but instead intended to be used alongside them.

## Features

- Employs the Audible API to make it easy to search for and request audiobooks.
- Add manual audiobook requests for any books not available on Audible.
- Easy user management. Only three assignable groups, made to get out of your way.
- Automatic downloading of requests. Integrate Prowlarr to use all your existing indexer settings and download clients.
- Send notifications to your favorite notification service (apprise, gotify, discord, ntfy, etc.).
- Single image deployment. You can deploy and create your first requests in under 5 minutes.
- SQLite and Postgres support!
- Lightweight website. No bulky javascript files, allowing you to use the website even on low bandwidth.
- Mobile friendly. Search for books for accept requests on the go!

## Out of Scope Features

- AudioBookRequest does **not** handle moving, renaming, nor editing metadata after downloads. Instead, ABR supports multiple REST API endpoints that allow for easy interoptability with scripts and other apps.
  - Combinations:
    - [ABR MCP Server](https://github.com/spaghetgaming/audiobookrequest-mcp): Allowing AI assistants to search for audiobooks, manage requests, track downloads, get recommendations, and administer your audiobook library.
    - _Know of or have an app or script that works with ABR? Open an issue and I'll add it here or to the docs._
  - Alternatives:
    - [Listenarr](https://github.com/Listenarrs/Listenarr): A more all-in-one approach with built-in file organization.
    - _I'd love to add more alternatives for ABR here. If you know of any good ones, open an issue!_

---

# Getting Started

AudioBookRequest is intended to be deployed using Docker or Kubernetes. For "bare-metal" deployments, read up on [local development](https://github.com/markbeep/AudioBookRequest/wiki/Local-Development) in the wiki.

## Quick Start

Run the image directly:

```bash
docker run -p 8000:8000 -v $(pwd)/config:/config ghcr.io/markbeep/audiobookrequest:2
```

Then head to http://localhost:8000.

**NOTE:** AudioBookRequest uses the `/config` directory inside the container for storing configs and data. Mount that directory locally somewhere to ensure persistent data across restarts.

## Basic Usage

1. Logging in the first time the login-type and root admin user has to be configured.
2. Head to `Settings>Users` to create accounts for your friends.
3. Any user can search for books and request them by clicking the `+` button.
4. The admin can head to the wishlist to see all the books that have been requested.

### Auto download

Auto-downloading enables requests by `Trusted` and `Admin` users to directly start downloading once requested. Only admins can search for sources or pick a download by hand. `Trusted` users can start an auto-download on their own requests, on the wishlist or through the API.

1. Ensure your Prowlarr instance is correctly set up with any indexers and download clients you want. [More info](https://prowlarr.com/).
2. On Prowlarr, head to `Settings>General` and copy the `API Key`.
3. On AudioBookRequest, head to `Settings>Prowlarr / Chaptarr`, select `Prowlarr` and enter the API key as well as the base URL of your Prowlarr instance, i.e. `https://prowlarr.example.com`.
4. Head to `Settings>Download` to configure the automatic download settings:
   1. Enable `Auto Download` at the top.
   2. The remaining heuristics determine the ranking of any sources retrieved from Prowlarr.
   3. Indexer flags allow you to add priorities to certain sources like freeleeches.

### Audiobookshelf Integration

Audiobookshelf (ABS) integration lets ABR:

- Check if a book already exists in your ABS library and mark it as downloaded in search results to avoid duplicate requests.
- Trigger a library scan in ABS when a request is marked as fulfilled in ABR (manual or automatic), so the new item appears quickly.

Setup steps:

1. In ABS, create an API token for an account with access to your audiobook library (Admin recommended).
2. In ABR, go to Settings > Audiobookshelf and enter:

- Base URL of your ABS server (e.g. https://abs.example.com or http://localhost:13378)
- API Token from step 1
- Select the target Library
- Enable “Use ABS to mark existing books as downloaded” if you want ABR to flag existing titles during search.

Notes:

- ABR searches ABS by ASIN and by “title + first author” to detect existing books; this is a best-effort match and may not catch every case depending on your metadata.
- ABS is automatically asked to scan after requests are fulfilled in ABR. ABS typically auto-detects updates, but this helps pick up changes sooner.

### Chaptarr Integration

When Chaptarr is selected as the download backend, auto-downloads for Audible books are handed to Chaptarr by ASIN instead of going through Prowlarr directly. Chaptarr then searches its indexers, downloads through its download client, and imports and organizes the files into your library.

Setup steps:

1. In Chaptarr, add an audiobook root folder and confirm a quality profile exists.
2. Copy the API key from Chaptarr's `Settings > General`.
3. In ABR, go to `Settings > Prowlarr / Chaptarr`, select `Chaptarr`, and enter the base URL (e.g. `http://localhost:8789`) and the API key.

Notes:

- ABR uses only the selected backend. Selecting `Chaptarr` hides the Prowlarr settings, and Prowlarr is then not used by ABR.
- The torrent sources view is Prowlarr-only, so it is hidden while `Chaptarr` is selected. Manual requests can still be created, but they need the Prowlarr backend to look up and download sources.
- ABR looks the book up with `GET /api/v1/book/lookup?term=az:<ASIN>&mediaType=audiobook`, adds it with an automatic search enabled, and marks the request as fulfilled once Chaptarr accepts the add.
- The audiobook root folder and quality/metadata profiles are taken from Chaptarr's effective audiobook defaults, so ABR needs no further configuration.
- Only Audible ASIN requests are handed off to Chaptarr.

### OpenID Connect

Head to the [OpenID Connect](https://github.com/markbeep/AudioBookRequest/wiki/OpenID-Connect) page in the wiki to learn how to set up OIDC authentication with your favorite auth provider.

### Environment Variables

Head to the [environment variables](https://github.com/markbeep/AudioBookRequest/wiki/Environment-Variables) page in the wiki.

---

# Contributing

Please read the [contribution guidelines](?tab=contributing-ov-file) before contributing.

## Conventional Commits

This project uses [Conventional Commits](https://www.conventionalcommits.org) to allow for a more organized commit history and support automated changelog generation. Pull requests will be squashed in most cases (with some exceptions).

## Local Development

Head to the [local development](https://github.com/markbeep/AudioBookRequest/wiki/Local-Development) page in the wiki.

### Local test stack

`docker compose --profile local up` starts ABR alongside Prowlarr, Chaptarr and qBittorrent:

| Service     | URL                   | Notes                                        |
| ----------- | --------------------- | -------------------------------------------- |
| ABR         | http://localhost:8000 |                                              |
| Prowlarr    | http://localhost:9696 |                                              |
| Chaptarr    | http://localhost:8789 |                                              |
| qBittorrent | http://localhost:8081 | temporary admin password printed in its logs |

Service config is kept under `./data/<service>` (gitignored); downloads and the test audiobook library live in `./tmp/downloads` and `./tmp/audiobooks` (gitignored). Cross-container URLs are `http://prowlarr:9696` and `http://qbittorrent:8081`; use `http://localhost:<port>` when ABR runs on the host instead of in compose.

To exercise the full Chaptarr flow, configure the stack once with the setup script:

```bash
python3 scripts/setup_local_stack.py
```

It reads the generated Prowlarr and Chaptarr API keys, sets a known qBittorrent password, adds the Chaptarr audiobook root folder and qBittorrent client, adds The Pirate Bay to Prowlarr, syncs indexers into Chaptarr, and points ABR at Chaptarr with auto-download enabled. The script is idempotent and waits for every service before configuring it. It logs in as `a`/`a`, which the compose stack initializes as the root account on first start (override with `ABR_APP__INIT_ROOT_USERNAME`/`ABR_APP__INIT_ROOT_PASSWORD` before starting if you want different credentials); if an existing `./config` database already has a different account, set `ABR_USER`/`ABR_PASSWORD` for the script.

Requests by trusted/admin users are then handed to Chaptarr and the resulting files appear under `./tmp/audiobooks`.

# Tools

AudioBookRequest builds on top of a some other great open-source tools. A big thanks goes out to these developers.

- [Prowlarr](https://github.com/Prowlarr/Prowlarr) - Does a lot of the heavy lifting concerning searching through indexers and forwarding download requests to download clients. Saves me the ordeal of having to reimplement everything again.
- [External Audible API](https://audible.readthedocs.io/en/latest/misc/external_api.html) - Audible exposes key API endpoints which are used to, for example, search for books.
