"""Digest authentication with the Theben CONEXA MD5 workaround."""

from __future__ import annotations

from requests.auth import HTTPDigestAuth


class ThebenDigestAuth(HTTPDigestAuth):
    """
    HTTP Digest authentication that always uses MD5.

    Some CONEXA firmware versions advertise both SHA-256 and MD5 in their
    ``WWW-Authenticate`` challenge but reject an answer computed with SHA-256.
    ``requests`` may follow a SHA-256 challenge, so this subclass replaces the
    negotiated algorithm with MD5 before the Authorization header is built.
    """

    def build_digest_header(self, method: str, url: str) -> str | None:
        chal = getattr(self._thread_local, "chal", None)
        if chal is not None:
            forced = dict(chal)
            forced["algorithm"] = "MD5"
            self._thread_local.chal = forced
        return super().build_digest_header(method, url)


__all__ = ["ThebenDigestAuth"]
