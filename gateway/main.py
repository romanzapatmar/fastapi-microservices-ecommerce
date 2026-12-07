import os

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

SERVICES = {
    "users": os.getenv("USER_SERVICE_URL", "http://user-service:8000"),
    "products": os.getenv("PRODUCT_SERVICE_URL", "http://product-service:8000"),
    "orders": os.getenv("ORDER_SERVICE_URL", "http://order-service:8000"),
}
HOP_BY_HOP = {"host", "content-length", "connection", "transfer-encoding"}

app = FastAPI(title="API Gateway", description="Single entry point: routes /api/<service>/... to the right microservice")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
async def health():
    """Aggregated health check of all downstream services."""
    status = {}
    async with httpx.AsyncClient(timeout=2) as client:
        for name, url in SERVICES.items():
            try:
                r = await client.get(f"{url}/health")
                status[name] = "ok" if r.status_code == 200 else "down"
            except httpx.HTTPError:
                status[name] = "down"
    return {"gateway": "ok", "services": status}


@app.api_route("/api/{service}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@app.api_route("/api/{service}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy(service: str, request: Request, path: str = ""):
    base = SERVICES.get(service)
    if base is None or path.startswith("internal"):  # internal endpoints are never public
        return Response(content='{"detail":"Not found"}', status_code=404, media_type="application/json")

    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            upstream = await client.request(
                request.method,
                f"{base}/{path}",
                params=request.query_params,
                content=await request.body(),
                headers=headers,
            )
    except httpx.RequestError:
        return Response(content='{"detail":"Service unavailable"}', status_code=503, media_type="application/json")

    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type"),
    )
