"""Reads library-pipeline's collection/authors.csv through GitHub's contents API, read-only."""

from __future__ import annotations

import base64
import binascii
from typing import Any
from urllib.parse import quote

from portraits.net.client import HttpStatusError
from portraits.teachers.authors import AuthorsFileError

API = "https://api.github.com"
AUTHORS_PATH = "collection/authors.csv"


class GitHubReadError(Exception):
    """GitHub didn't give the file: a refusal (401, 404...) or an answer that isn't the file."""


def authors_url(settings: Any) -> str:
    """The contents URL of authors.csv in the library-pipeline repo named in settings."""
    owner = settings.value("sources.library_pipeline.owner")
    repo = settings.value("sources.library_pipeline.repo")
    return f"{API}/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/contents/{AUTHORS_PATH}"


def fetch_authors_csv(client: Any, token: str, settings: Any) -> tuple[str, str]:
    """One GET of authors.csv; returns its text and the version it was read at.

    The version is the contents answer's `sha`, the file's git blob id: the answer carries no
    commit id, and this one GET is the only call allowed. A file that isn't UTF-8 raises F-02's
    `AuthorsFileError("not_utf8")`, the same refusal the parser gives (IN-03).
    """
    url = authors_url(settings)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        answer = client.get_json(url, headers=headers)
    except HttpStatusError as e:
        raise GitHubReadError(f"GitHub answered HTTP {e.status} for {AUTHORS_PATH}") from None
    except ValueError:
        raise GitHubReadError(f"GitHub's answer for {AUTHORS_PATH} isn't JSON") from None
    if not isinstance(answer, dict) or answer.get("type") != "file":
        raise GitHubReadError(f"GitHub's answer for {AUTHORS_PATH} isn't a file")
    if answer.get("encoding") != "base64" or not isinstance(answer.get("content"), str):
        raise GitHubReadError(f"GitHub's answer for {AUTHORS_PATH} has no base64 content")
    sha = answer.get("sha")
    if not isinstance(sha, str) or not sha:
        raise GitHubReadError(f"GitHub's answer for {AUTHORS_PATH} has no sha")
    try:
        raw = base64.b64decode("".join(answer["content"].split()), validate=True)
    except (binascii.Error, ValueError):
        raise GitHubReadError(f"GitHub's content for {AUTHORS_PATH} isn't base64") from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise AuthorsFileError("not_utf8", "authors.csv is not UTF-8") from None
    return text, sha
