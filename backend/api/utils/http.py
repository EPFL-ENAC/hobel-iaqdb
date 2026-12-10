import gzip

from fastapi import Request, Response


def gzip_json(request: Request, body: bytes) -> Response:
    """A JSON response, gzipped when the client accepts it. For a large body on one
    route: a GZipMiddleware would also compress the streamed downloads"""
    if "gzip" not in request.headers.get("accept-encoding", ""):
        return Response(body, media_type="application/json")
    return Response(
        gzip.compress(body, compresslevel=6),
        media_type="application/json",
        headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
    )
