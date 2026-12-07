# E-commerce Microservices (FastAPI)

A small but production-style microservices backend: an **API gateway** in front of three independent services (**users**, **products**, **orders**), each with its **own PostgreSQL database**, secured with **JWT**, and run together with **Docker Compose**.

## Architecture

```
                    ┌──────────────┐
   Client ────────▶ │ API Gateway  │  :8000 (only public port)
                    └──────┬───────┘
         /api/users        │ /api/products        /api/orders
        ┌──────────────────┼──────────────────────┐
        ▼                  ▼                      ▼
 ┌─────────────┐    ┌─────────────┐  ◀──HTTP──  ┌─────────────┐
 │ user-service│    │product-svc  │  reserve    │ order-svc   │
 └──────┬──────┘    └──────┬──────┘   stock     └──────┬──────┘
        ▼                  ▼                           ▼
    users_db          products_db                  orders_db      (one PostgreSQL container, 3 databases)
```

| Service | Responsibility |
|---|---|
| **gateway** | Single entry point, request routing, CORS, aggregated `/health`, blocks `/internal/*` |
| **user-service** | Register, login (bcrypt + JWT), `/me`, roles (`admin` / `customer`) |
| **product-service** | Product catalog (search + pagination), admin-only create, atomic stock updates |
| **order-service** | Place and view orders; calls product-service over HTTP to price items and reserve stock |

## Key design decisions

- **Database per service**: no shared tables, services are loosely coupled.
- **Stateless JWT auth**: the token is issued by user-service and verified independently by each service (shared secret), so no per-request call to the user service.
- **Atomic stock reservation**: `UPDATE ... WHERE stock >= qty` prevents overselling under concurrent orders.
- **Compensating action (Saga-lite)**: if an order fails midway, already-reserved stock is released.
- **Price snapshot**: order items store the product name and price at purchase time.
- **Internal endpoints are not public**: `/internal/*` routes exist for service-to-service calls and are blocked at the gateway.
- **Only the gateway is exposed**: services and Postgres are reachable only inside the Docker network.

## Run it

Requirements: Docker + Docker Compose.

```bash
cp .env.example .env        # on Windows PowerShell: copy .env.example .env
docker compose up --build
```

- Gateway Swagger UI: http://localhost:8000/docs
- Health of all services: http://localhost:8000/health

## Try it (curl)

```bash
# 1. Register the admin (email must match ADMIN_EMAIL in .env) and a customer
curl -X POST localhost:8000/api/users/register -H "Content-Type: application/json" \
  -d '{"email":"admin@example.com","full_name":"Admin","password":"password123"}'
curl -X POST localhost:8000/api/users/register -H "Content-Type: application/json" \
  -d '{"email":"roman@example.com","full_name":"Roman","password":"password123"}'

# 2. Login (returns access_token)
curl -X POST localhost:8000/api/users/login -H "Content-Type: application/json" \
  -d '{"email":"admin@example.com","password":"password123"}'

# 3. Admin creates a product
curl -X POST localhost:8000/api/products/ -H "Authorization: Bearer <ADMIN_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"name":"Mechanical Keyboard","price":1499,"stock":10}'

# 4. Anyone can list/search products
curl "localhost:8000/api/products/?q=keyboard"

# 5. Customer places an order
curl -X POST localhost:8000/api/orders/ -H "Authorization: Bearer <CUSTOMER_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"items":[{"product_id":1,"quantity":2}]}'

# 6. Stock dropped from 10 to 8, and the order is listed:
curl localhost:8000/api/orders/ -H "Authorization: Bearer <CUSTOMER_TOKEN>"
```

Ordering more than the available stock returns `409`, and `/api/products/internal/...` returns `404` through the gateway.

## Tech stack

Python 3.12 · FastAPI · SQLAlchemy 2.0 · PostgreSQL 16 · Pydantic v2 · PyJWT · bcrypt · httpx · Docker Compose

## Possible improvements

- Alembic migrations instead of `create_all`
- Async messaging (RabbitMQ/Kafka) with an `order_created` event instead of synchronous HTTP
- Retries / circuit breaker on inter-service calls (e.g. `tenacity`)
- Automated tests (pytest + httpx `TestClient`) and CI with GitHub Actions
- Rate limiting at the gateway, centralized logging, Prometheus metrics
