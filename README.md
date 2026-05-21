# Pulselog

Real-time event analytics platform. Ingest events from client applications, process them through Redis Streams into pre-aggregated time-series buckets, and query analytics — all through a microservice architecture with CQRS, JWT authentication, and WebSocket streaming.

Built for product teams who need lightweight, self-hosted analytics without sending data to third-party services. Handles the full lifecycle: user auth, project management, event ingestion, stream processing, and real-time dashboards.

## Architecture

```
                            ┌─────────────────────────────────────────────────────┐
                            │                       Pulselog                      │
                            │                                                     │
  Register / Login ────────►│  Gateway :8010                                     │
  (JWT auth)                │    │  user CRUD, project CRUD                      │
                            │    │  JWT issuance                                 │
  Create Project ──────────►│    │  API key → Redis cache                        │
  (get API key)             │    │                                               │
                            │    ▼                                               │
  Send Events ────────────►│  Collector :8011                                   │
  (X-API-Key header)        │    │  validate → publish to Redis Stream           │
                            │    │                                               │
                            │    ▼                                               │
                            │  Redis Stream ─────► Processor                    │
                            │  (persistent log)     │  consumer group            │
                            │                       │  aggregate into buckets    │
                            │                       │  publish to pub/sub        │
                            │                       ▼                            │
  Query Analytics ◄────────│  Query :8012         PostgreSQL                    │
  (time-series, breakdown)  │    │  reads metric_buckets                        │
                            │    │                                               │
  WebSocket Stream ◄───────│    └── /ws/events/{key}                           │
  (real-time events)        │        subscribes to Redis pub/sub                │
                            └─────────────────────────────────────────────────────┘
```

**Four services, zero external API calls.** The write path (Client → Collector → Redis Stream → Processor → PostgreSQL) is separated from the read path (Query → metric_buckets) following the CQRS pattern.

| Service | Role |
|---|---|
| **Gateway** (`:8010`) | User registration/login (JWT), project CRUD, API key issuance |
| **Collector** (`:8011`) | Event ingestion — validates API key via Redis cache, publishes to Redis Stream |
| **Processor** | Stream consumer — reads events, persists raw events, aggregates into 1-minute metric buckets, publishes to real-time pub/sub |
| **Query** (`:8012`) | Analytics queries (time-series, breakdown) from pre-aggregated buckets, WebSocket real-time streaming |
| **PostgreSQL 16** | Users, projects, raw events, metric buckets |
| **Redis 7** | Stream (event persistence + consumer groups), pub/sub (real-time), key cache (collector auth) |

## Features

### Event Ingestion
- **Single and batch ingestion** — POST one event or up to 1000 in a batch
- **Project API key auth** — events authenticated by project key (not user JWT), so client apps don't need user login
- **Redis key cache** — collector resolves API keys from Redis hash (populated by gateway at project creation), no database queries on the hot path
- **202 Accepted** — collector publishes to Redis Stream and returns immediately, processing happens async

### Stream Processing
- **Redis Streams with consumer groups** — persistent, replayable event log with at-least-once delivery
- **Horizontal scaling** — multiple processor instances share work via consumer groups
- **Crash recovery** — unacknowledged messages are redelivered on restart
- **Time-windowed aggregation** — events bucketed into 1-minute windows with count, unique actors, and property breakdowns
- **Upsert flush** — metric buckets use INSERT ON CONFLICT UPDATE so overlapping flushes merge correctly
- **Real-time publishing** — processor publishes every event to Redis pub/sub for WebSocket streaming

### Analytics
- **Time-series queries** — count and unique actors over time for a specific event, with minute/hour/day granularity
- **Breakdown queries** — top events by count in a time range
- **Pre-aggregated reads** — queries read from metric_buckets (O(buckets)) not raw events (O(events))
- **Rollup on read** — 1-minute buckets rolled up to hour/day by summing at query time

### Real-time
- **WebSocket streaming** — connect with project API key, receive events as they flow through the system
- **Redis pub/sub bridge** — processor publishes, query service subscribes and forwards to connected clients
- **Heartbeat pings** — detect and clean up disconnected clients

### Auth & Projects
- **JWT authentication** — bcrypt password hashing (12 rounds), HS256 signed tokens with configurable expiry
- **Multi-project** — one user can have many projects, each with its own API key
- **Two-key model** — JWT identifies the user (management), API key identifies the project (event ingestion)
- **Project isolation** — events, metrics, and real-time channels are scoped per project

## Tech Stack

| Layer | Technology |
|---|---|
| API framework | FastAPI, Uvicorn, Pydantic v2 |
| Database | PostgreSQL 16, asyncpg (async services), psycopg2 (sync processor) |
| Stream processing | Redis Streams (consumer groups, XREADGROUP, XACK) |
| Real-time | Redis pub/sub → WebSocket, Server push |
| ORM / migrations | SQLAlchemy 2.0 (async + sync), Alembic |
| Auth | JWT (PyJWT, HS256), bcrypt password hashing |
| Serialization | Pydantic v2 |
| Logging | structlog (JSON in production, console in dev) |
| Testing | pytest, pytest-asyncio |

## Quickstart

### Prerequisites

- Docker and Docker Compose
- Ports `5436`, `6383`, `8010`, `8011`, `8012` available

### 1. Configure environment

```bash
cp .env.example .env
```

The defaults work out of the box for local development.

### 2. Start services

```bash
docker compose --env-file .env up --build -d
```

5 containers: PostgreSQL, Redis, Gateway (port 8010), Collector (port 8011), Processor, Query (port 8012).

### 3. Run migrations

```bash
docker compose exec gateway alembic upgrade head
```

Creates 4 tables: `users`, `projects`, `events`, `metric_buckets`.

### 4. Verify

```bash
curl http://localhost:8010/health   # gateway
curl http://localhost:8011/health   # collector
curl http://localhost:8012/health   # query
```

## API Usage

### Register and login

```bash
# Register
curl -X POST http://localhost:8010/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "password": "your-password"}'

# Login — returns JWT
curl -X POST http://localhost:8010/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "password": "your-password"}'
```

Save the `access_token` from the login response.

### Create a project

```bash
curl -X POST http://localhost:8010/projects \
  -H "Authorization: Bearer YOUR_JWT" \
  -H "Content-Type: application/json" \
  -d '{"name": "My App"}'
```

Returns a project API key (starts with `pl_proj_`). Save it — the full key is only shown at creation time.

### Send events

```bash
# Single event
curl -X POST http://localhost:8011/events \
  -H "X-API-Key: pl_proj_YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"event": "page_view", "actor_id": "user_123", "properties": {"url": "/pricing", "browser": "Chrome"}}'

# Batch (up to 1000)
curl -X POST http://localhost:8011/events/batch \
  -H "X-API-Key: pl_proj_YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"events": [
    {"event": "page_view", "actor_id": "user_123", "properties": {"url": "/home"}},
    {"event": "signup", "actor_id": "user_456", "properties": {"plan": "pro"}},
    {"event": "button_click", "actor_id": "user_123", "properties": {"button": "cta"}}
  ]}'
```

Events return `202 Accepted`. The processor consumes them from the Redis Stream and flushes aggregated metrics every 10 seconds (or every 1000 events).

### Query analytics

Wait ~10 seconds for the processor to flush, then:

```bash
# Event breakdown — top events by count
curl "http://localhost:8012/analytics/breakdown?start=2026-01-01T00:00:00Z&end=2026-12-31T00:00:00Z" \
  -H "X-API-Key: pl_proj_YOUR_KEY"

# Time-series — count per hour for a specific event
curl "http://localhost:8012/analytics/timeseries?event=page_view&start=2026-01-01T00:00:00Z&end=2026-12-31T00:00:00Z&granularity=hour" \
  -H "X-API-Key: pl_proj_YOUR_KEY"
```

Granularity options: `minute`, `hour`, `day`.

### WebSocket real-time stream

```
ws://localhost:8012/ws/events/pl_proj_YOUR_KEY
```

Receives JSON messages as events flow through the system:

```json
{
  "event": "page_view",
  "actor_id": "user_123",
  "properties": {"url": "/pricing"},
  "timestamp": "2026-01-15T10:00:05Z"
}
```

### Manage projects

```bash
# List all projects
curl http://localhost:8010/projects \
  -H "Authorization: Bearer YOUR_JWT"

# Get project details
curl http://localhost:8010/projects/{public_id} \
  -H "Authorization: Bearer YOUR_JWT"

# Delete project and all data
curl -X DELETE http://localhost:8010/projects/{public_id} \
  -H "Authorization: Bearer YOUR_JWT"
```

## API Endpoints

### Gateway (`:8010`) — Auth & Projects

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/auth/register` | — | Create user account |
| `POST` | `/auth/login` | — | Login, returns JWT |
| `POST` | `/projects` | JWT | Create project (returns API key) |
| `GET` | `/projects` | JWT | List user's projects |
| `GET` | `/projects/{id}` | JWT | Get project details |
| `DELETE` | `/projects/{id}` | JWT | Delete project and all data |
| `GET` | `/health` | — | Liveness probe |

### Collector (`:8011`) — Event Ingestion

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/events` | API key | Ingest single event (202) |
| `POST` | `/events/batch` | API key | Ingest batch of events (202) |
| `GET` | `/health` | — | Liveness probe |

### Query (`:8012`) — Analytics & Real-time

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/analytics/timeseries` | API key | Time-series metrics (minute/hour/day) |
| `GET` | `/analytics/breakdown` | API key | Top events by count |
| `WS` | `/ws/events/{api_key}` | API key (path) | Real-time event stream |
| `GET` | `/health` | — | Liveness probe |

## Project Structure

```
pulselog/
├── shared/                     # Shared modules across all services
│   ├── config.py               # Pydantic settings (PULSELOG_ prefix)
│   ├── db.py                   # Async + sync engine factories
│   ├── auth.py                 # JWT (PyJWT) + bcrypt password hashing
│   ├── models.py               # SQLAlchemy models (User, Project, Event, MetricBucket)
│   ├── schemas.py              # Pydantic schemas (events, auth, projects, analytics)
│   └── stream.py               # Redis Streams helpers (publish, consume, ack, parse)
├── gateway/                    # Auth + project management service
│   ├── app.py                  # App factory, Redis init, CORS
│   ├── deps.py                 # DI: sessions, JWT verification
│   └── routes/
│       ├── auth.py             # POST /auth/register, /auth/login
│       └── projects.py         # Project CRUD, API key → Redis cache
├── collector/                  # Event ingestion service
│   ├── app.py                  # App factory, Redis init
│   └── routes/
│       └── ingest.py           # POST /events, /events/batch
├── processor/                  # Stream processing service
│   ├── main.py                 # Entry point, structlog config
│   ├── consumer.py             # StreamConsumer — read/process/flush loop
│   └── aggregator.py           # EventAggregator — time-windowed bucketing
├── query/                      # Analytics + real-time service
│   ├── app.py                  # App factory, Redis init
│   ├── deps.py                 # DI: sessions, API key resolution
│   └── routes/
│       ├── analytics.py        # GET /analytics/timeseries, /analytics/breakdown
│       └── realtime.py         # WebSocket /ws/events/{api_key}
├── migrations/
│   ├── env.py                  # Alembic config (reads from PULSELOG_ env vars)
│   └── versions/
│       └── 001_initial_schema.py
└── tests/
    ├── conftest.py
    └── unit/
        ├── test_aggregator.py  # EventAggregator unit tests
        ├── test_auth.py        # JWT + bcrypt tests
        └── test_schemas.py     # Pydantic validation tests
```

## Database Schema

```
users ────────────────┐
  id                  │
  email (unique)      │
  password_hash       ├──< projects
  is_active           │      id, public_id (UUID)
  created_at          │      user_id (FK)
                      │      name
                      │      api_key (unique, indexed)
                      │      api_key_prefix
                      │      created_at
                      │      │
                      │      ├──< events
                      │      │      project_id (FK)
                      │      │      event_name, actor_id
                      │      │      properties (JSONB)
                      │      │      timestamp
                      │      │      ix_events_project_ts
                      │      │      ix_events_project_name_ts
                      │      │
                      │      └──< metric_buckets
                      │             project_id (FK)
                      │             event_name
                      │             bucket_start
                      │             count, unique_actors
                      │             property_counts (JSONB)
                      │             ix_metric_buckets_lookup (unique)
```

## Data Flow

```
1. Ingestion (write path):
   Client POST /events → Collector → Redis XADD → Stream

2. Processing (consumer):
   Processor XREADGROUP → parse event → persist to events table
                        → aggregate into EventAggregator (in-memory)
                        → publish to Redis pub/sub (real-time)

3. Flush (periodic, every 10s or 1000 events):
   EventAggregator.flush() → INSERT ON CONFLICT UPDATE → metric_buckets table

4. Query (read path):
   Client GET /analytics → Query service → SELECT from metric_buckets → rollup → JSON

5. Real-time (push):
   Processor PUBLISH → Redis pub/sub → Query WebSocket handler → Client
```

## Configuration

All settings via environment variables with `PULSELOG_` prefix:

| Variable | Default | Description |
|---|---|---|
| `PULSELOG_DB_HOST` | `localhost` | PostgreSQL host |
| `PULSELOG_DB_PORT` | `5436` | PostgreSQL port |
| `PULSELOG_DB_NAME` | `pulselog` | Database name |
| `PULSELOG_DB_USER` | `pulselog` | Database user |
| `PULSELOG_DB_PASSWORD` | `pulselog` | Database password |
| `PULSELOG_REDIS_URL` | `redis://localhost:6383/0` | Redis URL |
| `PULSELOG_JWT_SECRET` | — | JWT signing secret |
| `PULSELOG_JWT_ALGORITHM` | `HS256` | JWT algorithm |
| `PULSELOG_JWT_EXPIRE_MINUTES` | `60` | Token expiry |
| `PULSELOG_STREAM_NAME` | `pulselog:events` | Redis Stream key |
| `PULSELOG_CONSUMER_GROUP` | `processors` | Consumer group name |
| `PULSELOG_BATCH_SIZE` | `100` | Events per XREADGROUP |
| `PULSELOG_FLUSH_INTERVAL_SECONDS` | `10` | Metric flush interval |
| `PULSELOG_DEFAULT_RATE_LIMIT_RPM` | `1000` | Default requests/minute |

## Development

```bash
# Start services
make up

# Run migrations
make migrate

# Run tests
make test

# Lint
make lint

# Tail logs
make logs
```

## Docker Services

| Service | Image | Port | Health Check |
|---|---|---|---|
| `db` | `postgres:16-alpine` | `5436:5432` | `pg_isready` |
| `redis` | `redis:7-alpine` | `6383:6379` | `redis-cli ping` |
| `gateway` | Custom (Python 3.12-slim) | `8010:8000` | `curl /health` |
| `collector` | Custom (Python 3.12-slim) | `8011:8000` | `curl /health` |
| `processor` | Custom (Python 3.12-slim) | — | structlog heartbeat |
| `query` | Custom (Python 3.12-slim) | `8012:8000` | `curl /health` |

## License

MIT
